import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Response
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.routing import get_route_path

from app import auth, home
from app.ai import euro, when
from app.auth import current_business, digest
from app.config import settings
from app.db import ApiError, SessionLocal, get_db, require
from app.deals import amount, for_price, next_step
from app.listings import publish_draft
from app.models import OPEN_DEAL, Business, Connection, Deal, Listing
from app.say import read_words
from app.wants import NewWant, save_want

router = APIRouter()
PROVIDER = "assistant"
MAX_WORDS = 2000


def assistant_connection(db: Session, business: Business) -> Connection | None:
    query = select(Connection).where(
        Connection.business_id == business.id, Connection.provider == PROVIDER
    )
    return db.scalar(query)


@router.post("/connections/assistant", status_code=201)
def make_link(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    key = secrets.token_urlsafe(32)
    connection = assistant_connection(db, business) or Connection(
        business_id=business.id, provider=PROVIDER
    )
    connection.access_token, connection.status = digest(key), "connected"
    db.add(connection)
    db.commit()
    return {"url": f"{settings.public_url}/api/mcp/{key}"}


@router.delete("/connections/assistant", status_code=204)
def turn_off(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    connection = assistant_connection(db, business)
    if connection:
        db.delete(connection)
        db.commit()
    return Response(status_code=204)


def business_for(key: str) -> str | None:
    hashed = digest(key)
    with SessionLocal() as db:
        query = select(Connection).join(Business, Business.id == Connection.business_id).where(
            Connection.provider == PROVIDER, Business.deleted_at.is_(None)
        )
        for connection in db.scalars(query):
            if auth.same_key(hashed, connection.access_token):
                return connection.business_id
    return None


def deal_terms(deal: Deal, business: Business) -> str:
    seller = deal.seller_id == business.id
    other = deal.buyer if seller else deal.seller
    what = f"{amount(deal.quantity, deal.listing)} {'to' if seller else 'from'} {other.name}"
    return f"{what} {for_price(deal.price_cents)}"


def deal_line(deal: Deal, business: Business) -> str:
    seller = deal.seller_id == business.id
    other = deal.buyer if seller else deal.seller
    if deal.status not in OPEN_DEAL:
        return f"Offered to {other.name}. No deal this time." if seller else (
            f"Asked {other.name}. No deal this time.")
    step = next_step(deal, business)
    line = f"Agreed: {deal_terms(deal, business)}."
    if step == "approve":
        line += " Approval waits in GreenLoop under Needs you."
    elif step == "pay":
        line += " Payment waits in GreenLoop under Needs you."
    return line


def asking(listing: Listing) -> str:
    if listing.price_cents and listing.quantity > 1 and listing.unit != "lot":
        return f"for {euro(listing.price_cents)} each"
    return for_price(listing.price_cents)


def listed(db: Session, listing: Listing, business: Business) -> list[str]:
    lines = [f"Listed: {amount(listing.quantity, listing)} {asking(listing)}."]
    deals = db.scalars(select(Deal).where(Deal.listing_id == listing.id).order_by(Deal.created_at))
    lines += [deal_line(deal, business) for deal in deals] or ["No match yet."]
    return lines


def asked(want: NewWant, deal: Deal | None, business: Business) -> list[str]:
    what = f"{want.text} ({want.quantity})" if want.quantity else want.text
    if want.max_price_cents:
        lines = [f"Asked for: {what}, up to {euro(want.max_price_cents)} each."]
    else:
        lines = [f"Asked for: {what}.",
                 "No limit was given, so only free offers can be agreed until one is set."]
    lines.append(deal_line(deal, business) if deal else "No match yet.")
    return lines


def client_name(ctx: Context) -> str:
    params = ctx.session.client_params
    if params is None or params.client_info is None:
        return ""
    info = params.client_info
    return (info.title or info.name or "").strip()[:120]


def tell(db: Session, business: Business, words: str, name: str = "") -> str:
    text = words.strip()
    require(3 <= len(text) <= MAX_WORDS, 422, "bad_words",
            "Say it in a few words, up to 2,000 characters.")
    wanted, drafts = read_words(db, business, text, PROVIDER, name)
    if wanted:
        body = NewWant(**wanted.model_dump())
        _, deal = save_want(db, business, body)
        return "\n".join(asked(body, deal, business))
    lines = []
    for draft in drafts:
        listing, _ = publish_draft(db, draft.id, business)
        lines += listed(db, listing, business)
    return "\n".join(lines)


def collection_line(stop: dict, collecting: bool) -> str:
    moment = when(datetime.fromisoformat(stop["pickup_at"]))
    if collecting:
        return f"Collect {stop['title']} from {stop['name']}, {moment}."
    return f"Hand over {stop['title']} to {stop['name']}, {moment}."


def step_line(steps: list[dict]) -> str:
    shown = [step for step in steps if step["state"] != "waiting"]
    parts = []
    for step in shown:
        text = "needs you" if step["needs_you"] else step["text"] or step["state"]
        parts.append(f"{step['key'].capitalize()}: {text}.")
    return " ".join(parts)


def summary(db: Session, business: Business) -> str:
    data = home.today(business, db)
    needs = [db.get(Deal, card["id"]) for card in data["needs_you"]]
    steps = {"approve": "Approve", "pay": "Pay"}
    lines = ["Needs you:"] if needs else ["Nothing needs you."]
    for deal, card in zip(needs, data["needs_you"], strict=True):
        lines.append(f"{steps[next_step(deal, business)]}: {deal_terms(deal, business)}.")
        lines.append(step_line(card["steps"]))
    stops = [collection_line(stop, True) for day in data["collections"] for stop in day["collect"]]
    stops += [collection_line(stop, False) for day in data["collections"]
              for stop in day["hand_over"]]
    lines += ["Booked for collection:", *stops] if stops else ["Nothing booked for collection."]
    return "\n".join(lines)


server = MCPServer("GreenLoop", log_level="WARNING")


def run(ctx: Context, step) -> str:
    business_id = ctx.request_context.request.state.business_id
    with SessionLocal() as db:
        business = db.get(Business, business_id)
        try:
            return step(db, business)
        except ApiError as exc:
            raise ToolError(exc.message) from exc


# See also: https://modelcontextprotocol.io/specification/2025-06-18/server/tools
@server.tool(
    title="Tell GreenLoop",
    description=(
        "Tell GreenLoop in plain words what the business has to pass on or what it needs. "
        "GreenLoop lists it or asks for it and matches it with other businesses."
    ),
    annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False),
    structured_output=False,
)
def tell_greenloop(words: str, ctx: Context) -> str:
    name = client_name(ctx)
    return run(ctx, lambda db, business: tell(db, business, words, name))


# See also: https://modelcontextprotocol.io/specification/2025-06-18/server/tools
@server.tool(
    title="Today",
    description=(
        "What needs the owner in GreenLoop and what is booked for collection. "
        "Approvals stay in the GreenLoop app."
    ),
    annotations=ToolAnnotations(read_only_hint=True),
    structured_output=False,
)
def today(ctx: Context) -> str:
    return run(ctx, summary)


def transport_security() -> TransportSecuritySettings:
    url = urlsplit(settings.public_url)
    return TransportSecuritySettings(
        allowed_hosts=[url.netloc, f"{url.hostname}:*"],
        allowed_origins=[settings.public_url],
    )


class Endpoint:
    def __init__(self) -> None:
        self.http_app = None

    @asynccontextmanager
    async def lifespan(self, _app):
        self.http_app = server.streamable_http_app(
            streamable_http_path="/", json_response=True, stateless_http=True,
            transport_security=transport_security(),
        )
        async with server.session_manager.run():
            yield

    async def __call__(self, scope, receive, send) -> None:
        key = get_route_path(scope).strip("/")
        found = None
        if scope["type"] == "http" and key and "/" not in key:
            found = await run_in_threadpool(business_for, key)
        if found is None:
            await Response(status_code=404)(scope, receive, send)
            return
        inner = dict(scope, path="/", raw_path=b"/", root_path="", state={"business_id": found})
        await self.http_app(inner, receive, send)


endpoint = Endpoint()


class HideKeys(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) > 2 and str(args[2]).startswith("/api/mcp/"):
            record.args = (*args[:2], "/api/mcp/hidden", *args[3:])
        return True


logging.getLogger("uvicorn.access").addFilter(HideKeys())
