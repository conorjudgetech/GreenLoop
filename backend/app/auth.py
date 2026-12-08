from datetime import timedelta

import bcrypt
import jwt

from app.config import settings
from app.models import utcnow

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
