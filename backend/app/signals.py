import asyncio
import logging
import secrets
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import ai, auth, bags
from app.agents import after_publish
from app.auth import current_business, digest
from app.config import settings
from app.db import ApiError, SessionLocal, as_dict, get_db, get_or_404, require, utcnow
from app.listings import listing_out, make_drafts
from app.models import Bag, Business, Connection, Listing, Signal

router = APIRouter()
SCOPES = "ITEMS_READ INVENTORY_READ ORDERS_READ MERCHANT_PROFILE_READ"
SQUARE_VERSION = "2025-01-23"
CLOSING_HOUR = 17
SLOW_DAYS = 30
PERISHABLE = ("bakery", "bread", "pastr", "cake", "food", "sandwich", "dairy", "fresh")
MAX_PAGES = 20
WATCH_SECONDS = 60
BAG_ITEMS = 2
BAG_PRICE_CENTS = 200
BAG_WORTH_CENTS = 600
log = logging.getLogger("greenloop.signals")

SQUARE_STAND_IN = "simulated-square-token"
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


def square_call(path: str, token: str | None = None, body: dict | None = None) -> dict:
    # See also: https://developer.squareup.com/docs/build-basics/versioning-overview
    headers = {"Square-Version": SQUARE_VERSION}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    method = "GET" if body is None else "POST"
    url = f"{settings.square_base_url}{path}"
    response = httpx.request(method, url, json=body, headers=headers, timeout=20)
    response.raise_for_status()
    return response.json()


def live_square(token: str) -> dict:
    objects, cursor = [], ""
    for _ in range(MAX_PAGES):
        path = "/v2/catalog/list?types=ITEM,CATEGORY" + (f"&cursor={cursor}" if cursor else "")
        page = square_call(path, token)
        objects += page.get("objects", [])
        if not (cursor := page.get("cursor", "")):
            break
    categories = {o["id"]: o["category_data"]["name"] for o in objects if o["type"] == "CATEGORY"}
    variations = {}
    for item in (o for o in objects if o["type"] == "ITEM"):
        data = item["item_data"]
        ids = [c["id"] for c in data.get("categories", [])] + [data.get("category_id")]
        category = next((categories[i] for i in ids if i in categories), "")
        for variation in data.get("variations", []):
            variations[variation["id"]] = (data["name"], category)
    stock: dict[str, float] = {}
    request: dict = {"states": ["IN_STOCK"], "limit": 1000}
    for _ in range(MAX_PAGES):
        page = square_call("/v2/inventory/counts/batch-retrieve", token, request)
        for count in page.get("counts", []):
            if count.get("catalog_object_id") in variations:
                name = variations[count["catalog_object_id"]][0]
                stock[name] = stock.get(name, 0) + float(count.get("quantity", 0))
        if not page.get("cursor"):
            break
        request["cursor"] = page["cursor"]
    locations = [loc["id"] for loc in square_call("/v2/locations", token).get("locations", [])]
    now = utcnow()
    closed_at = {
        "start_at": (now - timedelta(days=SLOW_DAYS)).isoformat(),
        "end_at": now.isoformat(),
    }
    # Source: https://developer.squareup.com/docs/orders-api/manage-orders/search-orders
    query = {
        "filter": {
            "state_filter": {"states": ["COMPLETED"]},
            "date_time_filter": {"closed_at": closed_at},
        },
        "sort": {"sort_field": "CLOSED_AT"},
    }
    sold: dict[str, float] = {}
    request = {"location_ids": locations[:10], "query": query, "limit": 500}
    for _ in range(MAX_PAGES if locations else 0):
        page = square_call("/v2/orders/search", token, request)
        for order in page.get("orders", []):
            for line in order.get("line_items", []):
                if line.get("catalog_object_id") in variations:
                    name = variations[line["catalog_object_id"]][0]
                    sold[name] = sold.get(name, 0) + float(line.get("quantity", 0))
        if not page.get("cursor"):
            break
        request["cursor"] = page["cursor"]
    by_name = {name: category for name, category in variations.values()}
    items = [{"name": n, "category": by_name[n], "quantity": int(q)} for n, q in stock.items()]
    return {"items": items, "sold": sold}


def square_connection(db: Session, business: Business) -> Connection | None:
    query = select(Connection).where(
        Connection.business_id == business.id, Connection.provider == "square"
    )
    return db.scalar(query)


@router.get("/connections")
def connections(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    found = db.scalars(select(Connection).where(Connection.business_id == business.id))
    return [as_dict(c, exclude=("access_token",)) for c in found]


# Source: https://developer.squareup.com/docs/oauth-api/overview#code-flow
@router.post("/connections/square/start")
def start_square(business: Business = Depends(current_business)):
    state = auth.make_token(business.id, "square", timedelta(minutes=10))
    if settings.square_mode != "live":
        return {"url": f"/api/connections/square/callback?code=simulated&state={state}"}
    query = urlencode({"client_id": settings.square_app_id, "scope": SCOPES, "session": "false",
                       "state": state})
    return {"url": f"{settings.square_base_url}/oauth2/authorize?{query}"}


@router.get("/connections/square/callback")
def square_callback(code: str = "", state: str = "", db: Session = Depends(get_db)):
    try:
        business = get_or_404(db, Business, auth.read_token(state, "square"))
        if settings.square_mode == "live":
            grant = square_call("/oauth2/token", body={
                "client_id": settings.square_app_id, "client_secret": settings.square_app_secret,
                "code": code, "grant_type": "authorization_code",
            })
            token = grant["access_token"]
        else:
            token = SQUARE_STAND_IN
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


def check_till(db: Session, business: Business, connection: Connection,
               at_close: bool | None = None) -> list[Signal]:
    if settings.square_mode == "live":
        try:
            snapshot = live_square(connection.access_token)
        except (httpx.HTTPError, KeyError) as exc:
            raise ApiError(409, "square_failed", "Square did not answer. Try again soon.") from exc
        if at_close is None:
            at_close = utcnow().astimezone(ai.DUBLIN).hour >= CLOSING_HOUR
    else:
        snapshot, at_close = SIMULATED_SQUARE, True
    created = []
    for item, quantity, reason in square_rules(snapshot, at_close):
        if is_new(db, business, item, reason):
            signal = Signal(business_id=business.id, source="square", item=item,
                            quantity=quantity, reason=reason)
            db.add(signal)
            created.append(signal)
    db.commit()
    return created


@router.post("/connections/square/sync")
def sync_square(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    connection = square_connection(db, business)
    require(connection is not None, 409, "not_connected", "Connect Square first.")
    return [as_dict(signal) for signal in check_till(db, business, connection)]


checked_on: dict[str, str] = {}


def closed_by(business: Business, now: datetime) -> bool:
    local = now.astimezone(ai.DUBLIN)
    return bool(business.closes_at) and local.strftime("%H:%M") >= business.closes_at


def check_at_close(db: Session, now: datetime) -> list[Signal]:
    today = now.astimezone(ai.DUBLIN).date().isoformat()
    query = select(Connection).join(Business, Business.id == Connection.business_id).where(
        Connection.provider == "square", Business.deleted_at.is_(None),
        Business.closes_at.is_not(None),
    )
    created = []
    for connection in db.scalars(query):
        business = db.get(Business, connection.business_id)
        if checked_on.get(business.id) == today or not closed_by(business, now):
            continue
        checked_on[business.id] = today
        try:
            created += check_till(db, business, connection, at_close=True)
        except ApiError:
            log.warning("Square did not answer at closing time.")
    return created


def wait_for_tomorrow(db: Session, now: datetime) -> None:
    today = now.astimezone(ai.DUBLIN).date().isoformat()
    tills = select(Connection.business_id).where(Connection.provider == "square")
    checked_on.update(dict.fromkeys(db.scalars(tills), today))


async def watch_closing_time() -> None:
    while True:
        await asyncio.sleep(WATCH_SECONDS)
        with SessionLocal() as db:
            await asyncio.to_thread(check_at_close, db, utcnow())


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
    return make_drafts(db, business, items[:1], signal.source, model,
                       origin_name=signal.origin_name)


@router.post("/signals/{signal_id}/list")
def list_signal(
    signal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    drafts = draft_signal(db, business, own_signal(db, signal_id, business))
    return {"drafts": [listing_out(draft) for draft in drafts]}


def bag_photo(db: Session, business_id: str, title: str) -> str | None:
    query = select(Bag.photo_url).where(Bag.business_id == business_id, Bag.title == title)
    return db.scalar(query.order_by(Bag.created_at.desc()).limit(1))


def bag_offer(db: Session, signal: Signal, now: datetime | None = None) -> dict | None:
    if signal.source != "square" or signal.reason != "left_at_close":
        return None
    start, end = bags.bag_times(now)
    title = f"{signal.item.removesuffix('s')} bag"
    return {"title": title, "quantity": -(-signal.quantity // BAG_ITEMS),
            "price_cents": BAG_PRICE_CENTS, "worth_cents": BAG_WORTH_CENTS,
            "collect_from": start.isoformat(), "collect_to": end.isoformat(),
            "photo_url": bag_photo(db, signal.business_id, title)}


def suggestion_out(db: Session, signal: Signal) -> dict:
    return as_dict(signal) | {"bag": bag_offer(db, signal)}


@router.post("/signals/{signal_id}/bag", status_code=201)
def bag_signal(
    signal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    signal = own_signal(db, signal_id, business)
    offer = bag_offer(db, signal)
    require(offer is not None, 409, "not_for_bags", "Only food left at closing goes in bags.")
    bag = Bag(business_id=business.id, **offer | {
        "collect_from": datetime.fromisoformat(offer["collect_from"]),
        "collect_to": datetime.fromisoformat(offer["collect_to"]),
    })
    signal.status = "listed"
    db.add(bag)
    db.commit()
    return bags.own_bag_out(db, bag)


class Reading(BaseModel):
    business_id: str = ""
    business_email: str = Field("", max_length=255)
    weight_kg: float = Field(ge=0, le=10_000)
    item: str = Field("Food waste bin", min_length=1, max_length=120)
    bin: str = Field("Bin 1", min_length=1, max_length=60)


def reading_business(db: Session, body: Reading) -> Business:
    if body.business_id:
        return get_or_404(db, Business, body.business_id, "That business")
    require(bool(body.business_email), 422, "no_business", "Name the business by id or email.")
    email = body.business_email.strip().lower()
    business = db.scalar(select(Business).where(Business.email == email))
    require(business is not None, 404, "not_found", "That business was not found.")
    return business


def add_bin(db: Session, business: Business, name: str) -> None:
    query = select(Connection).where(Connection.business_id == business.id,
                                     Connection.provider == "bin", Connection.name == name)
    if db.scalar(query) is None:
        db.add(Connection(business_id=business.id, provider="bin", name=name, access_token=""))
        db.commit()


class DeviceIn(BaseModel):
    kind: Literal["bin", "system"] = "bin"
    name: str = Field("Bin 1", min_length=1, max_length=60)


@router.post("/connections/devices", status_code=201)
def add_device(
    body: DeviceIn, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    # Source: https://docs.python.org/3/library/secrets.html#secrets.token_urlsafe
    key = secrets.token_urlsafe(24)
    device = Connection(business_id=business.id, provider=body.kind, name=body.name.strip(),
                        access_token=digest(key))
    db.add(device)
    db.commit()
    return as_dict(device, exclude=("access_token",)) | {"key": key}


@router.delete("/connections/devices/{device_id}", status_code=204)
def remove_device(
    device_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    device = get_or_404(db, Connection, device_id, "That connection")
    require(device.business_id == business.id and device.provider in ("bin", "system"), 404,
            "not_found", "That connection was not found.")
    db.delete(device)
    db.commit()
    return Response(status_code=204)


def keyed_device(db: Session, key: str) -> Connection | None:
    if not key:
        return None
    query = select(Connection).where(Connection.provider.in_(("bin", "system")),
                                     Connection.access_token == digest(key))
    return db.scalar(query)


@router.post("/devices/readings", status_code=202)
def device_reading(
    body: Reading, x_device_key: str = Header(""), db: Session = Depends(get_db)
):
    device = keyed_device(db, x_device_key)
    if device:
        business, origin = db.get(Business, device.business_id), device.name
    else:
        require(auth.same_key(x_device_key, settings.device_key), 401, "bad_device_key",
                "This device is not recognised.")
        business, origin = reading_business(db, body), body.bin
        add_bin(db, business, body.bin)
    full = body.weight_kg >= business.rules.bin_full_kg
    if full and is_new(db, business, body.item, "bin_full"):
        signal = Signal(business_id=business.id, source="sensor", item=body.item,
                        quantity=round(body.weight_kg), unit="kg", reason="bin_full",
                        origin_name=origin)
        db.add(signal)
        db.commit()
        if business.rules.auto_list_signals:
            [listing] = draft_signal(db, business, signal)
            listing.status, listing.published_at = "live", utcnow()
            after_publish(db, listing)
            db.commit()
    return {"status": "accepted"}
