from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai, home
from app.auth import current_business
from app.db import ApiError, get_db, require
from app.listings import listing_out, make_drafts
from app.models import Business, Listing, apart_km

router = APIRouter()
WHAT = 'What do you have, or what do you need? A few words is enough, like "6 café chairs".'
OUTSIDE = (
    "I can list what you have, find what you need and answer questions about your GreenLoop. "
    'Try "we have 10 kg of coffee grounds" or "find us 6 café chairs".'
)


class Sentence(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


def read_words(
    db: Session, business: Business, text: str, source: str, origin_name: str = "", kind: str = ""
) -> tuple[ai.Wanted | None, list[Listing]]:
    kind = kind or ai.said(text)
    require(kind in ("request", "listing"), 422, "not_an_item", WHAT)
    if kind == "request":
        wanted, _ = ai.want_from(text)
        require(not ai.vague(wanted.text), 422, "too_vague", WHAT)
        return wanted, []
    items, model = ai.draft(text, None)
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    return None, make_drafts(db, business, items, source, model, said=text, origin_name=origin_name)


def facts_for(db: Session, business: Business) -> dict:
    day = home.today(business=business, db=db)
    month = home.impact(period="month", business=business, db=db)
    collections = [
        f"{stop['title']} {way} {stop['name']} on {stop['pickup_at'][:16].replace('T', ' at ')}"
        for group in day["collections"]
        for way, stops in (("from", group["collect"]), ("to", group["hand_over"]))
        for stop in stops
    ]
    return {
        "business": business.name,
        "needs_you": [
            f"{c['listing']['title']} with {c['other']['name']}" for c in day["needs_you"]
        ]
        + [f"{s['item']} to list" for s in day["suggestions"]],
        "in_progress": [f"{r['title']}, {r['waiting'].lower()}" for r in day["in_progress"]],
        "collections": collections,
        "listings": [f"{r['title']} ({r['status'].lower()})" for r in day["listings"]],
        "requests": [r["text"] for r in day["requests"]],
        "this_month": {
            "handovers": month["completed"],
            "kg_kept_from_waste": month["kg_diverted"],
            "kg_co2e_avoided": month["kg_co2e_avoided"],
            "euro": month["euro_reclaimed_cents"] / 100,
        },
    }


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
    kind = ai.said(text)
    if kind == "question":
        return {"kind": "reply", "text": ai.answer(text, facts_for(db, business))}
    if kind == "other":
        return {"kind": "reply", "text": OUTSIDE}
    try:
        wanted, drafts = read_words(db, business, text, "text", kind=kind)
    except ApiError as unread:
        if unread.code in ("not_an_item", "too_vague", "nothing_spotted"):
            return {"kind": "reply", "text": WHAT}
        raise
    if wanted:
        draft = request_draft(db, business, text, wanted)
        return {"kind": "request", "request": wanted.model_dump(), "draft": draft}
    return {"kind": "listing", "drafts": [listing_out(draft) for draft in drafts]}
