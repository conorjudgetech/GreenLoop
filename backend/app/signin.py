import secrets
from datetime import timedelta
from urllib.parse import quote, urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.config import settings
from app.db import ApiError, get_db, require
from app.models import Business, Identity

router = APIRouter()

PROVIDERS = {
    # Source: https://developers.google.com/identity/openid-connect/openid-connect#discovery
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "keys": "https://www.googleapis.com/oauth2/v3/certs",
    },
    # Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-protocols-oidc#fetch-the-openid-configuration-document
    "microsoft": {
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "keys": "https://login.microsoftonline.com/common/discovery/v2.0/keys",
    },
}
NAMES = {"google": "Google", "microsoft": "Microsoft"}
COOKIE = "gl_oauth"
KINDS = ("business", "charity", "individual")


def client(provider: str) -> tuple[str, str]:
    return (
        getattr(settings, f"{provider}_client_id", ""),
        getattr(settings, f"{provider}_client_secret", ""),
    )


def ready(provider: str) -> bool:
    return provider in PROVIDERS and all(client(provider))


def callback_url(provider: str) -> str:
    return f"{settings.public_url}/api/auth/{provider}/callback"


def safe_next(path: str) -> str:
    return path if path.startswith("/") and not path.startswith("//") else "/home"


@router.get("/auth/providers")
def providers():
    return [name for name in PROVIDERS if ready(name)]


@router.get("/auth/{provider}/start")
def start(provider: str, next: str = "/home", kind: str = "business"):
    require(ready(provider), 404, "no_provider", "That sign-in is not set up.")
    nonce = secrets.token_urlsafe(24)
    state = auth.make_token(
        provider,
        "oauth-state",
        timedelta(minutes=10),
        nonce=nonce,
        next=safe_next(next),
        kind=kind if kind in KINDS else "business",
    )
    # Source: https://developers.google.com/identity/openid-connect/openid-connect#sendauthrequest
    query = {
        "client_id": client(provider)[0],
        "response_type": "code",
        "scope": "openid email profile",
        "redirect_uri": callback_url(provider),
        "state": state,
        "nonce": nonce,
        "prompt": "select_account",
    }
    response = RedirectResponse(f"{PROVIDERS[provider]['authorize']}?{urlencode(query)}")
    response.set_cookie(
        COOKIE, nonce, max_age=600, httponly=True, secure=True, samesite="lax", path="/api/auth"
    )
    return response


# Source: https://developers.google.com/identity/openid-connect/openid-connect#exchangecode
def exchange(provider: str, code: str) -> str:
    client_id, secret = client(provider)
    r = httpx.post(
        PROVIDERS[provider]["token"],
        timeout=10,
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": secret,
            "redirect_uri": callback_url(provider),
            "grant_type": "authorization_code",
        },
    )
    r.raise_for_status()
    return r.json()["id_token"]


# Source: https://pyjwt.readthedocs.io/en/stable/usage.html#retrieve-rsa-signing-keys-from-a-jwks-endpoint
def verify(provider: str, id_token: str) -> dict:
    key = jwt.PyJWKClient(PROVIDERS[provider]["keys"]).get_signing_key_from_jwt(id_token)
    claims = jwt.decode(
        id_token,
        key.key,
        algorithms=["RS256"],
        audience=client(provider)[0],
        options={"require": ["exp", "iat", "iss", "sub", "aud"]},
    )
    # Source: https://developers.google.com/identity/openid-connect/openid-connect#validatinganidtoken
    issuers = {
        "google": {"https://accounts.google.com", "accounts.google.com"},
        "microsoft": {f"https://login.microsoftonline.com/{claims.get('tid')}/v2.0"},
    }
    require(
        claims["iss"] in issuers[provider],
        401,
        "bad_identity",
        "That sign-in could not be checked.",
    )
    return claims


def email_of(provider: str, claims: dict) -> tuple[str, bool]:
    if provider == "google":
        return claims.get("email", "").lower(), bool(claims.get("email_verified"))
    return (claims.get("email") or claims.get("preferred_username") or "").lower(), False


def back_to(path: str) -> RedirectResponse:
    response = RedirectResponse(path, status_code=303)
    response.delete_cookie(COOKIE, path="/api/auth")
    return response


@router.get("/auth/{provider}/callback")
def callback(
    provider: str,
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    db: Session = Depends(get_db),
):
    require(ready(provider), 404, "no_provider", "That sign-in is not set up.")
    if error or not code:
        return back_to("/login?sign_in=cancelled")
    asked = auth.read_claims(state, "oauth-state")
    cookie = request.cookies.get(COOKIE, "")
    require(
        asked["sub"] == provider and secrets.compare_digest(cookie, asked["nonce"]),
        400,
        "bad_state",
        "That sign-in has expired. Try again.",
    )
    try:
        claims = verify(provider, exchange(provider, code))
    except (httpx.HTTPError, jwt.PyJWTError, KeyError) as exc:
        raise ApiError(401, "bad_identity", "That sign-in could not be checked.") from exc
    require(
        claims.get("nonce") == asked["nonce"],
        401,
        "bad_identity",
        "That sign-in could not be checked.",
    )
    email, verified = email_of(provider, claims)
    known = db.scalar(
        select(Identity).where(Identity.provider == provider, Identity.subject == claims["sub"])
    )
    business = db.get(Business, known.business_id) if known else None
    if business is None and email and verified:
        business = db.scalar(select(Business).where(Business.email == email))
        if business:
            db.add(
                Identity(
                    business_id=business.id, provider=provider, subject=claims["sub"], email=email
                )
            )
            db.commit()
    if business is not None and business.deleted_at is None:
        token = auth.make_token(business.id)
        return back_to(f"/signed-in#token={token}&next={quote(asked['next'])}")
    if email and db.scalar(select(Business).where(Business.email == email)):
        return back_to("/login?sign_in=use_password")
    who = auth.make_token(
        claims["sub"],
        "identity",
        timedelta(minutes=30),
        provider=provider,
        email=email,
        name=claims.get("name", ""),
    )
    return back_to(f"/register?with={who}&kind={asked['kind']}")


@router.get("/auth/identity")
def identity(with_: str = Query(alias="with")):
    claims = auth.read_claims(with_, "identity")
    return {"provider": NAMES[claims["provider"]], "email": claims["email"], "name": claims["name"]}
