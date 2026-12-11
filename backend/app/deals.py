from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import as_dict
from app.models import OPEN_DEAL, Business, Deal, DealEvent, Listing, apart_km, utcnow

LISTING_KEYS = (
    "id",
    "title",
    "unit",
    "photo_url",
    "description",
    "category",
    "quantity",
    "price_cents",
)


def amount(quantity: int, listing: Listing) -> str:
    title = listing.title[0].lower() + listing.title[1:]
    if listing.unit == "pieces":
        return f"{quantity} {title}"
    return f"{quantity} {listing.unit} {title}"


def available(session: Session, listing: Listing) -> int:
    taken = select(func.coalesce(func.sum(Deal.quantity), 0)).where(
        Deal.listing_id == listing.id, Deal.status.in_(OPEN_DEAL)
    )
    return listing.quantity - session.scalar(taken)


def spent_this_month(session: Session, buyer_id: str) -> int:
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = select(func.coalesce(func.sum(Deal.price_cents), 0)).where(
        Deal.buyer_id == buyer_id,
        Deal.created_at >= month_start,
        Deal.status.in_((*OPEN_DEAL, "completed")),
    )
    return session.scalar(spent)


def deal_out(deal: Deal, business: Business) -> dict:
    is_seller = business.id == deal.seller_id
    other = deal.buyer if is_seller else deal.seller
    return {
        **as_dict(deal),
        "role": "seller" if is_seller else "buyer",
        "listing": {key: getattr(deal.listing, key) for key in LISTING_KEYS},
        "other": {
            "id": other.id,
            "name": other.name,
            "area": other.area,
            "distance_km": apart_km(business, other),
        },
    }


last_event_at = utcnow()


def add_event(session: Session, deal: Deal, actor: str, kind: str, text: str, **data) -> None:
    global last_event_at
    last_event_at = max(utcnow(), last_event_at + timedelta(microseconds=1))
    event = DealEvent(
        deal_id=deal.id, at=last_event_at, actor=actor, kind=kind, text=text, data=data
    )
    session.add(event)
