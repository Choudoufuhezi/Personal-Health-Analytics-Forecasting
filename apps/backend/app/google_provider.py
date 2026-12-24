"""Google OpenID Connect and optional read-only Google Health consent."""

import base64
import hashlib
import os
from dataclasses import dataclass
from functools import cache
from secrets import token_urlsafe
from urllib.parse import urlencode

import httpx
import jwt

TOKEN_URL = "https://oauth2.googleapis.com/token"
HEALTH = "https://www.googleapis.com/auth/googlehealth."
SCOPES = {
    "activity": HEALTH + "activity_and_fitness.readonly",
    "sleep": HEALTH + "sleep.readonly",
    "weight": HEALTH + "health_metrics_and_measurements.readonly",
}


@dataclass(frozen=True)
class Settings:
    client_id: str
    secret: str
    owner_email: str
    key: str
    origin: str

    @property
    def callback(self) -> str:
        return self.origin + "/api/v1/google/callback"

    @property
    def configured(self) -> bool:
        return all((self.client_id, self.secret, self.owner_email, self.key))


def settings() -> Settings:
    return Settings(
        os.getenv("GOOGLE_CLIENT_ID", ""),
        os.getenv("GOOGLE_CLIENT_SECRET", ""),
        os.getenv("GOOGLE_OWNER_EMAIL", "").strip().lower(),
        os.getenv("GOOGLE_TOKEN_KEY", ""),
        "http://127.0.0.1:" + os.getenv("DASHBOARD_PORT", "5173"),
    )


@dataclass(frozen=True)
class Flow:
    state: str
    nonce: str
    verifier: str
    session: str | None

    @classmethod
    def create(cls, session: str | None = None) -> "Flow":
        return cls(token_urlsafe(), token_urlsafe(), token_urlsafe(48), session)


def authorize(config: Settings, flow: Flow) -> str:
    digest = hashlib.sha256(flow.verifier.encode()).digest()
    scopes = ["openid", "email"]
    if flow.session:
        scopes.extend(SCOPES.values())
    params = {
        "client_id": config.client_id,
        "redirect_uri": config.callback,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": flow.state,
        "nonce": flow.nonce,
        "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
        "code_challenge_method": "S256",
        "access_type": "offline" if flow.session else "online",
        "prompt": "consent" if flow.session else "select_account",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


@cache
def signing_keys() -> jwt.PyJWKClient:
    return jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=10)


def verify_identity(token: str, config: Settings, nonce: str) -> str:
    key = signing_keys().get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        key.key,
        algorithms=["RS256"],
        audience=config.client_id,
        issuer=["accounts.google.com", "https://accounts.google.com"],
        options={"require": ["exp", "iat", "sub", "nonce", "email"]},
    )
    if (
        claims["nonce"] != nonce
        or claims.get("azp", config.client_id) != config.client_id
        or claims.get("email_verified") is not True
        or claims["email"].lower() != config.owner_email
        or not claims["sub"]
    ):
        raise ValueError("Unexpected Google identity")
    return claims["sub"]


def token_request(config: Settings, **fields: str) -> dict:
    response = httpx.post(
        TOKEN_URL,
        data={"client_id": config.client_id, "client_secret": config.secret, **fields},
        timeout=12,
    )
    response.raise_for_status()
    return response.json()


def exchange(config: Settings, flow: Flow, code: str) -> tuple[str, dict]:
    tokens = token_request(
        config,
        grant_type="authorization_code",
        code=code,
        redirect_uri=config.callback,
        code_verifier=flow.verifier,
    )
    return verify_identity(tokens["id_token"], config, flow.nonce), tokens


def revoke(refresh_token: str) -> None:
    response = httpx.post(
        "https://oauth2.googleapis.com/revoke", data={"token": refresh_token}, timeout=12
    )
    response.raise_for_status()
