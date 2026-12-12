import hmac
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from app import payments
from app.ai import euro
from app.auth import current_business
from app.db import as_dict, get_session
from app.errors import ApiError, get_or_404, require
from app.models import (
    OPEN_DEAL,
    Business,
    Deal,
    DealEvent,
    Listing,
    apart_km,
    handovers,
    utcnow,
)

router = APIRouter()
# Source: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#login-throttling
MAX_WRONG_SCANS = 5
wrong_scans: dict[str, int] = {}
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


def next_step(deal: Deal, business: Business) -> str:
    if deal.status == "agreed":
        is_seller = business.id == deal.seller_id
        mine = deal.seller_approved_at if is_seller else deal.buyer_approved_at
        return "wait" if mine else "approve"
    if deal.status == "approved" and deal.price_cents > 0:
        return "wait" if business.id == deal.seller_id else "pay"
    if deal.status in ("approved", "paid"):
        return "scan" if business.id == deal.seller_id else "show_pass"
    return "none"


def deal_out(deal: Deal, business: Business) -> dict:
    is_seller = business.id == deal.seller_id
    other = deal.buyer if is_seller else deal.seller
    step = next_step(deal, business)
    session = object_session(deal)
    return {
        **as_dict(deal, exclude=("pass_code",)),
        "role": "seller" if is_seller else "buyer",
        "listing": {key: getattr(deal.listing, key) for key in LISTING_KEYS},
        "other": {
            "id": other.id,
            "name": other.name,
            "area": other.area,
            "distance_km": apart_km(business, other),
            "handovers": handovers(session, other),
            "partner": handovers(session, other, business) > 0,
        },
        "needs_you": step in ("approve", "pay"),
        "next": step,
    }


last_event_at = utcnow()


def add_event(session: Session, deal: Deal, actor: str, kind: str, text: str, **data) -> None:
    global last_event_at
    last_event_at = max(utcnow(), last_event_at + timedelta(microseconds=1))
    event = DealEvent(
        deal_id=deal.id, at=last_event_at, actor=actor, kind=kind, text=text, data=data
    )
    session.add(event)


def events_out(session: Session, deal: Deal) -> list[dict]:
    query = select(DealEvent).where(DealEvent.deal_id == deal.id).order_by(DealEvent.at)
    return [as_dict(event) for event in session.scalars(query)]


def party_deal(session: Session, deal_id: str, business: Business) -> Deal:
    deal = get_or_404(session, Deal, deal_id, "That deal")
    is_party = business.id in (deal.seller_id, deal.buyer_id)
    require(is_party, 403, "not_yours", "That deal is not yours.")
    return deal


@router.get("/deals/{deal_id}")
def get_deal(
    deal_id: str,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    deal = party_deal(session, deal_id, business)
    return {**deal_out(deal, business), "events": events_out(session, deal)}


def approve_as(session: Session, deal: Deal, business: Business) -> None:
    is_seller = business.id == deal.seller_id
    field = "seller_approved_at" if is_seller else "buyer_approved_at"
    if not getattr(deal, field):
        setattr(deal, field, utcnow())
        role = "seller" if is_seller else "buyer"
        add_event(session, deal, role, "approved", f"Approved by {business.name}.")
    if deal.seller_approved_at and deal.buyer_approved_at:
        deal.status = "approved"
        if deal.price_cents == 0:
            mark_ready(deal)


def mark_ready(deal: Deal) -> None:
    deal.pass_code = f"{secrets.randbelow(10_000):04d}"


def mark_paid(session: Session, deal: Deal) -> None:
    deal.status = "paid"
    text = f"{euro(deal.price_cents)} held on the buyer's card until handover."
    add_event(session, deal, "system", "paid", text)
    mark_ready(deal)


@router.post("/deals/{deal_id}/approve")
def approve(
    deal_id: str,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    deal = party_deal(session, deal_id, business)
    to_pay = deal.status == "approved" and deal.price_cents > 0
    waiting = deal.status == "agreed" or to_pay
    require(waiting, 409, "not_waiting", "This deal is not waiting for approval.")
    if deal.status == "agreed":
        approve_as(session, deal, business)
    is_buyer = business.id == deal.buyer_id
    if is_buyer and deal.status == "approved" and deal.price_cents > 0:
        payments.start_hold(deal)
        mark_paid(session, deal)
    session.commit()
    return {"deal": deal_out(deal, business)}


def ready_for_handover(deal: Deal) -> bool:
    return deal.status == "paid" or (deal.status == "approved" and deal.price_cents == 0)


@router.get("/deals/{deal_id}/pass")
def get_pass(
    deal_id: str,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    deal = party_deal(session, deal_id, business)
    require(business.id == deal.buyer_id, 403, "buyer_only", "Only the buyer has the pass.")
    require(ready_for_handover(deal), 409, "no_pass", "The pass is ready once the deal is.")
    return {"code": deal.pass_code, "scan_url": f"/scan/{deal.id}?code={deal.pass_code}"}


class Scan(BaseModel):
    code: str = Field(pattern=r"^\d{4}$")


@router.post("/deals/{deal_id}/scan")
def scan(
    deal_id: str,
    body: Scan,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    deal = party_deal(session, deal_id, business)
    require(business.id == deal.seller_id, 403, "seller_only", "Only the seller scans the pass.")
    require(ready_for_handover(deal), 409, "not_ready", "This deal is not ready for handover.")
    tries = wrong_scans.get(deal.id, 0)
    require(tries < MAX_WRONG_SCANS, 429, "too_many_attempts", "Too many wrong codes.")
    # Source: https://docs.python.org/3/library/hmac.html#hmac.compare_digest
    if not hmac.compare_digest(body.code, deal.pass_code or ""):
        wrong_scans[deal.id] = tries + 1
        raise ApiError(422, "wrong_code", "That code does not match the buyer's pass.")
    deal.status, deal.completed_at = "completed", utcnow()
    listing = deal.listing
    if deal.quantity >= listing.quantity:
        listing.status = "closed"
    else:
        listing.weight_kg = round(listing.weight_kg - deal.weight_kg, 2)
        listing.quantity -= deal.quantity
    paid = f" {euro(deal.price_cents)} paid to {deal.seller.name}." if deal.price_cents else ""
    add_event(session, deal, "seller", "handed_over", f"Handed over and scanned.{paid}")
    session.commit()
    return deal_out(deal, business)
