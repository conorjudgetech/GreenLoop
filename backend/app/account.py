from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.auth import current_business
from app.db import ApiError, get_db
from app.models import (
    Area,
    Business,
    Rules,
)

router = APIRouter()


def business_out(business: Business) -> dict:
    keys = (
        "id",
        "email",
        "name",
        "kind",
        "area",
        "payouts_ready",
        "card_brand",
        "card_last4",
    )
    return {key: getattr(business, key) for key in keys}


# See also: https://fastapi.tiangolo.com/tutorial/body-fields/#declare-model-attributes
class Register(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=8)
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["business", "charity"] = "business"
    area: Area

    @field_validator("password")
    @classmethod
    def fits_in_bcrypt(cls, password: str) -> str:
        if len(password.encode()) > auth.BCRYPT_MAX_BYTES:
            raise ValueError(f"use at most {auth.BCRYPT_MAX_BYTES} bytes")
        return password


class Login(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)


@router.post("/auth/register", status_code=201)
def register(body: Register, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(Business).where(Business.email == email)):
        raise ApiError(409, "email_taken", "An account with that email already exists.")
    business = Business(
        email=email,
        password_hash=auth.hash_password(body.password),
        name=body.name.strip(),
        kind=body.kind,
        area=body.area,
    )
    business.rules = Rules()
    db.add(business)
    db.commit()
    return {"token": auth.make_token(business.id), "business": business_out(business)}


# Source: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#authentication-responses
@router.post("/auth/login")
def login(body: Login, db: Session = Depends(get_db)):
    email = body.email.lower()
    auth.check_login_allowed(email)
    business = db.scalar(select(Business).where(Business.email == email))
    if business is None or not auth.check_password(body.password, business.password_hash):
        auth.record_failed_login(email)
        raise ApiError(401, "wrong_login", "That email and password do not match.")
    auth.failed_logins.pop(email, None)
    return {"token": auth.make_token(business.id), "business": business_out(business)}


@router.get("/me")
def me(business: Business = Depends(current_business)):
    return business_out(business)
