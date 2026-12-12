import math
import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import JSON, ForeignKey, String, Text, false, func, or_, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from app.db import UTCDateTime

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
Area = Literal[*AREAS]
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
Category = Literal[*CATEGORIES]
OPEN_DEAL = ("agreed", "approved", "paid")


# Source: https://en.wikipedia.org/wiki/Haversine_formula
def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)), 1)


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    area: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    rules: Mapped["Rules"] = relationship(lazy="joined")


class Rules(Base):
    __tablename__ = "rules"

    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    agent_on: Mapped[bool] = mapped_column(default=False, server_default=false())
    floor_percent: Mapped[int] = mapped_column(default=90, server_default="90")
    monthly_budget_cents: Mapped[int] = mapped_column(default=0, server_default="0")
    max_distance_km: Mapped[int] = mapped_column(default=5)
    charities_first_for_food: Mapped[bool] = mapped_column(default=True)


def apart_km(a: Business, b: Business) -> float:
    return km_between(AREAS[a.area], AREAS[b.area])


class Listing(Base):
    __tablename__ = "listings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    seller_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[int]
    unit: Mapped[str] = mapped_column(String(20), default="pieces")
    weight_kg: Mapped[float] = mapped_column(default=0)
    price_cents: Mapped[int] = mapped_column(default=0, server_default="0")
    suggested_low_cents: Mapped[int] = mapped_column(default=0, server_default="0")
    suggested_high_cents: Mapped[int] = mapped_column(default=0, server_default="0")
    photo_url: Mapped[str | None] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(20), default="text")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    ai_model: Mapped[str] = mapped_column(String(60), default="")
    prompt_version: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    seller: Mapped[Business] = relationship(lazy="joined")


class Want(Base):
    __tablename__ = "wants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id"), index=True)
    text: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(40))
    max_price_cents: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    business: Mapped[Business] = relationship(lazy="joined")


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    listing_id: Mapped[str] = mapped_column(String(36), ForeignKey("listings.id"), index=True)
    seller_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id"), index=True)
    buyer_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id"), index=True)
    quantity: Mapped[int]
    price_cents: Mapped[int]
    weight_kg: Mapped[float] = mapped_column(default=0)
    pickup_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    mode: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="agreed", index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    seller_approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    buyer_approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    payment_ref: Mapped[str | None] = mapped_column(String(100))
    pass_code: Mapped[str | None] = mapped_column(String(4))
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    listing: Mapped[Listing] = relationship(lazy="joined")
    seller: Mapped[Business] = relationship(foreign_keys=[seller_id], lazy="joined")
    buyer: Mapped[Business] = relationship(foreign_keys=[buyer_id], lazy="joined")


def handovers(session: Session, business: Business, other: Business | None = None) -> int:
    query = select(func.count(Deal.id)).where(
        Deal.status == "completed",
        or_(Deal.seller_id == business.id, Deal.buyer_id == business.id),
    )
    if other is not None:
        query = query.where(or_(Deal.seller_id == other.id, Deal.buyer_id == other.id))
    return session.scalar(query) or 0


class DealEvent(Base):
    __tablename__ = "deal_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    deal_id: Mapped[str] = mapped_column(String(36), ForeignKey("deals.id"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    actor: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
