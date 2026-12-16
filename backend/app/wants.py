from dataclasses import dataclass

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai
from app.auth import current_business
from app.db import as_dict, get_db, get_or_404, require
from app.models import Business, Category, Deal, Listing, Want, apart_km

router = APIRouter()


@dataclass
class Match:
    want: Want
    score: float
    reason: str
    distance_km: float

    @property
    def business(self) -> Business:
        return self.want.business


def worth_asking(listing: Listing, want: Want) -> bool:
    if want.category == listing.category:
        return True
    words = ai.stems(f"{listing.title} {listing.description}")
    return ai.live() and bool(words & ai.stems(want.text))


def find_matches(db: Session, listing: Listing, limit: int = 3) -> list[Match]:
    seller = listing.seller
    query = (
        select(Want)
        .join(Want.business)
        .where(
            Want.business_id != seller.id,
            Want.met_at.is_(None),
            Business.deleted_at.is_(None),
        )
    )
    distances = {}
    nearby = []
    for want in db.scalars(query):
        if not worth_asking(listing, want):
            continue
        distances[want.id] = apart_km(seller, want.business)
        if distances[want.id] <= seller.rules.max_distance_km:
            nearby.append(want)
    text = f"{listing.title}. {listing.description}"
    by_id = {want.id: want for want in nearby}
    matches = [
        Match(by_id[fit.want_id], fit.score, fit.reason, distances[fit.want_id])
        for fit in ai.match(text, [(want.id, want.text) for want in nearby])
    ]
    matches.sort(key=lambda m: (-m.score, m.distance_km))
    best, seen = [], set()
    for match in matches:
        if match.business.id not in seen:
            seen.add(match.business.id)
            best.append(match)
    return best[:limit]


class NewWant(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    category: Category
    quantity: int | None = Field(None, ge=1, le=100_000)
    max_price_cents: int = Field(0, ge=0, le=10_000_000)


@router.get("/wants")
def list_wants(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    mine = select(Want).where(Want.business_id == business.id, Want.met_at.is_(None))
    query = mine.order_by(Want.created_at.desc())
    return [as_dict(want) for want in db.scalars(query)]


def save_want(db: Session, business: Business, body: NewWant) -> tuple[Want, Deal | None]:
    from app.agents import after_want

    want = Want(business_id=business.id, **body.model_dump())
    db.add(want)
    db.flush()
    deal = after_want(db, want)
    db.commit()
    return want, deal


@router.post("/wants", status_code=201)
def add_want(
    body: NewWant,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    want, deal = save_want(db, business, body)
    return as_dict(want) | ({"deal_id": deal.id} if deal else {})


@router.delete("/wants/{want_id}", status_code=204)
def delete_want(
    want_id: str,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    want = get_or_404(db, Want, want_id, "That want")
    require(want.business_id == business.id, 403, "not_yours", "That want is not yours.")
    db.delete(want)
    db.commit()
    return Response(status_code=204)
