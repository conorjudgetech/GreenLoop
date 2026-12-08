from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.db import get_session
from app.errors import ApiError
from app.models import Business

router = APIRouter()


class Register(BaseModel):
    email: str
    password: str = Field(min_length=8)
    name: str
    kind: str = "business"
    area: str

    @field_validator("password")
    @classmethod
    def fits_in_bcrypt(cls, password: str) -> str:
        if len(password.encode()) > auth.BCRYPT_MAX_BYTES:
            raise ValueError(f"use at most {auth.BCRYPT_MAX_BYTES} bytes")
        return password


def business_out(business: Business) -> dict[str, str]:
    return {
        "id": business.id,
        "email": business.email,
        "name": business.name,
        "kind": business.kind,
        "area": business.area,
    }


@router.post("/auth/register", status_code=201)
def register(body: Register, session: Annotated[Session, Depends(get_session)]):
    email = body.email.lower()
    if session.scalar(select(Business).where(Business.email == email)):
        raise ApiError(409, "email_taken", "An account with that email already exists.")
    business = Business(
        email=email,
        password_hash=auth.hash_password(body.password),
        name=body.name,
        kind=body.kind,
        area=body.area,
    )
    session.add(business)
    session.commit()
    return {"business": business_out(business)}
