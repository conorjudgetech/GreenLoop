from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.auth import current_business
from app.db import as_dict, get_db, get_or_404, require, utcnow
from app.models import Bag, BagOrder, Business

router = APIRouter()
# Source: https://docs.stripe.com/api/checkout/sessions/create#create_checkout_session-expires_at
CHECKOUT_MINUTES = 31
HOLD = timedelta(minutes=CHECKOUT_MINUTES + 1)
BAG_KEYS = (
    "id",
    "title",
    "price_cents",
    "worth_cents",
    "quantity",
    "collect_from",
    "collect_to",
    "photo_url",
    "status",
)


def holding(now: datetime):
    reserved = (BagOrder.status == "reserved") & (BagOrder.created_at > now - HOLD)
    return or_(BagOrder.status.in_(("paid", "collected")), reserved)


def taken(db: Session, bag: Bag) -> int:
    query = select(func.count(BagOrder.id)).where(BagOrder.bag_id == bag.id, holding(utcnow()))
    return db.scalar(query) or 0


def is_open(bag: Bag) -> bool:
    return bag.status == "open" and bag.collect_to > utcnow()


def public_bag(db: Session, bag: Bag, viewer: Business | None = None) -> dict:
    out = {key: value for key, value in as_dict(bag).items() if key in BAG_KEYS}
    out["left"] = max(0, bag.quantity - taken(db, bag))
    out["open"] = is_open(bag)
    out["mine"] = bool(viewer and viewer.id == bag.business_id)
    return out


def own_bag_out(db: Session, bag: Bag) -> dict:
    reserved = taken(db, bag)
    collected = select(func.count(BagOrder.id)).where(
        BagOrder.bag_id == bag.id, BagOrder.status == "collected"
    )
    return {
        **as_dict(bag),
        "reserved": reserved,
        "left": max(0, bag.quantity - reserved),
        "collected": db.scalar(collected) or 0,
    }


def own_bag(db: Session, bag_id: str, business: Business) -> Bag:
    bag = get_or_404(db, Bag, bag_id, "That bag")
    require(bag.business_id == business.id, 403, "not_yours", "That bag is not yours.")
    return bag


class NewBag(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    # Source: https://docs.stripe.com/currencies#minimum-and-maximum-charge-amounts
    price_cents: int = Field(ge=50, le=100_000)
    worth_cents: int = Field(ge=50, le=100_000)
    quantity: int = Field(ge=1, le=100)
    collect_from: datetime
    collect_to: datetime

    @model_validator(mode="after")
    def check(self):
        if self.worth_cents < self.price_cents:
            raise ValueError("worth must be at least the price")
        if self.collect_to <= self.collect_from:
            raise ValueError("collection must end after it starts")
        if self.collect_from.tzinfo is None or self.collect_to.tzinfo is None:
            raise ValueError("collection times need a time zone")
        return self


@router.post("/bags", status_code=201)
def create_bag(
    body: NewBag, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    require(body.collect_to > utcnow(), 422, "window_over", "That collection time has passed.")
    bag = Bag(business_id=business.id, **body.model_dump())
    db.add(bag)
    db.commit()
    return own_bag_out(db, bag)


@router.post("/bags/{bag_id}/photo")
def change_bag_photo(
    bag_id: str,
    photo: UploadFile = File(...),
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    from app.listings import save_photo

    bag = own_bag(db, bag_id, business)
    bag.photo_url = save_photo(db, business, photo)[2]
    db.commit()
    return own_bag_out(db, bag)


@router.get("/bags")
def list_bags(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    query = select(Bag).where(Bag.business_id == business.id).order_by(Bag.collect_from.desc())
    return [own_bag_out(db, bag) for bag in db.scalars(query)]


@router.get("/bags/{bag_id}")
def get_bag(
    bag_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    bag = own_bag(db, bag_id, business)
    return {**own_bag_out(db, bag)}


@router.post("/bags/{bag_id}/close")
def close_bag(
    bag_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    bag = own_bag(db, bag_id, business)
    bag.status = "closed"
    db.commit()
    return own_bag_out(db, bag)
