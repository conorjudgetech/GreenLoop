from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai
from app.auth import current_business
from app.db import as_dict, get_or_404, get_session, require
from app.models import (
    Business,
    Category,
    Listing,
    Want,
    apart_km,
)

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


def find_matches(session: Session, listing: Listing, limit: int = 3) -> list[Match]:
    seller = listing.seller
    query = select(Want).where(Want.business_id != seller.id, Want.category == listing.category)
    distances = {}
    nearby = []
    for want in session.scalars(query):
        distances[want.id] = apart_km(seller, want.business)
        if distances[want.id] <= seller.rules.max_distance_km:
            nearby.append(want)
    text = f"{listing.title}. {listing.description}"
    by_id = {want.id: want for want in nearby}
    matches = [
        Match(by_id[fit.want_id], fit.score, fit.reason, distances[fit.want_id])
        for fit in ai.match(text, [(want.id, want.text) for want in nearby])
    ]
    charities_first = listing.category == "food_beverage" and seller.rules.charities_first_for_food
    matches.sort(
        key=lambda m: (charities_first and m.business.kind != "charity", -m.score, m.distance_km)
    )
    best, seen = [], set()
    for match in matches:
        if match.business.id not in seen:
            seen.add(match.business.id)
            best.append(match)
    return best[:limit]


class NewWant(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    category: Category
    max_price_cents: int = Field(0, ge=0, le=10_000_000)


@router.get("/wants")
def list_wants(
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    query = select(Want).where(Want.business_id == business.id)
    return [as_dict(want) for want in session.scalars(query.order_by(Want.created_at.desc()))]


@router.post("/wants", status_code=201)
def add_want(
    body: NewWant,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    want = Want(business_id=business.id, **body.model_dump())
    session.add(want)
    session.commit()
    return as_dict(want)


@router.delete("/wants/{want_id}", status_code=204)
def delete_want(
    want_id: str,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    want = get_or_404(session, Want, want_id, "That want")
    require(want.business_id == business.id, 403, "not_yours", "That want is not yours.")
    session.delete(want)
    session.commit()
    return Response(status_code=204)
