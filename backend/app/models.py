import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.db import UTCDateTime

Area = Literal[
    "Stoneybatter",
    "Smithfield",
    "The Liberties",
    "Phibsborough",
    "Temple Bar",
    "Portobello",
    "Ringsend",
    "Drumcondra",
    "Rathmines",
    "Inchicore",
]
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
