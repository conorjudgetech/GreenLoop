from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app import signin
from app.config import settings
from app.db import ApiError
from app.models import Identity


@pytest.fixture
def providers(monkeypatch):
    for name in ("google", "microsoft"):
        monkeypatch.setattr(settings, f"{name}_client_id", f"{name}-client")
        monkeypatch.setattr(settings, f"{name}_client_secret", f"{name}-secret")


def started(client, provider="google", **query):
    r = client.get(f"/api/auth/{provider}/start", params=query, follow_redirects=False)
    assert r.status_code == 307
    asked = parse_qs(urlparse(r.headers["location"]).query)
    return asked, r.cookies[signin.COOKIE]


def back(client, monkeypatch, claims, provider="google", **query):
    asked, nonce = started(client, provider, **query)
    monkeypatch.setattr(signin, "exchange", lambda provider, code: "id-token")
    monkeypatch.setattr(signin, "verify", lambda provider, token: {"nonce": nonce, **claims})
    client.cookies.set(signin.COOKIE, nonce, path="/api/auth")
    r = client.get(
        f"/api/auth/{provider}/callback",
        params={"code": "c", "state": asked["state"][0]},
        follow_redirects=False,
    )
    assert r.status_code == 303
    return r.headers["location"]


def test_no_sign_in_buttons_show_until_both_client_settings_are_there(client, monkeypatch):
    assert client.get("/api/auth/providers").json() == []
    monkeypatch.setattr(settings, "google_client_id", "id")
    assert client.get("/api/auth/providers").json() == []
    monkeypatch.setattr(settings, "google_client_secret", "secret")
    assert client.get("/api/auth/providers").json() == ["google"]


def test_starting_asks_for_openid_with_a_nonce_kept_in_a_cookie(client, providers):
    asked, nonce = started(client, "microsoft", next="/deals/d1")
    assert asked["scope"] == ["openid email profile"] and asked["nonce"] == [nonce]
    assert asked["redirect_uri"] == [f"{settings.public_url}/api/auth/microsoft/callback"]


def test_a_verified_google_email_signs_in_to_its_account_and_is_linked(
    client, db, signup, providers, monkeypatch
):
    aine = signup()
    claims = {"sub": "g-1", "email": aine.email, "email_verified": True}
    to = back(client, monkeypatch, claims, next="/deals/d1")
    assert to.startswith("/signed-in#token=") and to.endswith("next=/deals/d1")
    [linked] = db.scalars(select(Identity)).all()
    assert (linked.provider, linked.subject, linked.business_id) == ("google", "g-1", aine.id)


def test_an_unverified_email_never_signs_in_to_someone_elses_account(
    client, signup, providers, monkeypatch
):
    aine = signup()
    to = back(client, monkeypatch, {"sub": "m-1", "tid": "t", "email": aine.email}, "microsoft")
    assert to == "/login?sign_in=use_password"


def test_a_new_person_finishes_creating_the_account_without_a_password(
    client, db, providers, monkeypatch
):
    claims = {"sub": "g-2", "email": "ciara@example.ie", "email_verified": True, "name": "Ciara"}
    to = back(client, monkeypatch, claims, kind="individual")
    who = parse_qs(urlparse(to).query)
    assert to.startswith("/register?") and who["kind"] == ["individual"]
    seen = client.get("/api/auth/identity", params={"with": who["with"][0]}).json()
    assert seen == {"provider": "Google", "email": "ciara@example.ie", "name": "Ciara"}
    body = {
        "identity": who["with"][0],
        "name": "Ciara",
        "kind": "individual",
        "address": "Manor Street, Dublin 7",
    }
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201 and r.json()["business"]["email"] == "ciara@example.ie"
    [linked] = db.scalars(select(Identity)).all()
    assert linked.subject == "g-2"
    again = back(client, monkeypatch, {"sub": "g-2", "email": "ciara@example.ie"})
    assert again.startswith("/signed-in#token=")


def test_a_callback_from_another_browser_is_refused(client, providers, monkeypatch):
    asked, _ = started(client)
    client.cookies.set(signin.COOKIE, "someone-else", path="/api/auth")
    r = client.get("/api/auth/google/callback", params={"code": "c", "state": asked["state"][0]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_state"


def test_a_cancelled_sign_in_goes_back_to_sign_in(client, providers):
    r = client.get(
        "/api/auth/google/callback", params={"error": "access_denied"}, follow_redirects=False
    )
    assert r.headers["location"] == "/login?sign_in=cancelled"


def test_an_account_still_needs_an_email_and_password_without_an_identity(client):
    body = {"email": "x@example.ie", "password": "short", "name": "X", "area": "Smithfield"}
    assert client.post("/api/auth/register", json=body).status_code == 422


@pytest.fixture
def signed(monkeypatch, providers):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Keys:
        def __init__(self, address):
            self.address = address

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private.public_key())

    monkeypatch.setattr(signin.jwt, "PyJWKClient", Keys)

    def token(by_stranger=False, **claims):
        now = datetime.now(UTC)
        body = {
            "iss": "https://accounts.google.com",
            "sub": "g-1",
            "aud": "google-client",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        }
        return jwt.encode(body | claims, stranger if by_stranger else private, algorithm="RS256")

    return token


def test_an_identity_token_signed_by_the_provider_for_this_app_is_accepted(signed):
    claims = signin.verify("google", signed(email="aine@example.ie"))
    assert (claims["sub"], claims["email"]) == ("g-1", "aine@example.ie")


@pytest.mark.parametrize(
    "wrong",
    [
        {"by_stranger": True},
        {"aud": "another-app"},
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
    ],
)
def test_a_token_signed_by_someone_else_for_another_app_or_expired_is_refused(signed, wrong):
    with pytest.raises(jwt.PyJWTError):
        signin.verify("google", signed(**wrong))


def test_a_token_from_another_issuer_is_refused(signed):
    with pytest.raises(ApiError) as refused:
        signin.verify("google", signed(iss="https://accounts.example.com"))
    assert refused.value.code == "bad_identity"


def test_a_microsoft_token_must_come_from_the_tenant_it_names(signed):
    issuer = "https://login.microsoftonline.com/tenant-1/v2.0"
    good = signed(aud="microsoft-client", iss=issuer, tid="tenant-1")
    assert signin.verify("microsoft", good)["tid"] == "tenant-1"
    with pytest.raises(ApiError):
        signin.verify("microsoft", signed(aud="microsoft-client", iss=issuer, tid="tenant-2"))


def test_the_code_is_exchanged_at_the_provider_with_this_apps_secret(monkeypatch, providers):
    sent = {}

    def post(address, timeout, data):
        sent.update(address=address, **data)
        return httpx.Response(200, json={"id_token": "t"}, request=httpx.Request("POST", address))

    monkeypatch.setattr(signin.httpx, "post", post)
    assert signin.exchange("google", "code-1") == "t"
    assert sent["address"] == signin.PROVIDERS["google"]["token"]
    assert (sent["code"], sent["client_secret"]) == ("code-1", "google-secret")
    assert sent["grant_type"] == "authorization_code"


def test_a_provider_that_refuses_the_code_signs_nobody_in(client, providers, monkeypatch):
    asked, nonce = started(client)

    def refuse(address, timeout, data):
        return httpx.Response(400, json={}, request=httpx.Request("POST", address))

    monkeypatch.setattr(signin.httpx, "post", refuse)
    client.cookies.set(signin.COOKIE, nonce, path="/api/auth")
    r = client.get(
        "/api/auth/google/callback",
        params={"code": "c", "state": asked["state"][0]},
        follow_redirects=False,
    )
    assert r.status_code == 401 and r.json()["error"]["code"] == "bad_identity"
