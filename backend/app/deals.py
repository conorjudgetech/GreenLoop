import hmac
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session, object_session

from app import bags, passkeys, payments, push, steps
from app.ai import euro, next_pickup
from app.auth import current_business
from app.db import ApiError, as_dict, get_db, get_or_404, require, utcnow
from app.models import (
    OPEN_DEAL,
    Business,
    CourierBooking,
    Deal,
    DealEvent,
    Listing,
    Want,
    apart_km,
    handovers,
    origin_of,
)

router = APIRouter()
APPROVAL_WINDOW = timedelta(hours=48)
COLLECTION_WINDOW = timedelta(hours=48)
# Source: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#login-throttling
MAX_WRONG_SCANS = 5
wrong_scans: dict[str, int] = {}


def amount(quantity: int, listing: Listing) -> str:
    if listing.unit == "lot":
        title = steps.lowered(listing.title)
        return f"{title} (one lot)" if quantity == 1 else f"{quantity} lots of {title}"
    return steps.measured(quantity, listing)


def for_price(cents: int) -> str:
    return "for free" if cents == 0 else f"for {euro(cents)}"


def available(db: Session, listing: Listing) -> int:
    taken = select(func.coalesce(func.sum(Deal.quantity), 0)).where(
        Deal.listing_id == listing.id, Deal.status.in_(OPEN_DEAL)
    )
    return listing.quantity - db.scalar(taken)


def spent_this_month(db: Session, buyer_id: str) -> int:
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = select(func.coalesce(func.sum(Deal.price_cents), 0)).where(
        Deal.buyer_id == buyer_id,
        Deal.created_at >= month_start,
        Deal.status.in_((*OPEN_DEAL, "completed")),
    )
    return db.scalar(spent)


def next_step(deal: Deal, business: Business) -> str:
    is_seller = business.id == deal.seller_id
    if deal.status == "agreed":
        mine = deal.seller_approved_at if is_seller else deal.buyer_approved_at
        return "wait" if mine else "approve"
    if deal.status == "approved" and deal.price_cents > 0:
        return "wait" if is_seller else "pay"
    if deal.status in ("approved", "paid"):
        return "scan" if is_seller else "show_pass"
    return "none"


LISTING_KEYS = (
    "id",
    "title",
    "unit",
    "photo_url",
    "description",
    "condition",
    "category",
    "quantity",
    "price_cents",
)


def deal_out(deal: Deal, business: Business) -> dict:
    is_seller = business.id == deal.seller_id
    other = deal.buyer if is_seller else deal.seller
    step = next_step(deal, business)
    listing = deal.listing
    db = object_session(deal)
    needs_you = step in ("approve", "pay")
    origin = steps.origin_words(listing, is_seller)
    return {
        **as_dict(deal, exclude=("pass_code",)),
        **steps.steps(db, deal, business, needs_you, origin),
        "checks": steps.checks(db, deal, business),
        **steps.own_numbers(db, deal, business),
        "role": "seller" if is_seller else "buyer",
        "listing": {
            **{key: getattr(listing, key) for key in LISTING_KEYS},
            "origin": origin_of(listing),
        },
        "other": {
            "id": other.id,
            "name": other.name,
            "area": other.area,
            "address": other.address,
            "face_url": other.face_url,
            "distance_km": apart_km(business, other),
            "handovers": handovers(db, other),
            "partner": handovers(db, other, business) > 0,
        },
        "needs_you": needs_you,
        "next": step,
    }


last_event_at = utcnow()


def add_event(db: Session, deal: Deal, actor: str, kind: str, text: str, **data) -> DealEvent:
    global last_event_at
    last_event_at = max(utcnow(), last_event_at + timedelta(microseconds=1))
    event = DealEvent(
        deal_id=deal.id, actor=actor, kind=kind, text=text, data=data, at=last_event_at
    )
    db.add(event)
    return event


def reopen(listing: Listing) -> None:
    if listing.status == "agreed":
        listing.status = "live"


def reopen_want(db: Session, deal: Deal) -> None:
    want = db.get(Want, deal.want_id) if deal.want_id else None
    if want:
        want.met_at = None


# See also: https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS
def lock_listing(db: Session, listing_id: str) -> None:
    db.execute(update(Listing).where(Listing.id == listing_id).values(status=Listing.status))


# See also: https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS
def lock_deal(db: Session, deal: Deal) -> None:
    db.execute(update(Deal).where(Deal.id == deal.id).values(status=Deal.status))
    db.refresh(deal)


def cancel_deal(db: Session, deal: Deal, by: Business, reason: str) -> None:
    payments.release(deal.payment_ref)
    deal.status = "cancelled"
    actor = "seller" if by.id == deal.seller_id else "buyer"
    add_event(db, deal, actor, "cancelled", f"Cancelled by {by.name}. {reason}".strip())
    reopen(deal.listing)
    reopen_want(db, deal)


# See also: https://docs.stripe.com/payments/place-a-hold-on-a-payment-method
def release_uncollected(db: Session, deal: Deal) -> None:
    if not payments.released(deal.payment_ref):
        return
    deal.status = "cancelled"
    add_event(db, deal, "system", "cancelled", "Cancelled: not collected within 48 hours.")
    reopen(deal.listing)
    reopen_want(db, deal)


def expire_old(db: Session) -> None:
    now = utcnow()
    waiting = Deal.created_at < now - APPROVAL_WINDOW
    unapproved = and_(Deal.status == "agreed", waiting)
    unpaid = and_(Deal.status == "approved", Deal.price_cents > 0, waiting)
    collect_by = func.coalesce(Deal.pickup_at, Deal.created_at)
    ready = or_(Deal.status == "paid", and_(Deal.status == "approved", Deal.price_cents == 0))
    uncollected = and_(ready, collect_by < now - COLLECTION_WINDOW)
    overdue = select(Deal).where(or_(unapproved, unpaid, uncollected)).order_by(Deal.id)
    late = [(deal, deal.status) for deal in db.scalars(overdue)]
    for deal, _ in late:
        lock_deal(db, deal)
    for deal, status in late:
        if deal.status != status:
            continue
        if status == "paid" or deal.price_cents == 0:
            release_uncollected(db, deal)
            continue
        missed = "approved" if status == "agreed" else "paid"
        deal.status = "expired"
        add_event(db, deal, "system", "expired", f"Expired: not {missed} within 48 hours.")
        reopen(deal.listing)
        reopen_want(db, deal)
    db.commit()


def party_deal(db: Session, deal_id: str, business: Business) -> Deal:
    deal = get_or_404(db, Deal, deal_id, "That deal")
    is_party = business.id in (deal.seller_id, deal.buyer_id)
    require(is_party, 403, "not_yours", "That deal is not yours.")
    return deal


def mark_ready(db: Session, deal: Deal) -> None:
    # Source: https://docs.python.org/3/library/secrets.html#secrets.randbelow
    deal.pass_code = f"{secrets.randbelow(10_000):04d}"


def mark_paid(db: Session, deal: Deal, payment_ref: str) -> None:
    deal.status, deal.payment_ref = "paid", payment_ref
    text = f"{euro(deal.price_cents)} held on the buyer's card until handover."
    add_event(db, deal, "system", "paid", text)
    mark_ready(db, deal)


class Reserve(BaseModel):
    quantity: int | None = Field(None, ge=1)
    price_cents: int | None = Field(None, ge=0)
    listed: int | None = Field(None, ge=1)


# Source: https://fastapi.tiangolo.com/tutorial/response-status-code/
@router.post("/listings/{listing_id}/reserve", status_code=201)
def reserve(
    listing_id: str,
    body: Reserve,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    lock_listing(db, listing_id)
    listing = get_or_404(db, Listing, listing_id, "That listing")
    require(listing.status == "live", 409, "not_live", "This listing is no longer available.")
    require(listing.seller_id != business.id, 409, "own_listing", "You cannot reserve your own.")
    price_same = body.price_cents is None or body.price_cents == listing.price_cents
    count_same = body.listed is None or body.listed == listing.quantity
    changed = "This listing has changed. Look again before you reserve."
    require(price_same and count_same, 409, "changed", changed)
    left = available(db, listing)
    quantity = body.quantity or left
    require(quantity <= left, 409, "not_enough", f"Only {left} left.")
    deal = Deal(
        listing_id=listing.id,
        seller_id=listing.seller_id,
        buyer_id=business.id,
        mode="manual",
        quantity=quantity,
        price_cents=listing.price_cents * quantity,
        weight_kg=round(listing.weight_kg * quantity / listing.quantity, 2),
        pickup_at=next_pickup(days=business.collect_days, at=business.collect_at),
    )
    db.add(deal)
    db.flush()
    what, price = amount(quantity, listing), for_price(deal.price_cents)
    asked = passkeys.needs_passkey(db, business, deal)
    if not asked:
        deal.buyer_approved_at = utcnow()
    kind = "reserved" if asked else "approved"
    add_event(db, deal, "buyer", kind, f"Reserved {what} {price}.")
    if quantity >= left:
        listing.status = "agreed"
    seller = listing.seller
    rule = rule_for(deal, seller)
    if rule:
        approve_as(db, deal, seller, rule)
    else:
        push.later(
            db,
            seller.id,
            "Approve a deal",
            f"{business.name} reserved {what} {price}.",
            f"/deals/{deal.id}",
        )
    db.commit()
    return deal_out(deal, business)


@router.get("/deals/{deal_id}")
def get_deal(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    expire_old(db)
    deal = party_deal(db, deal_id, business)
    return {**deal_out(deal, business), "events": steps.events_for(db, deal, business)}


def rule_for(deal: Deal, owner: Business) -> str | None:
    if owner.id == deal.seller_id and deal.listing.source == "assistant":
        return None
    if deal.price_cents:
        asked = deal.listing.price_cents * deal.quantity
        at_price = owner.id == deal.seller_id and deal.price_cents >= asked
        return "sales at the listed price" if at_price and owner.rules.auto_approve_sales else None
    if owner.rules.auto_approve_free:
        return "free items"
    donation = owner.id == deal.seller_id and deal.buyer.kind == "charity"
    return "donations" if donation and owner.rules.auto_approve_donations else None


def approve_as(db: Session, deal: Deal, business: Business, rule: str | None = None) -> None:
    is_seller = business.id == deal.seller_id
    field = "seller_approved_at" if is_seller else "buyer_approved_at"
    if not getattr(deal, field):
        setattr(deal, field, utcnow())
        if rule:
            text = f"Approved by the rule {business.name} set for {rule}."
            add_event(db, deal, "system", "approved", text)
        else:
            role = "seller" if is_seller else "buyer"
            add_event(db, deal, role, "approved", f"Approved by {business.name}.")
    if not (deal.seller_approved_at and deal.buyer_approved_at):
        return
    deal.status = "approved"
    if deal.price_cents == 0:
        mark_ready(db, deal)


class Approval(BaseModel):
    passkey: dict | None = None


@router.post("/deals/{deal_id}/approve")
def approve(
    deal_id: str,
    body: Approval | None = None,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    expire_old(db)
    deal = party_deal(db, deal_id, business)
    passkeys.check_approval(db, business, deal, body and body.passkey)
    lock_deal(db, deal)
    is_buyer = business.id == deal.buyer_id
    waiting = deal.status == "agreed" or (deal.status == "approved" and deal.price_cents > 0)
    require(waiting, 409, "not_waiting", "This deal is not waiting for approval.")
    if deal.status == "agreed":
        approve_as(db, deal, business)
    checkout_url = None
    if deal.status == "approved" and deal.price_cents > 0:
        held = payments.hold_on_card(deal)
        if held:
            mark_paid(db, deal, held)
        elif is_buyer:
            checkout_url = payments.start_hold(deal)
            if checkout_url is None:
                mark_paid(db, deal, deal.payment_ref)
    db.commit()
    out = {"deal": deal_out(deal, business)}
    if checkout_url:
        out["checkout_url"] = checkout_url
    return out


@router.post("/deals/{deal_id}/cancel")
def cancel(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    deal = party_deal(db, deal_id, business)
    lock_deal(db, deal)
    require(deal.status in OPEN_DEAL, 409, "not_open", "This deal is already closed.")
    require(not courier_booked(db, deal), 409, "courier_booked", "Cancel the courier first.")
    cancel_deal(db, deal, business, "")
    db.commit()
    return deal_out(deal, business)


# See also: https://docs.python.org/3/library/typing.html#typing.Literal
class Handover(BaseModel):
    handover: Literal["collect", "delivery"]


@router.post("/deals/{deal_id}/handover")
def choose_handover(
    deal_id: str,
    body: Handover,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    deal = party_deal(db, deal_id, business)
    require(business.id == deal.buyer_id, 403, "buyer_only", "Only the buyer chooses this.")
    require(deal.status in OPEN_DEAL, 409, "not_open", "This deal is already closed.")
    require(
        body.handover == "delivery" or not courier_booked(db, deal),
        409,
        "courier_booked",
        "A Gophr courier is booked.",
    )
    deal.handover = body.handover
    db.commit()
    return deal_out(deal, business)


def courier_booked(db: Session, deal: Deal) -> bool:
    booked = select(CourierBooking.id).where(
        CourierBooking.deal_id == deal.id, CourierBooking.status != "CANCELED"
    )
    return db.scalar(booked.limit(1)) is not None


def ready_for_handover(deal: Deal) -> bool:
    return deal.status == "paid" or (deal.status == "approved" and deal.price_cents == 0)


@router.get("/deals/{deal_id}/pass")
def get_pass(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    deal = party_deal(db, deal_id, business)
    require(business.id == deal.buyer_id, 403, "buyer_only", "Only the buyer has the pass.")
    require(ready_for_handover(deal), 409, "no_pass", "The pass is ready once the deal is.")
    return {
        "code": deal.pass_code,
        "scan_url": f"/scan/{deal.id}?code={deal.pass_code}",
        "number": steps.pass_number(deal.pass_code or "", deal.id),
        "item": steps.counted(deal.quantity, deal.listing),
        "from": deal.seller.name,
        "to": deal.buyer.name,
        "pickup_at": deal.pickup_at.isoformat() if deal.pickup_at else None,
        "price_cents": deal.price_cents,
    }


class Scan(BaseModel):
    code: str = Field(pattern=r"^\d{4}$")


# Source: https://docs.python.org/3/library/hmac.html#hmac.compare_digest
@router.post("/deals/{deal_id}/scan")
def scan(
    deal_id: str,
    body: Scan,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    deal = party_deal(db, deal_id, business)
    require(business.id == deal.seller_id, 403, "seller_only", "Only the seller scans the pass.")
    lock_deal(db, deal)
    require(ready_for_handover(deal), 409, "not_ready", "This deal is not ready for handover.")
    tries = wrong_scans.get(deal.id, 0)
    require(tries < MAX_WRONG_SCANS, 429, "too_many_attempts", "Too many wrong codes.")
    if not hmac.compare_digest(body.code, deal.pass_code or ""):
        wrong_scans[deal.id] = tries + 1
        raise ApiError(422, "wrong_code", "That code does not match the buyer's pass.")
    hand_over(db, deal, "seller", "Handed over and scanned.")
    db.commit()
    return deal_out(deal, business)


def hand_over(db: Session, deal: Deal, actor: str, how: str) -> None:
    sent_on = payments.capture(deal.payment_ref)
    deal.status, deal.completed_at = "completed", utcnow()
    listing = deal.listing
    if deal.quantity >= listing.quantity:
        listing.status = "closed"
    else:
        listing.weight_kg = round(listing.weight_kg - deal.weight_kg, 2)
        listing.quantity -= deal.quantity
    to = f" to {deal.seller.name}" if sent_on else ""
    paid = f" {euro(deal.price_cents)} paid{to}." if deal.price_cents else ""
    add_event(db, deal, actor, "handed_over", f"{how}{paid}")


@router.post("/payments/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    event = payments.read_webhook(await request.body(), request.headers.get("stripe-signature", ""))
    thing = event["data"]["object"]
    if event["type"] == "checkout.session.completed" and thing.get("mode") == "setup":
        payments.keep_card(db, thing["id"])
    elif event["type"] == "checkout.session.completed" and "bag_order_id" in (
        thing.get("metadata") or {}
    ):
        bags.fulfil(db, thing)
    elif event["type"] == "checkout.session.completed":
        deal = db.get(Deal, (thing.get("metadata") or {}).get("deal_id", ""))
        if deal is not None:
            lock_deal(db, deal)
        if deal is not None and deal.status == "approved":
            mark_paid(db, deal, thing["payment_intent"])
        elif deal is None or deal.payment_ref != thing.get("payment_intent"):
            payments.release(thing.get("payment_intent"))
    elif event["type"] == "account.updated":
        business = db.scalar(select(Business).where(Business.stripe_account_id == thing["id"]))
        if business is not None:
            ready = thing.get("charges_enabled") and thing.get("payouts_enabled")
            business.payouts_ready = bool(ready)
    db.commit()
    return {"received": True}
