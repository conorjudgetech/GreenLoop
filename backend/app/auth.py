from datetime import timedelta
from time import monotonic
from typing import Annotated

import bcrypt
import jwt
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.errors import ApiError
from app.models import Business, utcnow

# Source: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#input-limits-of-bcrypt
BCRYPT_MAX_BYTES = 72
TOKEN_DAYS = 7
# Source: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#login-throttling
MAX_FAILED_LOGINS = 5
FAILED_LOGIN_WINDOW_SECONDS = 15 * 60
failed_logins: dict[str, list[float]] = {}


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.bcrypt_rounds)
    return bcrypt.hashpw(password.encode(), salt).decode()


def check_password(password: str, password_hash: str) -> bool:
    if len(password.encode()) > BCRYPT_MAX_BYTES:
        return False
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def make_token(business_id: str) -> str:
    claims = {"sub": business_id, "exp": utcnow() + timedelta(days=TOKEN_DAYS)}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


# Source: https://pyjwt.readthedocs.io/en/stable/usage.html#requiring-presence-of-claims
def read_token(token: str) -> str:
    try:
        claims = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError as error:
        raise ApiError(401, "not_signed_in", "Please sign in again.") from error
    return claims["sub"]


def current_business(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> Business:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer":
        raise ApiError(401, "not_signed_in", "Please sign in.")
    business = session.get(Business, read_token(token))
    if business is None:
        raise ApiError(401, "not_signed_in", "Please sign in again.")
    return business


def check_login_allowed(email: str) -> None:
    cutoff = monotonic() - FAILED_LOGIN_WINDOW_SECONDS
    recent = [failed_at for failed_at in failed_logins.get(email, []) if failed_at > cutoff]
    failed_logins[email] = recent
    if len(recent) >= MAX_FAILED_LOGINS:
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again in 15 minutes.")


def record_failed_login(email: str) -> None:
    failed_logins.setdefault(email, []).append(monotonic())
