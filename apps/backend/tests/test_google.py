from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app import google_auth as auth
from app import google_provider as google
from app.main import app

pytestmark = pytest.mark.anyio
BASE = "/api/v1/google"
ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture
async def browser(tmp_path, monkeypatch):
    config = google.Settings(
        "client", "secret", "owner@example.com", Fernet.generate_key().decode(), ORIGIN
    )
    monkeypatch.setattr(google, "settings", lambda: config)
    monkeypatch.setattr(auth, "STORE", tmp_path / "account.enc")
    monkeypatch.setattr(auth, "pending", {})
    monkeypatch.setattr(auth, "sessions", {})
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        yield client


async def start(browser, action="login"):
    response = await browser.post(BASE + "/" + action)
    assert response.status_code == 303
    url = urlsplit(response.headers["location"])
    assert url.netloc == "accounts.google.com"
    return {key: values[0] for key, values in parse_qs(url.query).items()}


async def callback(browser, state):
    response = await browser.get(BASE + "/callback", params={"state": state, "code": "fake"})
    assert response.status_code == 303
    return response.headers["location"]


async def test_personal_requires_login_even_without_credentials(browser, monkeypatch):
    monkeypatch.setattr(google, "settings", lambda: google.Settings("", "", "", "", ORIGIN))
    assert (await browser.post(BASE + "/login")).status_code == 503
    for path in ["profile", "analytics/daily", "body-measurements", "nutrition/2025-01-01"]:
        assert (await browser.get(f"/api/v1/{path}?dataset=personal")).status_code == 401
    assert (await browser.put("/api/v1/profile?dataset=personal", json={})).status_code == 401


async def test_state_origin_and_denial(browser):
    assert (
        await browser.post(BASE + "/login", headers={"Origin": "https://elsewhere.invalid"})
    ).status_code == 403
    assert (await browser.post(BASE + "/connect")).headers["location"] == "/?google=expired"
    params = await start(browser)
    assert params["scope"] == "openid email"
    assert params["redirect_uri"] == ORIGIN + BASE + "/callback"
    assert params["code_challenge_method"] == "S256"
    assert "client_secret" not in params and "code_verifier" not in params
    assert await callback(browser, "wrong") == "/?google=expired"
    assert await callback(browser, params["state"]) == "/?google=expired"
    params = await start(browser)
    denied = await browser.get(
        BASE + "/callback", params={"state": params["state"], "error": "access_denied"}
    )
    assert denied.headers["location"] == "/?google=denied"
    assert not auth.STORE.exists()


async def test_identity_and_partial_health_consent(browser, monkeypatch):
    tokens = {"refresh_token": "private-token", "scope": google.SCOPES["sleep"]}
    monkeypatch.setattr(google, "exchange", lambda *_: ("owner-sub", tokens))
    state = (await start(browser))["state"]
    assert await callback(browser, state) == "/?google=signed_in"
    assert await callback(browser, state) == "/?google=expired"
    assert "refresh" not in auth.load(google.settings())
    consent = await start(browser, "connect")
    assert set(consent["scope"].split()) == {"openid", "email", *google.SCOPES.values()}
    assert google.SCOPES["weight"] == google.HEALTH + "health_metrics_and_measurements.readonly"
    assert set(google.SCOPES) == {"activity", "sleep", "weight"}
    assert consent["access_type"] == "offline"
    assert await callback(browser, consent["state"]) == "/?google=connected"
    status = await browser.get(BASE + "/status")
    assert status.json()["permissions"] == ["sleep"]
    assert "private-token" not in status.text and b"private-token" not in auth.STORE.read_bytes()
    with pytest.raises(HTTPException, match="permission"):
        auth.health_access_token("activity")
    monkeypatch.setattr(google, "token_request", lambda *a, **kw: {"access_token": "access"})
    assert auth.health_access_token("sleep") == "access"
    await browser.post(BASE + "/logout")
    assert not (await browser.get(BASE + "/status")).json()["signed_in"]
    assert (await browser.get("/api/v1/profile?dataset=personal")).status_code == 401
    assert await callback(browser, (await start(browser))["state"]) == "/?google=signed_in"
    revoked = []
    monkeypatch.setattr(google, "revoke", revoked.append)
    assert (await browser.post(BASE + "/disconnect")).headers["location"] == "/?google=disconnected"
    assert revoked == ["private-token"]
    assert auth.load(google.settings()) == {"subject": "owner-sub"}
    monkeypatch.setattr(google, "exchange", lambda *_: ("someone-else", {}))
    assert await callback(browser, (await start(browser))["state"]) == "/?google=wrong_account"


async def test_verify_signed_identity(browser, monkeypatch):
    from time import time

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key()))
    monkeypatch.setattr(google, "signing_keys", lambda: keys)
    claims = dict(
        iss="https://accounts.google.com",
        aud="client",
        sub="owner-sub",
        nonce="expected",
        iat=int(time()),
        exp=int(time()) + 60,
        email="owner@example.com",
        email_verified=True,
    )

    def verify(**changes):
        token = jwt.encode({**claims, **changes}, key, algorithm="RS256")
        return google.verify_identity(token, google.settings(), "expected")

    assert verify() == "owner-sub"
    for changes in ({"nonce": "bad"}, {"email_verified": False}, {"email": "other@example.com"}):
        with pytest.raises(ValueError):
            verify(**changes)
    for changes in ({"aud": "wrong"}, {"iss": "not-google"}, {"exp": 1}):
        with pytest.raises(jwt.InvalidTokenError):
            verify(**changes)
