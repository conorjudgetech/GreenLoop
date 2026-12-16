from datetime import timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import ai, auth
from app.auth import current_business
from app.config import settings
from app.db import ApiError, as_dict, get_db, get_or_404, require, utcnow
from app.listings import listing_out, make_drafts
from app.models import Business, Connection, Listing, Signal

router = APIRouter()
SLOW_DAYS = 30
PERISHABLE = ("bakery", "bread", "pastr", "cake", "food", "sandwich", "dairy", "fresh")

SIMULATED_SQUARE = {
    "items": [
        {"name": "Croissants", "category": "Bakery", "quantity": 8},
        {"name": "Sourdough loaves", "category": "Bakery", "quantity": 0},
        {"name": "Ceramic mugs", "category": "Retail", "quantity": 6},
        {"name": "Keep cups", "category": "Retail", "quantity": 4},
    ],
    "sold": {"Croissants": 40, "Sourdough loaves": 25, "Ceramic mugs": 2, "Keep cups": 3},
}


def square_rules(snapshot: dict, at_close: bool) -> list[tuple[str, int, str]]:
    found = []
    for item in snapshot["items"]:
        if item["quantity"] <= 0:
            continue
        if at_close and any(word in item["category"].lower() for word in PERISHABLE):
            found.append((item["name"], item["quantity"], "left_at_close"))
        if snapshot["sold"].get(item["name"], 0) <= 0:
            found.append((item["name"], item["quantity"], "not_selling"))
    return found


def square_connection(db: Session, business: Business) -> Connection | None:
    query = select(Connection).where(
        Connection.business_id == business.id, Connection.provider == "square"
    )
    return db.scalar(query)


@router.get("/connections")
def connections(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    found = db.scalars(select(Connection).where(Connection.business_id == business.id))
    return [as_dict(c, exclude=("access_token",)) for c in found]


@router.post("/connections/square/start")
# Source: https://developer.squareup.com/docs/oauth-api/overview#code-flow
def start_square(business: Business = Depends(current_business)):
    state = auth.make_token(business.id, "square", timedelta(minutes=10))
    if settings.square_mode != "live":
        return {"url": f"/api/connections/square/callback?code=simulated&state={state}"}
    query = urlencode({"client_id": settings.square_app_id, "session": "false",
                       "state": state})
    return {"url": f"{settings.square_base_url}/oauth2/authorize?{query}"}


@router.get("/connections/square/callback")
def square_callback(state: str = "", db: Session = Depends(get_db)):
    try:
        business = get_or_404(db, Business, auth.read_token(state, "square"))
        token = "simulated-square-token"
    except (ApiError, httpx.HTTPError, KeyError):
        return RedirectResponse(f"{settings.public_url}/settings?square=failed", 303)
    connection = square_connection(db, business) or Connection(
        business_id=business.id, provider="square"
    )
    connection.access_token, connection.status = token, "connected"
    db.add(connection)
    db.commit()
    return RedirectResponse(f"{settings.public_url}/settings?square=connected", 303)


def is_new(db: Session, business: Business, item: str, reason: str) -> bool:
    window = timedelta(days=SLOW_DAYS) if reason == "not_selling" else timedelta(hours=20)
    query = select(Signal.id).where(
        Signal.business_id == business.id, Signal.item == item, Signal.reason == reason,
        or_(Signal.status == "new", Signal.created_at > utcnow() - window),
    )
    return db.scalar(query) is None


@router.post("/connections/square/sync")
def sync_square(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    connection = square_connection(db, business)
    require(connection is not None, 409, "not_connected", "Connect Square first.")
    snapshot, at_close = SIMULATED_SQUARE, True
    created = []
    for item, quantity, reason in square_rules(snapshot, at_close):
        if is_new(db, business, item, reason):
            signal = Signal(business_id=business.id, source="square", item=item,
                            quantity=quantity, reason=reason)
            db.add(signal)
            created.append(signal)
    db.commit()
    return [as_dict(signal) for signal in created]


def own_signal(db: Session, signal_id: str, business: Business) -> Signal:
    signal = get_or_404(db, Signal, signal_id, "That suggestion")
    require(signal.business_id == business.id, 403, "not_yours", "That suggestion is not yours.")
    require(signal.status == "new", 409, "not_new", "That suggestion was already handled.")
    return signal


def draft_signal(db: Session, business: Business, signal: Signal) -> list[Listing]:
    unit = "" if signal.unit == "pieces" else f" {signal.unit}"
    text = f"{signal.quantity}{unit} {signal.item}"
    if signal.source == "sensor":
        items, model = ai.simulated_draft("", text), ai.SIMULATED
    else:
        items, model = ai.draft(text, None)
    items[0].title, items[0].quantity = signal.item, signal.quantity
    signal.status = "listed"
    return make_drafts(db, business, items[:1], signal.source, model)


@router.post("/signals/{signal_id}/list")
def list_signal(
    signal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    drafts = draft_signal(db, business, own_signal(db, signal_id, business))
    return {"drafts": [listing_out(draft) for draft in drafts]}
