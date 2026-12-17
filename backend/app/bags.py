import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app import ai, mail, payments, push, steps
from app.auth import current_business, optional_business
from app.config import settings
from app.db import ApiError, as_dict, get_db, get_or_404, require, utcnow
from app.models import Bag, BagOrder, Business, apart_km

router = APIRouter()
# Source: https://docs.stripe.com/api/checkout/sessions/create#create_checkout_session-expires_at
CHECKOUT_MINUTES = 31
HOLD = timedelta(minutes=CHECKOUT_MINUTES + 1)
MAX_WRONG_CODES = 5
wrong_codes: dict[str, int] = {}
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


# See also: https://docs.python.org/3/library/zoneinfo.html#using-zoneinfo
def bag_times(now: datetime | None = None, days_ago: int = 0) -> tuple[datetime, datetime]:
    local = (now or utcnow()).astimezone(ai.DUBLIN) - timedelta(days=days_ago)
    start = local.replace(hour=17, minute=30, second=0, microsecond=0)
    end = start.replace(hour=18, minute=0)
    if days_ago == 0 and end <= local:
        start, end = start + timedelta(days=1), end + timedelta(days=1)
    return start, end


def lock_bag(db: Session, bag_id: str) -> None:
    db.execute(update(Bag).where(Bag.id == bag_id).values(status=Bag.status))


def holding(now: datetime):
    reserved = (BagOrder.status == "reserved") & (BagOrder.created_at > now - HOLD)
    return or_(BagOrder.status.in_(("paid", "collected")), reserved)


def taken(db: Session, bag: Bag) -> int:
    query = select(func.count(BagOrder.id)).where(BagOrder.bag_id == bag.id, holding(utcnow()))
    return db.scalar(query) or 0


def drop_stale(db: Session, bag: Bag) -> None:
    stale = select(BagOrder).where(
        BagOrder.bag_id == bag.id,
        BagOrder.status == "reserved",
        BagOrder.created_at <= utcnow() - HOLD,
    )
    for order in db.scalars(stale):
        order.status = "cancelled"


def is_open(bag: Bag) -> bool:
    return bag.status == "open" and bag.collect_to > utcnow()


def public_bag(db: Session, bag: Bag, viewer: Business | None = None) -> dict:
    out = {key: value for key, value in as_dict(bag).items() if key in BAG_KEYS}
    # See also: https://en.wikipedia.org/wiki/Haversine_formula
    out["distance_km"] = apart_km(viewer, bag.business) if viewer else None
    out["left"] = max(0, bag.quantity - taken(db, bag))
    out["open"] = is_open(bag)
    out["mine"] = bool(viewer and viewer.id == bag.business_id)
    out["business"] = {
        "name": bag.business.name,
        "area": bag.business.area,
        "address": bag.business.address,
        "face_url": bag.business.face_url,
    }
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


def order_for_business(order: BagOrder) -> dict:
    return as_dict(order, exclude=("code", "token", "payment_ref"))


def bag_pass(order: BagOrder) -> dict:
    bag = order.bag
    return {
        "code": order.code,
        "scan_url": f"/scan/bags/{bag.id}?code={order.code}",
        "number": steps.pass_number(order.code, order.id),
        "item": bag.title,
        "from": bag.business.name,
        "to": order.business.name if order.business else order.email,
        "collect_to": bag.collect_to.isoformat(),
        "price_cents": bag.price_cents,
    }


def order_out(db: Session, order: BagOrder) -> dict:
    ready = order.status in ("paid", "collected")
    return {
        "pass": bag_pass(order) if ready else None,
        "token": order.token,
        "email": order.email,
        "status": order.status,
        "code": order.code if ready else None,
        "paid_at": order.paid_at.isoformat() if order.paid_at else None,
        "collected_at": order.collected_at.isoformat() if order.collected_at else None,
        "bag": public_bag(db, order.bag),
    }


def own_bag(db: Session, bag_id: str, business: Business) -> Bag:
    bag = get_or_404(db, Bag, bag_id, "That bag")
    require(bag.business_id == business.id, 403, "not_yours", "That bag is not yours.")
    return bag


def new_code(db: Session, bag: Bag) -> str:
    used = set(db.scalars(select(BagOrder.code).where(BagOrder.bag_id == bag.id)))
    while True:
        # Source: https://docs.python.org/3/library/secrets.html#secrets.randbelow
        code = f"{secrets.randbelow(10_000):04d}"
        if code not in used:
            return code


def mark_paid(order: BagOrder, payment_ref: str) -> None:
    order.status, order.payment_ref, order.paid_at = "paid", payment_ref, utcnow()


def ordered(db: Session, order: BagOrder) -> None:
    bag = order.bag or db.get(Bag, order.bag_id)
    start, end = (moment.astimezone(ai.DUBLIN) for moment in (bag.collect_from, bag.collect_to))
    text = f"To collect {start:%H:%M} to {end:%H:%M}."
    push.later(db, bag.business_id, f"{bag.title} ordered", text, f"/bag/{bag.id}")
    mail.bag_pass(db, order, bag)


def start_checkout(order: BagOrder) -> str:
    bag, business = order.bag, order.bag.business
    intent = {"metadata": {"bag_order_id": order.id}}
    if business.stripe_account_id and business.payouts_ready:
        intent["transfer_data"] = {"destination": business.stripe_account_id}
    product = {"name": bag.title, "description": f"From {business.name} on GreenLoop"}
    expires = utcnow() + timedelta(minutes=CHECKOUT_MINUTES)
    session = payments.stripe_api().checkout.Session.create(
        mode="payment",
        # Source: https://docs.stripe.com/api/checkout/sessions/create?api-version=2024-12-18.acacia#create_checkout_session-payment_method_types
        payment_method_types=["card"],
        line_items=[
            {
                "quantity": 1,
                "price_data": {
                    "currency": "eur",
                    "unit_amount": bag.price_cents,
                    "product_data": product,
                },
            }
        ],
        payment_intent_data=intent,
        metadata={"bag_order_id": order.id},
        client_reference_id=order.id,
        customer_email=order.email,
        expires_at=int(expires.timestamp()),
        # Source: https://docs.stripe.com/payments/checkout/custom-success-page?payment-ui=stripe-hosted#modify-the-success-url
        success_url=f"{settings.public_url}/orders/{order.token}?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{settings.public_url}/bags/{bag.id}",
    )
    return session.url


def fulfil(db: Session, session) -> None:
    order_id = (session.get("metadata") or {}).get("bag_order_id", "")
    db.execute(update(BagOrder).where(BagOrder.id == order_id).values(status=BagOrder.status))
    order = db.get(BagOrder, order_id)
    # Source: https://docs.stripe.com/checkout/fulfillment?ui=full-page#create-fulfillment-function
    if order is None or session.get("payment_status") == "unpaid":
        db.commit()
        return
    payment_ref = session.get("payment_intent")
    if order.status == "reserved":
        mark_paid(order, payment_ref)
        ordered(db, order)
    elif order.payment_ref != payment_ref:
        payments.stripe_api().Refund.create(payment_intent=payment_ref)
    db.commit()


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
    query = select(BagOrder).where(BagOrder.bag_id == bag.id, holding(utcnow()))
    orders = db.scalars(query.order_by(BagOrder.created_at))
    return {**own_bag_out(db, bag), "orders": [order_for_business(order) for order in orders]}


@router.post("/bags/{bag_id}/close")
def close_bag(
    bag_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    bag = own_bag(db, bag_id, business)
    bag.status = "closed"
    db.commit()
    return own_bag_out(db, bag)


class Collect(BaseModel):
    code: str = Field(pattern=r"^\d{4}$")


@router.post("/bags/{bag_id}/collect")
def collect(
    bag_id: str,
    body: Collect,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    bag = own_bag(db, bag_id, business)
    tries = wrong_codes.get(bag.id, 0)
    # See also: https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/429
    require(tries < MAX_WRONG_CODES, 429, "too_many_attempts", "Too many wrong codes.")
    query = select(BagOrder).where(
        BagOrder.bag_id == bag.id, BagOrder.status.in_(("paid", "collected"))
    )
    # Source: https://docs.python.org/3/library/hmac.html#hmac.compare_digest
    order = next((o for o in db.scalars(query) if hmac.compare_digest(body.code, o.code)), None)
    if order is None:
        wrong_codes[bag.id] = tries + 1
        raise ApiError(422, "wrong_code", "That code does not match a paid order.")
    require(order.status == "paid", 409, "already_collected", "That order is already collected.")
    order.status, order.collected_at = "collected", utcnow()
    db.commit()
    return order_for_business(order)


@router.get("/public/bags")
def open_bags(db: Session = Depends(get_db), viewer: Business | None = Depends(optional_business)):
    query = (
        select(Bag)
        .join(Bag.business)
        .where(Bag.status == "open", Bag.collect_to > utcnow(), Business.deleted_at.is_(None))
    )
    bags = db.scalars(query.order_by(Bag.collect_from))
    return [public_bag(db, bag, viewer) for bag in bags]


@router.get("/public/bags/{bag_id}")
def read_bag(
    bag_id: str,
    db: Session = Depends(get_db),
    viewer: Business | None = Depends(optional_business),
):
    bag = get_or_404(db, Bag, bag_id, "That bag")
    require(bag.business.deleted_at is None, 404, "not_found", "That bag was not found.")
    return public_bag(db, bag, viewer)


class PlaceOrder(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)


@router.post("/public/bags/{bag_id}/orders", status_code=201)
def place_order(
    bag_id: str,
    body: PlaceOrder,
    db: Session = Depends(get_db),
    person: Business | None = Depends(optional_business),
):
    lock_bag(db, bag_id)
    bag = get_or_404(db, Bag, bag_id, "That bag")
    require(is_open(bag), 409, "closed", "This bag is closed.")
    require(person is None or person.id != bag.business_id, 409, "own_bag", "This bag is yours.")
    drop_stale(db, bag)
    email = body.email.lower()
    same = select(BagOrder.id).where(
        BagOrder.bag_id == bag.id, BagOrder.email == email, holding(utcnow())
    )
    require(db.scalar(same) is None, 409, "already_ordered", "That email has an order here.")
    require(taken(db, bag) < bag.quantity, 409, "sold_out", "Sold out.")
    order = BagOrder(
        bag_id=bag.id,
        email=email,
        code=new_code(db, bag),
        token=secrets.token_urlsafe(24),
        business_id=person.id if person and person.kind == "individual" else None,
    )
    db.add(order)
    if not payments.live():
        mark_paid(order, f"sim_{secrets.token_hex(8)}")
        ordered(db, order)
        db.commit()
        return {"order": order_out(db, order)}
    db.commit()
    try:
        checkout_url = start_checkout(order)
    except Exception:
        order.status = "cancelled"
        db.commit()
        raise
    return {"order": order_out(db, order), "checkout_url": checkout_url}


@router.get("/public/orders/{token}")
def read_order(token: str, session_id: str = "", db: Session = Depends(get_db)):
    order = db.scalar(select(BagOrder).where(BagOrder.token == token))
    require(order is not None, 404, "not_found", "That order was not found.")
    if session_id and payments.live() and order.status == "reserved":
        session = payments.stripe_api().checkout.Session.retrieve(session_id)
        if (session.get("metadata") or {}).get("bag_order_id") == order.id:
            fulfil(db, session)
            db.refresh(order)
    return order_out(db, order)
