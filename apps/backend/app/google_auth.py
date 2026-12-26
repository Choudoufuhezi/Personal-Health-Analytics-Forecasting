"""Single-user sessions. Only the pinned identity and Health grant survive restart."""

import json
from dataclasses import replace
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from jwt import PyJWTError

from app import google_provider as google
from app.private_access import private_origin

router = APIRouter(prefix="/api/v1/google", tags=["Google"])
STORE = Path("/home/trajectory/google/account.enc")
SESSION = "trajectory_session"
PENDING = "trajectory_flow"
SESSION_SECONDS = 8 * 3600
FLOW_SECONDS = 600
lock = Lock()
pending: dict[str, tuple[google.Flow, float, str]] = {}
sessions: dict[str, tuple[str, float]] = {}


def session_owner(request: Request) -> str | None:
    sid = request.cookies.get(SESSION, "")
    subject, expiry = sessions.get(sid, ("", 0))
    if expiry <= monotonic():
        sessions.pop(sid, None)
        return None
    return subject


def load(config: google.Settings) -> dict:
    if not STORE.exists():
        return {}
    try:
        return json.loads(Fernet(config.key).decrypt(STORE.read_bytes()))
    except (InvalidToken, ValueError, OSError) as error:
        raise HTTPException(503, "Google account storage unavailable") from error


def save(config: google.Settings, account: dict) -> None:
    encrypted = Fernet(config.key).encrypt(json.dumps(account).encode())
    temporary = STORE.with_suffix(".tmp")
    temporary.write_bytes(encrypted)
    temporary.replace(STORE)


def dashboard_settings(request: Request) -> google.Settings:
    config = google.settings()
    origin = private_origin(request)
    return replace(config, origin=origin) if origin else config


def require_origin(request: Request) -> google.Settings:
    config = dashboard_settings(request)
    if request.headers.get("origin") != config.origin:
        raise HTTPException(403, "Use the registered dashboard")
    if not config.configured:
        raise HTTPException(503, "Google sign-in is not configured")
    return config


def home(result: str) -> RedirectResponse:
    response = RedirectResponse("/?google=" + result, status_code=303)
    response.delete_cookie(PENDING)
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/status")
def status(request: Request):
    config = dashboard_settings(request)
    owner = session_owner(request)
    account = load(config) if owner else {}
    return {
        "configured": config.configured,
        "signed_in": bool(owner),
        "permissions": account.get("permissions", []),
        "dashboard": config.origin,
    }


def begin(config: google.Settings, flow: google.Flow) -> RedirectResponse:
    browser = token_urlsafe()
    with lock:
        for key, (_, expires, _) in list(pending.items()):
            if expires <= monotonic():
                pending.pop(key)
        pending[browser] = (flow, monotonic() + FLOW_SECONDS, config.origin)
    response = RedirectResponse(google.authorize(config, flow), status_code=303)
    response.set_cookie(
        PENDING,
        browser,
        max_age=FLOW_SECONDS,
        secure=config.origin.startswith("https://"),
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/login")
def login(request: Request):
    return begin(require_origin(request), google.Flow.create())


@router.post("/connect")
def connect(request: Request):
    config = require_origin(request)
    if not session_owner(request):
        return home("expired")
    return begin(config, google.Flow.create(request.cookies[SESSION]))


@router.get("/callback")
def callback(request: Request):
    config = dashboard_settings(request)
    params = request.query_params
    with lock:
        attempt = pending.pop(request.cookies.get(PENDING, ""), None)
    if not config.configured or not attempt:
        return home("expired")
    flow, expires, origin = attempt
    if origin != config.origin or expires <= monotonic() or params.get("state") != flow.state:
        return home("expired")
    if "error" in params or not params.get("code"):
        return home("denied")
    if flow.session and flow.session != request.cookies.get(SESSION):
        return home("expired")

    try:
        subject, tokens = google.exchange(config, flow, params["code"])
        with lock:
            account = load(config)
            if account and account["subject"] != subject:
                return home("wrong_account")
            if flow.session:
                if session_owner(request) != subject:
                    return home("expired")
                granted = tokens.get("scope", "").split()
                allowed = [name for name, scope in google.SCOPES.items() if scope in granted]
                if not allowed or not tokens.get("refresh_token"):
                    return home("denied")
                account.update(permissions=allowed, refresh=tokens["refresh_token"])
                save(config, account)
                return home("connected")

            if not account:
                save(config, {"subject": subject})
            sessions.clear()
            sid = token_urlsafe()
            sessions[sid] = (subject, monotonic() + SESSION_SECONDS)
    except (httpx.HTTPError, PyJWTError, KeyError, ValueError, OSError, HTTPException):
        return home("failed")

    response = home("signed_in")
    response.set_cookie(
        SESSION,
        sid,
        max_age=SESSION_SECONDS,
        secure=config.origin.startswith("https://"),
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/logout")
def logout(request: Request):
    require_origin(request)
    with lock:
        sessions.pop(request.cookies.get(SESSION, ""), None)
        pending.pop(request.cookies.get(PENDING, ""), None)
    response = home("signed_out")
    response.delete_cookie(SESSION)
    return response


@router.post("/disconnect")
def disconnect(request: Request):
    config = require_origin(request)
    with lock:
        subject = session_owner(request)
        if not subject:
            return home("expired")
        account = load(config)
        if account.get("refresh"):
            try:
                google.revoke(account["refresh"])
            except httpx.HTTPError:
                return home("revoke_failed")
            save(config, {"subject": subject})
    return home("disconnected")


def health_access_token(permission: str) -> str:
    """Server-side only. Do not export this function as a route."""
    config = google.settings()
    with lock:
        account = load(config)
        if permission not in account.get("permissions", []):
            raise HTTPException(403, "Google Health permission required")
        try:
            tokens = google.token_request(
                config, grant_type="refresh_token", refresh_token=account["refresh"]
            )
        except httpx.HTTPStatusError as error:
            if (
                error.response.status_code == 400
                and error.response.json().get("error") == "invalid_grant"
            ):
                save(config, {"subject": account["subject"]})
                raise HTTPException(401, "Reconnect Google Health") from error
            raise
        if tokens.get("refresh_token"):
            account["refresh"] = tokens["refresh_token"]
            save(config, account)
        if "scope" in tokens and google.SCOPES[permission] not in tokens["scope"].split():
            raise HTTPException(403, "Google Health permission required")
        return tokens["access_token"]
