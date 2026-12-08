from datetime import timedelta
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
