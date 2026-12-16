from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai
from app.auth import current_business
from app.db import get_db, require
from app.listings import listing_out, make_drafts
from app.models import Business, Listing, apart_km

router = APIRouter()


class Sentence(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


def read_words(
    db: Session, business: Business, text: str, source: str, origin_name: str = "", kind: str = ""
) -> tuple[ai.Wanted | None, list[Listing]]:
    kind = kind or ai.said(text)
    if kind == "request":
        wanted, _ = ai.want_from(text)
        return wanted, []
    items, model = ai.draft(text, None)
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    return None, make_drafts(db, business, items, source, model, said=text, origin_name=origin_name)


def gave_price(text: str) -> bool:
    lowered = text.lower()
    return bool(ai.PRICE_PATTERN.search(lowered) or ai.FREE_PATTERN.search(lowered))


def suggested_limit(db: Session, business: Business, wanted: ai.Wanted) -> int:
    words = ai.stems(wanted.text)
    live = select(Listing).where(Listing.status == "live", Listing.seller_id != business.id)
    prices = sorted(
        listing.price_cents
        for listing in db.scalars(live)
        if listing.price_cents
        and ai.stems(listing.title) & words
        and apart_km(business, listing.seller) <= business.rules.max_distance_km
    )
    if prices:
        # See also: https://docs.python.org/3/library/statistics.html#statistics.median_high
        return prices[len(prices) // 2]
    entry = ai.known(wanted.text)
    return entry[5] if entry else 0


def request_draft(db: Session, business: Business, text: str, wanted: ai.Wanted) -> dict:
    limit, suggested = wanted.max_price_cents, False
    if not gave_price(text) and limit == 0:
        limit = suggested_limit(db, business, wanted)
        suggested = limit > 0
    return {
        "text": text,
        "item": wanted.text,
        "category": wanted.category,
        "quantity": wanted.quantity,
        "limit_cents": limit,
        "suggested": suggested,
    }


@router.post("/say")
def say(
    body: Sentence,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    text = body.text.strip()
    wanted, drafts = read_words(db, business, text, "text")
    if wanted:
        draft = request_draft(db, business, text, wanted)
        return {"kind": "request", "request": wanted.model_dump(), "draft": draft}
    return {"kind": "listing", "drafts": [listing_out(draft) for draft in drafts]}
