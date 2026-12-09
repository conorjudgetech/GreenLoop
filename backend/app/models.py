import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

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
