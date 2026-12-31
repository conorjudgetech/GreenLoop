import re
from typing import Literal

from fastapi import APIRouter, Depends, File, Response, UploadFile
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import auth, payments, places, steps
from app.admin import is_operator
from app.auth import current_business
from app.db import ApiError, as_dict, get_db, require, utcnow
from app.deals import cancel_deal
from app.listings import save_photo
from app.models import (
    OPEN_DEAL,
    Area,
    Business,
    Connection,
    Deal,
    DealEvent,
    Identity,
    Listing,
    Passkey,
    Photo,
    PushSubscription,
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
        "face_url",
        "address",
        "closes_at",
        "collect_days",
        "collect_at",
        "person_name",
        "sells_food",
    )
    return {key: getattr(business, key) for key in keys} | {"operator": is_operator(business)}


# See also: https://fastapi.tiangolo.com/tutorial/body-fields/#declare-model-attributes
class Register(BaseModel):
    email: str = Field("", max_length=255)
    password: str = Field("", max_length=200)
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["business", "charity", "individual"] = "business"
    area: Area | None = None
    address: str | None = Field(None, min_length=3, max_length=200)
    person_name: str = Field("", max_length=60)
    sells_food: bool = False
    identity: str = ""

    @field_validator("password")
    @classmethod
    def fits_in_bcrypt(cls, password: str) -> str:
        if len(password.encode()) > auth.BCRYPT_MAX_BYTES:
            raise ValueError(f"use at most {auth.BCRYPT_MAX_BYTES} bytes")
        return password

    @model_validator(mode="after")
    def signs_in_somehow(self):
        if not self.identity:
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.email):
                raise ValueError("add a valid email")
            if len(self.password) < 8:
                raise ValueError("use a password of at least 8 characters")
        return self


class Login(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)


class ProfileChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    area: Area | None = None
    address: str | None = Field(None, min_length=3, max_length=200)
    collect_days: str | None = Field(None, pattern=r"^[0-6](,[0-6]){0,6}$")
    collect_at: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    phone: str | None = Field(None, max_length=40)
    closes_at: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    person_name: str | None = Field(None, max_length=60)
    sells_food: bool | None = None


def placed(text: str) -> dict:
    found = places.place_for(text.strip())
    if found:
        return {key: found[key] for key in ("area", "lat", "lon")} | {"address": found["label"]}
    area = area_of(text)
    require(
        area is not None,
        422,
        "unknown_address",
        "That address is outside the areas GreenLoop covers. Add the Dublin district.",
    )
    return {"area": area, "lat": None, "lon": None, "address": text.strip()}


@router.post("/auth/register", status_code=201)
def register(body: Register, db: Session = Depends(get_db)):
    who = auth.read_claims(body.identity, "identity") if body.identity else None
    email = who["email"] if who else body.email.lower()
    if db.scalar(select(Business).where(Business.email == email)):
        raise ApiError(409, "email_taken", "An account with that email already exists.")
    if body.kind == "individual":
        require(bool(body.address), 422, "no_address", "Add your address.")
    where = placed(body.address) if body.address else {"area": body.area}
    require(where["area"] is not None, 422, "no_area", "Add your address.")
    business = Business(
        email=email,
        password_hash=auth.hash_password(body.password) if not who else "!",
        name=body.name.strip(),
        kind=body.kind,
        person_name=body.person_name.strip(),
        sells_food=body.sells_food and body.kind != "individual",
        **where,
    )
    business.rules = Rules()
    db.add(business)
    if who:
        db.flush()
        db.add(
            Identity(
                business_id=business.id, provider=who["provider"], subject=who["sub"], email=email
            )
        )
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


# Source: https://fastapi.tiangolo.com/tutorial/body-updates/#partial-updates-with-patch
@router.patch("/me")
def change_me(
    body: ProfileChange,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    changes = body.model_dump(exclude_unset=True)
    if changes.get("address"):
        changes |= placed(changes["address"])
    for key, value in changes.items():
        if value is not None or key in ("phone", "closes_at", "lat", "lon"):
            setattr(business, key, value)
    db.commit()
    return business_out(business)


# Source: https://fastapi.tiangolo.com/tutorial/request-forms-and-files/#define-file-and-form-parameters
@router.post("/me/face")
def change_face(
    photo: UploadFile = File(...),
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    business.face_url = save_photo(db, business, photo)[2]
    db.commit()
    return business_out(business)


@router.delete("/me/face")
def remove_face(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    business.face_url = None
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
    for model in (Want, Connection, Signal, Passkey, PushSubscription, Identity):
        for row in db.scalars(select(model).where(model.business_id == business.id)):
            db.delete(row)
    face = business.face_url and db.get(Photo, business.face_url.rsplit("/", 1)[-1])
    if face:
        db.delete(face)
    business.name = "Deleted business"
    business.person_name = ""
    business.face_url = None
    business.email = f"deleted-{business.id}@deleted.invalid"
    business.password_hash = "!"
    business.phone = None
    business.address = business.lat = business.lon = None
    payments.forget_card(business)
    business.stripe_customer_id = business.stripe_account_id = None
    business.payouts_ready = False
    business.deleted_at = utcnow()
    db.commit()
    return Response(status_code=204)
