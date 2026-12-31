import hashlib
import math
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import DUBLIN
from app.db import as_dict
from app.models import OPEN_DEAL, Business, Deal, DealEvent, Listing, Want, apart_km, origin_of

KEYS = ("listed", "matched", "agreed", "approved", "done")
RULE_OWNER = {"floor": "seller", "max_price": "buyer", "budget": "buyer"}
MOVES = {"offer": "Offer", "counter": "Counter", "accept": "Accept", "walk_away": "Walk away"}


def origin_words(listing: Listing, own: bool) -> str:
    kind, name = origin_of(listing).values()
    if kind == "bin":
        return f"from {name or 'a bin'}"
    if kind == "assistant":
        named = name and name != "Assistant"
        return f"by {name if named else 'an assistant'} over MCP"
    whose = "your" if own else "a" if kind == "photo" else "the"
    if kind == "words":
        return "from your words" if own else "from words"
    if kind == "photo":
        return f"from {whose} photo"
    if kind == "till":
        return f"from {whose} till"
    return "by hand"


PASS_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def pass_number(code: str, key: str) -> str:
    # See also: https://docs.python.org/3/library/hashlib.html#hashlib.sha256
    digest = hashlib.sha256(key.encode()).digest()
    tail = "".join(PASS_LETTERS[byte % len(PASS_LETTERS)] for byte in digest[:4])
    return f"GL-{code}-{tail}"


# See also: https://docs.python.org/3/library/string.html#format-specification-mini-language
def money(cents: int) -> str:
    return f"€{cents / 100:,.2f}".removesuffix(".00")


def each(cents: int, quantity: int) -> str:
    if cents == 0:
        return "Free"
    if quantity > 1:
        return f"{money(cents // quantity)} each"
    return money(cents)


# Source: https://docs.python.org/3/library/datetime.html#strftime-and-strptime-format-codes
def moment(at: datetime) -> str:
    local = at.astimezone(DUBLIN)
    return f"{local:%A} at {local:%H:%M}"


def lowered(text: str) -> str:
    return text[:1].lower() + text[1:] if text[1:2].islower() else text


ONE = {"litres": "litre", "boxes": "box", "bags": "bag", "trays": "tray", "crates": "crate"}


def measured(quantity: int, listing: Listing) -> str:
    title = lowered(listing.title)
    unit = ONE.get(listing.unit, listing.unit) if quantity == 1 else listing.unit
    if listing.unit == "pieces":
        plural = title.endswith("s") and not title.endswith("ss")
        whole = plural and quantity == 1 and listing.quantity == 1
        return title if whole else f"{quantity} {title}"
    if listing.unit in ("kg", "litres"):
        return f"{quantity} {unit} {title}"
    return f"{quantity} {unit} of {title}"


def counted(quantity: int, listing: Listing) -> str:
    if listing.unit == "lot":
        return lowered(listing.title)
    return measured(quantity, listing)


def side_of(deal: Deal, business: Business) -> str:
    return "seller" if business.id == deal.seller_id else "buyer"


def events_of(db: Session, deal: Deal) -> list[DealEvent]:
    query = select(DealEvent).where(DealEvent.deal_id == deal.id).order_by(DealEvent.at)
    return list(db.scalars(query))


def owner_name(deal: Deal, side: str) -> str:
    return deal.seller.name if side == "seller" else deal.buyer.name


def blocked_text(event: DealEvent, deal: Deal, viewer: Business) -> str:
    owner = RULE_OWNER.get((event.data or {}).get("rule", ""))
    if owner is None or owner == side_of(deal, viewer):
        return event.text
    return f"Blocked by the rules of {owner_name(deal, owner)}."


def event_out(event: DealEvent, deal: Deal, viewer: Business) -> dict:
    out = as_dict(event)
    if event.kind == "blocked":
        out["text"] = blocked_text(event, deal, viewer)
    return out


def events_for(db: Session, deal: Deal, viewer: Business) -> list[dict]:
    return [event_out(event, deal, viewer) for event in events_of(db, deal)]


def who(deal: Deal, side: str, viewer: Business) -> str:
    if side == side_of(deal, viewer):
        return "Your agent"
    return f"Agent for {owner_name(deal, side)}"


def offers(deal: Deal, viewer: Business, events: list[DealEvent]) -> dict:
    moves = []
    for event in events:
        data = event.data or {}
        if event.kind == "blocked" and "move" in data:
            move, side = data["move"], data.get("side", "")
            result = blocked_text(event, deal, viewer)
            if result == event.text:
                result = event.text.split(". Talks stopped")[0].removesuffix(".")
            result = result.removesuffix(".")
        elif event.actor in ("buyer_agent", "seller_agent") and "action" in data:
            move, side = data, event.actor.removesuffix("_agent")
            result = "Agreed" if data["action"] == "accept" else ""
        else:
            continue
        amount = (
            "" if move["action"] == "walk_away" else each(move["price_cents"], move["quantity"])
        )
        moves.append(
            {
                "who": who(deal, side, viewer),
                "action": MOVES[move["action"]],
                "amount": amount,
                "result": result,
            }
        )
    blocked = sum(1 for event in events if event.kind == "blocked")
    return {"count": len(moves), "blocked": blocked, "moves": moves}


def first_at(events: list[DealEvent], kind: str) -> datetime | None:
    return next((event.at for event in events if event.kind == kind), None)


def asking(listing: Listing) -> str:
    if listing.price_cents == 0:
        return "Free"
    if listing.unit == "lot" or listing.quantity == 1:
        return money(listing.price_cents)
    return f"{money(listing.price_cents)} each"


def described(listing: Listing) -> str:
    parts = [listing.description.strip().rstrip("."), listing.condition.lower(), asking(listing)]
    return ", ".join(part for part in parts if part)


def listed_step(deal: Deal, viewer: Business, origin: str) -> dict:
    listing = deal.listing
    what = counted(listing.quantity, listing)
    if side_of(deal, viewer) == "seller":
        text, by = f"{origin[0].upper()}{origin[1:]}, {what}", "you"
    else:
        price = asking(listing)
        at_price = "free" if price == "Free" else f"at {price.removesuffix(' each')}"
        text, by = f"{deal.seller.name}, {what} {at_price}", deal.seller.name
    return {
        "at": listing.published_at or listing.created_at,
        "text": text,
        "detail": [f"Listed by {by} {origin}", described(listing)],
    }


def asked_for(want: Want) -> str:
    text = lowered(want.text)
    return f"{want.quantity} {text}" if want.quantity else text


def matched_step(db: Session, deal: Deal, viewer: Business, events: list[DealEvent]) -> dict:
    want = db.get(Want, deal.want_id) if deal.want_id else None
    at = first_at(events, "matched") or deal.created_at
    km = apart_km(deal.seller, deal.buyer)
    if side_of(deal, viewer) == "buyer":
        if want is None:
            return {"at": at, "text": "You reserved it", "detail": [f"{km} km away"]}
        limit = f"up to {money(want.max_price_cents)} each" if want.max_price_cents else "free only"
        reach = f"within {viewer.rules.max_distance_km} km"
        return {
            "at": at,
            "text": f"Your request, {limit}",
            "detail": [f"You asked for {asked_for(want)}", f"{limit.capitalize()}, {reach}"],
        }
    buyer = deal.buyer.name
    if want is None:
        return {"at": at, "text": f"{buyer} reserved it", "detail": [f"{km} km away"]}
    return {
        "at": at,
        "text": f"{buyer} asked for {lowered(want.text)}",
        "detail": [f"{buyer} asked for {asked_for(want)}", f"{km} km away"],
    }


def agreed_step(deal: Deal, events: list[DealEvent], moves: list[dict]) -> dict:
    at = first_at(events, "accepted")
    if at is None and (deal.mode == "manual" or deal.status in (*OPEN_DEAL, "completed")):
        at = deal.created_at
    lines = [
        f"{m['who']}: {m['action']} {m['amount']}".strip()
        + (f", {m['result']}" if m["result"] else "")
        for m in moves
    ]
    text = each(deal.price_cents, deal.quantity) if at else "No deal"
    return {"at": at, "text": text, "detail": lines}


def approved_step(deal: Deal, viewer: Business) -> dict:
    seller_side = side_of(deal, viewer) == "seller"
    mine = deal.seller_approved_at if seller_side else deal.buyer_approved_at
    theirs = deal.buyer_approved_at if seller_side else deal.seller_approved_at
    other = deal.buyer if seller_side else deal.seller
    if mine and theirs:
        held = deal.status in ("paid", "completed") and deal.price_cents > 0
        return {
            "at": max(mine, theirs),
            "text": f"{money(deal.price_cents)} held" if held else "Both owners",
            "detail": [],
        }
    if theirs:
        text = f"{other.name} approved"
    elif mine:
        text = f"Waiting for {other.name}"
    else:
        text = ""
    return {"at": None, "text": text, "detail": []}


def done_step(deal: Deal) -> dict:
    if deal.status == "completed":
        return {"at": deal.completed_at, "text": "Handed over", "detail": []}
    text = moment(deal.pickup_at) if deal.pickup_at else ""
    return {"at": None, "text": text, "detail": []}


def steps(db: Session, deal: Deal, viewer: Business, needs_you: bool, origin: str) -> dict:
    events = events_of(db, deal)
    found = offers(deal, viewer, events)
    done = {
        "listed": True,
        "matched": True,
        "agreed": deal.status in (*OPEN_DEAL, "completed") or first_at(events, "accepted"),
        "approved": bool(deal.seller_approved_at and deal.buyer_approved_at),
        "done": deal.status == "completed",
    }
    parts = {
        "listed": listed_step(deal, viewer, origin),
        "matched": matched_step(db, deal, viewer, events),
        "agreed": agreed_step(deal, events, found["moves"]),
        "approved": approved_step(deal, viewer),
        "done": done_step(deal),
    }
    is_open = deal.status in OPEN_DEAL
    out, current = [], None
    for key in KEYS:
        state = "done" if done[key] else "waiting"
        if state == "waiting" and current is not None and not is_open:
            parts[key]["text"] = ""
        if state == "waiting" and current is None:
            current = key
            if is_open:
                state = "current"
            elif deal.status in ("cancelled", "expired"):
                parts[key]["text"] = deal.status.capitalize()
        part = parts[key]
        at = part["at"].isoformat() if part["at"] and state == "done" else None
        out.append(
            {
                "key": key,
                "state": state,
                "at": at,
                "text": part["text"],
                "detail": part["detail"],
                "needs_you": key == "approved" and needs_you,
            }
        )
    return {"steps": out, "offers": found}


def own_numbers(db: Session, deal: Deal, viewer: Business) -> dict:
    if side_of(deal, viewer) == "buyer":
        want = db.get(Want, deal.want_id) if deal.want_id else None
        return {"limit_cents": want.max_price_cents if want else None}
    percent = viewer.rules.floor_percent
    # See also: https://docs.python.org/3/library/math.html#math.ceil
    return {"floor_cents": math.ceil(deal.listing.price_cents * percent / 100)}


def check(name: str, rule: str, value: str, passed: bool = True) -> dict:
    return {"name": name, "rule": rule, "value": value, "passed": passed}


def checks(db: Session, deal: Deal, viewer: Business) -> list[dict]:
    rules, km = viewer.rules, apart_km(deal.seller, deal.buyer)
    found = []
    if side_of(deal, viewer) == "buyer":
        want = db.get(Want, deal.want_id) if deal.want_id else None
        price_each = deal.price_cents // max(deal.quantity, 1)
        if want is not None:
            found.append(
                check(
                    "Your limit",
                    f"Up to {money(want.max_price_cents)} each",
                    money(price_each),
                    price_each <= want.max_price_cents,
                )
            )
        if deal.price_cents:
            budget = rules.monthly_budget_cents
            found.append(
                check(
                    "Your budget",
                    f"{money(budget)} a month",
                    money(deal.price_cents),
                    deal.price_cents <= budget,
                )
            )
        other = deal.seller.name
    else:
        lowest = deal.listing.price_cents * deal.quantity * rules.floor_percent / 100
        found.append(
            check(
                "Your lowest price",
                f"{rules.floor_percent}% of the listed price",
                each(deal.price_cents, deal.quantity),
                deal.price_cents >= lowest,
            )
        )
        other = deal.buyer.name
    found.append(
        check(
            "Your distance",
            f"Up to {rules.max_distance_km} km",
            f"{km} km",
            km <= rules.max_distance_km,
        )
    )
    found.append(check(f"Rules of {other}", "", "Passed"))
    return found
