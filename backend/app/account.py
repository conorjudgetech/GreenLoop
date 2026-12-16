from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import auth, steps
from app.auth import current_business
from app.db import ApiError, as_dict, get_db, require, utcnow
from app.deals import cancel_deal
from app.models import (
    OPEN_DEAL,
    Area,
    Business,
    Connection,
    Deal,
    DealEvent,
    Listing,
    Passkey,
    Rules,
    Signal,
    Want,
    area_of,
)

router = APIRouter()


def business_out(business: Business) -> dict:
    keys = (
        "id",
        "email",
        "name",
        "kind",
        "area",
        "phone",
        "payouts_ready",
        "card_brand",
        "card_last4",
        "address",
        "closes_at",
    )
    return {key: getattr(business, key) for key in keys}


# See also: https://fastapi.tiangolo.com/tutorial/body-fields/#declare-model-attributes
class Register(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=8)
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["business", "charity", "individual"] = "business"
    area: Area | None = None
    address: str | None = Field(None, min_length=3, max_length=200)

    @field_validator("password")
    @classmethod
    def fits_in_bcrypt(cls, password: str) -> str:
        if len(password.encode()) > auth.BCRYPT_MAX_BYTES:
            raise ValueError(f"use at most {auth.BCRYPT_MAX_BYTES} bytes")
        return password


class Login(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)


class ProfileChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    area: Area | None = None
    phone: str | None = Field(None, max_length=40)


@router.post("/auth/register", status_code=201)
def register(body: Register, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(Business).where(Business.email == email)):
        raise ApiError(409, "email_taken", "An account with that email already exists.")
    area = body.area
    if body.kind == "individual":
        require(bool(body.address), 422, "no_address", "Add your address.")
        area = area_of(body.address)
        require(
            area is not None,
            422,
            "unknown_address",
            "That address is outside the areas GreenLoop covers. Add the Dublin district.",
        )
    require(area is not None, 422, "no_area", "Choose your area.")
    business = Business(
        email=email,
        password_hash=auth.hash_password(body.password),
        name=body.name.strip(),
        kind=body.kind,
        area=area,
        address=body.address if body.kind == "individual" else None,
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


@router.patch("/me")
def change_me(
    body: ProfileChange,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None or key == "phone":
            setattr(business, key, value)
    db.commit()
    return business_out(business)


@router.get("/me/export")
def export(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    def rows(model, *where):
        return list(db.scalars(select(model).where(*where)))

    deals = rows(Deal, or_(Deal.seller_id == business.id, Deal.buyer_id == business.id))
    by_id = {deal.id: deal for deal in deals}
    return {
        "business": as_dict(business, exclude=("password_hash",)),
        "rules": as_dict(business.rules),
        "listings": [as_dict(x) for x in rows(Listing, Listing.seller_id == business.id)],
        "wants": [as_dict(x) for x in rows(Want, Want.business_id == business.id)],
        "deals": [as_dict(x, exclude=("pass_code",)) for x in deals],
        "deal_events": [
            steps.event_out(x, by_id[x.deal_id], business)
            for x in rows(DealEvent, DealEvent.deal_id.in_(by_id))
        ],
        "signals": [as_dict(x) for x in rows(Signal, Signal.business_id == business.id)],
        "connections": [
            as_dict(x, exclude=("access_token",))
            for x in rows(Connection, Connection.business_id == business.id)
        ],
        "passkeys": [
            as_dict(x, exclude=("public_key",))
            for x in rows(Passkey, Passkey.business_id == business.id)
        ],
    }


@router.delete("/me", status_code=204)
def delete_me(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    open_deals = select(Deal).where(
        or_(Deal.seller_id == business.id, Deal.buyer_id == business.id),
        Deal.status.in_(OPEN_DEAL),
    )
    for deal in db.scalars(open_deals):
        cancel_deal(db, deal, business, f"{business.name} closed its GreenLoop account.")
    for listing in db.scalars(select(Listing).where(Listing.seller_id == business.id)):
        if listing.status in ("draft", "live", "agreed"):
            listing.status = "withdrawn"
    for model in (
        Want,
        Connection,
        Signal,
        Passkey,
    ):
        for row in db.scalars(select(model).where(model.business_id == business.id)):
            db.delete(row)
    business.name = "Deleted business"
    business.email = f"deleted-{business.id}@deleted.invalid"
    business.password_hash = "!"
    business.phone = None
    business.deleted_at = utcnow()
    db.commit()
    return Response(status_code=204)
