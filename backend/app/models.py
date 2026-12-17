import math
import re
from datetime import datetime
from typing import Literal

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.db import Base, UTCDateTime, new_id, utcnow

AREAS = {
    "Stoneybatter": (53.3530, -6.2840),
    "Smithfield": (53.3489, -6.2780),
    "The Liberties": (53.3410, -6.2780),
    "Phibsborough": (53.3600, -6.2730),
    "Temple Bar": (53.3455, -6.2640),
    "Portobello": (53.3320, -6.2650),
    "Ringsend": (53.3410, -6.2270),
    "Drumcondra": (53.3700, -6.2560),
    "Rathmines": (53.3240, -6.2650),
    "Inchicore": (53.3390, -6.3170),
}
CATEGORIES = (
    "food_beverage",
    "packaging_containers",
    "furniture_equipment",
    "textiles",
    "raw_materials",
    "horticulture_organic",
    "office_supplies",
    "electronics",
    "other",
)
OPEN_DEAL = ("agreed", "approved", "paid")
Area = Literal[*AREAS]
Category = Literal[*CATEGORIES]
CONDITIONS = ("New", "Good", "Imperfect", "By-product")
Condition = Literal[*CONDITIONS]


DISTRICTS = {
    "dublin 1": "Smithfield",
    "dublin 2": "Temple Bar",
    "dublin 4": "Ringsend",
    "dublin 6": "Rathmines",
    "dublin 7": "Stoneybatter",
    "dublin 8": "The Liberties",
    "dublin 9": "Drumcondra",
}


def area_of(address: str) -> str | None:
    lowered = address.lower()
    for area in AREAS:
        if area.lower() in lowered:
            return area
    for district, area in DISTRICTS.items():
        if re.search(rf"\b{district}\b", lowered) or re.search(
            rf"\bd{district.split()[1]}\b", lowered
        ):
            return area
    return None


# Source: https://en.wikipedia.org/wiki/Haversine_formula
def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)), 1)


# See also: https://docs.sqlalchemy.org/en/20/orm/declarative_mixins.html#mixing-in-columns
def id_column() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=new_id)


def created_column() -> Mapped[datetime]:
    return mapped_column(UTCDateTime, default=utcnow)


def fk(target: str, nullable: bool = False) -> Mapped:
    return mapped_column(String(36), ForeignKey(target), index=True, nullable=nullable)


class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[str] = id_column()
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="business")
    area: Mapped[str] = mapped_column(String(40))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    phone: Mapped[str | None] = mapped_column(String(40))
    face_url: Mapped[str | None] = mapped_column(String(255))
    closes_at: Mapped[str | None] = mapped_column(String(5))
    collect_days: Mapped[str] = mapped_column(String(20), default="3")
    collect_at: Mapped[str] = mapped_column(String(5), default="16:00")
    person_name: Mapped[str] = mapped_column(String(60), default="")
    sells_food: Mapped[bool] = mapped_column(Boolean, default=False)
    address: Mapped[str | None] = mapped_column(String(200))
    stripe_account_id: Mapped[str | None] = mapped_column(String(80))
    payouts_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(80))
    card_payment_method_id: Mapped[str | None] = mapped_column(String(80))
    card_brand: Mapped[str | None] = mapped_column(String(20))
    card_last4: Mapped[str | None] = mapped_column(String(4))
    created_at: Mapped[datetime] = created_column()
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    rules: Mapped["Rules"] = relationship(lazy="joined")


ORIGINS = {
    "sensor": "bin",
    "assistant": "assistant",
    "photo": "photo",
    "text": "words",
    "square": "till",
}


def origin_of(listing: "Listing") -> dict:
    return {"kind": ORIGINS.get(listing.source, "form"), "name": listing.origin_name}


def place_of(business: Business) -> tuple[float, float]:
    if business.lat is None or business.lon is None:
        return AREAS[business.area]
    return business.lat, business.lon


def apart_km(a: Business, b: Business) -> float:
    return km_between(place_of(a), place_of(b))


class Rules(Base):
    __tablename__ = "rules"
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    floor_percent: Mapped[int] = mapped_column(Integer, default=90)
    monthly_budget_cents: Mapped[int] = mapped_column(Integer, default=0)
    max_distance_km: Mapped[int] = mapped_column(Integer, default=5)
    auto_approve_donations: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_approve_free: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_approve_sales: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_list_signals: Mapped[bool] = mapped_column(Boolean, default=False)
    bin_full_kg: Mapped[float] = mapped_column(Float, default=20)


class Listing(Base):
    __tablename__ = "listings"
    id: Mapped[str] = id_column()
    seller_id: Mapped[str] = fk("businesses.id")
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[int] = mapped_column(Integer)
    unit: Mapped[str] = mapped_column(String(20), default="pieces")
    condition: Mapped[str] = mapped_column(String(20), default="Good")
    brand: Mapped[str] = mapped_column(String(60), default="")
    condition_reason: Mapped[str] = mapped_column(String(200), default="")
    price_reason: Mapped[str] = mapped_column(String(240), default="")
    weight_kg: Mapped[float] = mapped_column(Float, default=0)
    price_cents: Mapped[int] = mapped_column(Integer, default=0)
    suggested_low_cents: Mapped[int] = mapped_column(Integer, default=0)
    suggested_high_cents: Mapped[int] = mapped_column(Integer, default=0)
    photo_url: Mapped[str | None] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(20), default="text")
    origin_name: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    ai_model: Mapped[str] = mapped_column(String(60), default="")
    prompt_version: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = created_column()
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    seller: Mapped[Business] = relationship(lazy="joined")


class Want(Base):
    __tablename__ = "wants"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    text: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[int | None] = mapped_column(Integer)
    max_price_cents: Mapped[int] = mapped_column(Integer, default=0)
    met_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = created_column()
    business: Mapped[Business] = relationship(lazy="joined")


class Deal(Base):
    __tablename__ = "deals"
    id: Mapped[str] = id_column()
    listing_id: Mapped[str] = fk("listings.id")
    seller_id: Mapped[str] = fk("businesses.id")
    buyer_id: Mapped[str] = fk("businesses.id")
    want_id: Mapped[str | None] = mapped_column(String(36), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    price_cents: Mapped[int] = mapped_column(Integer)
    weight_kg: Mapped[float] = mapped_column(Float, default=0)
    pickup_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    handover: Mapped[str] = mapped_column(String(10), default="collect")
    mode: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="agreed", index=True)
    seller_approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    buyer_approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    payment_ref: Mapped[str | None] = mapped_column(String(120))
    pass_code: Mapped[str | None] = mapped_column(String(4))
    created_at: Mapped[datetime] = created_column()
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    listing: Mapped[Listing] = relationship(lazy="joined")
    seller: Mapped[Business] = relationship(foreign_keys=[seller_id], lazy="joined")
    buyer: Mapped[Business] = relationship(foreign_keys=[buyer_id], lazy="joined")


class DealEvent(Base):
    __tablename__ = "deal_events"
    id: Mapped[str] = id_column()
    deal_id: Mapped[str] = fk("deals.id")
    at: Mapped[datetime] = created_column()
    actor: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class Signal(Base):
    __tablename__ = "signals"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    source: Mapped[str] = mapped_column(String(20))
    item: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    unit: Mapped[str] = mapped_column(String(20), default="pieces")
    reason: Mapped[str] = mapped_column(String(20))
    origin_name: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="new")
    created_at: Mapped[datetime] = created_column()


class Connection(Base):
    __tablename__ = "connections"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    provider: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(60), default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="connected")
    access_token: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_column()


class Passkey(Base):
    __tablename__ = "passkeys"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    credential_id: Mapped[str] = mapped_column(String(255), unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = created_column()


class PasskeyChallenge(Base):
    __tablename__ = "passkey_challenges"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    purpose: Mapped[str] = mapped_column(String(20))
    deal_id: Mapped[str | None] = mapped_column(String(36))
    challenge: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = created_column()
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    endpoint: Mapped[str] = mapped_column(String(2048), unique=True)
    p256dh: Mapped[str] = mapped_column(String(100))
    auth: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = created_column()


class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    media_type: Mapped[str] = mapped_column(String(20))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = created_column()


class Bag(Base):
    __tablename__ = "bags"
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    title: Mapped[str] = mapped_column(String(120), default="Evening bag")
    price_cents: Mapped[int] = mapped_column(Integer)
    worth_cents: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    collect_from: Mapped[datetime] = mapped_column(UTCDateTime)
    collect_to: Mapped[datetime] = mapped_column(UTCDateTime)
    photo_url: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    created_at: Mapped[datetime] = created_column()
    business: Mapped[Business] = relationship(lazy="joined")


class BagOrder(Base):
    __tablename__ = "bag_orders"
    __table_args__ = (UniqueConstraint("bag_id", "code"),)
    id: Mapped[str] = id_column()
    bag_id: Mapped[str] = fk("bags.id")
    business_id: Mapped[str | None] = fk("businesses.id", nullable=True)
    email: Mapped[str] = mapped_column(String(255))
    code: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(20), default="reserved")
    payment_ref: Mapped[str | None] = mapped_column(String(120))
    token: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = created_column()
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    collected_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    bag: Mapped[Bag] = relationship(lazy="joined")
    business: Mapped[Business | None] = relationship(lazy="joined")


class Identity(Base):
    __tablename__ = "identities"
    __table_args__ = (UniqueConstraint("provider", "subject"),)
    id: Mapped[str] = id_column()
    business_id: Mapped[str] = fk("businesses.id")
    provider: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = created_column()


class ModelCall(Base):
    __tablename__ = "model_calls"
    id: Mapped[str] = id_column()
    kind: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(60))
    ok: Mapped[bool] = mapped_column(Boolean)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created_column()


class CourierBooking(Base):
    __tablename__ = "courier_bookings"
    id: Mapped[str] = id_column()
    deal_id: Mapped[str] = fk("deals.id")
    job_id: Mapped[str] = mapped_column(String(64))
    delivery_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30))
    price_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    pickup_eta: Mapped[datetime | None] = mapped_column(UTCDateTime)
    delivery_eta: Mapped[datetime | None] = mapped_column(UTCDateTime)
    tracker_url: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = created_column()


class PageView(Base):
    __tablename__ = "page_views"
    id: Mapped[str] = id_column()
    path: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = created_column()


class Mail(Base):
    __tablename__ = "outbox"
    id: Mapped[str] = id_column()
    email: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    html: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="Sending")
    reason: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = created_column()
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


def handovers(db: Session, business: Business, other: Business | None = None) -> int:
    query = select(func.count(Deal.id)).where(
        Deal.status == "completed",
        or_(Deal.seller_id == business.id, Deal.buyer_id == business.id),
    )
    if other is not None:
        query = query.where(or_(Deal.seller_id == other.id, Deal.buyer_id == other.id))
    return db.scalar(query) or 0
