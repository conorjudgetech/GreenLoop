import hashlib
import hmac
import time
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.config import settings
from app.db import ApiError, get_db, utcnow
from app.models import Business

TOKEN_DAYS = 7
# Source: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#input-limits-of-bcrypt
BCRYPT_MAX_BYTES = 72
# Source: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#login-throttling
MAX_FAILED_LOGINS = 5
FAILED_LOGIN_WINDOW_SECONDS = 15 * 60
failed_logins: dict[str, list[float]] = {}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode()


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


# See also: https://docs.python.org/3/library/hashlib.html#hashlib.sha256
def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def make_token(
    business_id: str, purpose: str = "session", lifetime=timedelta(days=TOKEN_DAYS), **extra
):
    claims = {**extra, "sub": business_id, "purpose": purpose, "exp": utcnow() + lifetime}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


# Source: https://pyjwt.readthedocs.io/en/stable/usage.html#requiring-presence-of-claims
def read_claims(token: str, purpose: str = "session") -> dict:
    try:
        claims = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError:
        claims = {}
    if claims.get("purpose") != purpose or not claims.get("sub"):
        raise ApiError(401, "not_signed_in", "Please sign in again.")
    return claims


def read_token(token: str, purpose: str = "session") -> str:
    return read_claims(token, purpose)["sub"]


def current_business(
    authorization: str | None = Header(None), db: Session = Depends(get_db)
) -> Business:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "not_signed_in", "Please sign in.")
    business = db.get(Business, read_token(authorization[7:]))
    if business is None or business.deleted_at is not None:
        raise ApiError(401, "not_signed_in", "Please sign in again.")
    return business


def optional_business(
    authorization: str | None = Header(None), db: Session = Depends(get_db)
) -> Business | None:
    if not authorization:
        return None
    return current_business(authorization, db)


# Source: https://docs.python.org/3/library/hmac.html#hmac.compare_digest
def same_key(given: str, known: str) -> bool:
    return bool(known) and hmac.compare_digest(given.encode(), known.encode())


def check_login_allowed(email: str) -> None:
    cutoff = time.monotonic() - FAILED_LOGIN_WINDOW_SECONDS
    recent = [t for t in failed_logins.get(email, []) if t > cutoff]
    failed_logins[email] = recent
    if len(recent) >= MAX_FAILED_LOGINS:
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again in 15 minutes.")


def record_failed_login(email: str) -> None:
    failed_logins.setdefault(email, []).append(time.monotonic())
