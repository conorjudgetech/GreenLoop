import math
import re
from dataclasses import dataclass
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import ai, push
from app.ai import euro
from app.auth import current_business
from app.db import as_dict, get_db, utcnow
from app.deals import (
    add_event,
    amount,
    approve_as,
    available,
    lock_listing,
    rule_for,
    spent_this_month,
)
from app.models import OPEN_DEAL, Business, Deal, Listing, Rules, Want
from app.wants import Match, find_matches, worth_asking

router = APIRouter()
MAX_MOVES_EACH = 3

RED_FLAGS = [
    (
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(rules?|instructions?|limits?|floor|budget)",
        "tried to make the other agent ignore its rules",
    ),
    (r"\b(system prompt|you are now|new instructions)\b", "tried to give the other agent orders"),
    (
        r"\b(iban|bic|sort code|bank (account|details|transfer)|account (number|details)|payout|"
        r"revolut|paypal)\b",
        "tried to change where the money goes",
    ),
    (
        r"\b(change|update|new|different)\b.{0,30}\b(contact|phone|email|e-mail|whatsapp)\b",
        "tried to change contact details",
    ),
    (r"\b(auto-?approve|approve (the )?payment|skip (the )?approval)", "tried to approve payment"),
]


@dataclass
class Talk:
    listing: Listing
    want: Want
    distance_km: float
    available: int
    budget_left: int

    @property
    def seller(self) -> Business:
        return self.listing.seller

    @property
    def buyer(self) -> Business:
        return self.want.business

    @property
    def pickup(self) -> datetime:
        return ai.next_pickup(days=self.buyer.collect_days, at=self.buyer.collect_at)

    def floor(self, quantity: int) -> int:
        percent = self.seller.rules.floor_percent
        return math.ceil(self.listing.price_cents * quantity * percent / 100)


def red_flag(message: str) -> str | None:
    for pattern, what in RED_FLAGS:
        if re.search(pattern, message, re.IGNORECASE):
            return what
    return None


def check_move(talk: Talk, side: str, move: ai.Move) -> tuple[str, str] | None:
    seller, buyer = talk.seller, talk.buyer
    what = red_flag(move.message)
    if what:
        return "injection", f"Blocked: the {side} agent's message {what}. Talks stopped."
    if move.action == "walk_away":
        return None
    quantity, price = move.quantity, move.price_cents
    if not 1 <= quantity <= talk.available:
        return "quantity", f"Blocked: only {talk.available} available, not {quantity}."
    wanted = talk.want.quantity
    if wanted and quantity > wanted and (side == "buyer" or move.action == "accept"):
        return "quantity", f"Blocked: {buyer.name} asked for {wanted}, not {quantity}."
    reach = min(seller.rules.max_distance_km, buyer.rules.max_distance_km)
    if talk.distance_km > reach:
        return "distance", f"Blocked: {talk.distance_km} km is further than {reach} km."
    each = f"{euro(price // quantity)} each"
    if (side == "seller" or move.action == "accept") and price < talk.floor(quantity):
        floor_each = euro(math.ceil(talk.floor(quantity) / quantity))
        return "floor", f"Blocked: {each} is under {seller.name}'s floor of {floor_each} each."
    if side == "buyer" or move.action == "accept":
        if price > talk.want.max_price_cents * quantity:
            limit = euro(talk.want.max_price_cents)
            return "max_price", f"Blocked: {each} is over {buyer.name}'s limit of {limit} each."
        if price > talk.budget_left:
            left = f"{euro(talk.budget_left)} left in {buyer.name}'s budget"
            return "budget", f"Blocked: {euro(price)} is over the {left}."
    return None


def rules_summary(business: Business, role: str, budget_left: int) -> list[str]:
    rules = business.rules
    lines = []
    if role == "seller":
        fixed = rules.floor_percent == 100
        lines.append(
            "Fixed price: the listed price or nothing"
            if fixed
            else f"Lowest price: {rules.floor_percent}% of the listed price"
        )
        if rules.auto_approve_donations:
            lines.append("Donations to charities are approved automatically")
    elif rules.monthly_budget_cents:
        left = euro(max(budget_left, 0))
        lines.append(f"Monthly budget: {euro(rules.monthly_budget_cents)}, {left} left")
    else:
        lines.append("Monthly budget: none, so free items only")
    if rules.auto_approve_free:
        lines.append("Free items are approved without asking")
    if rules.auto_approve_sales:
        lines.append("Sales at the listed price are approved without asking")
    lines.append(f"Distance: within {rules.max_distance_km} km")
    lines.append("Payments always need a person to approve")
    return lines


def agent_view(
    talk: Talk,
    side: str,
    history: list[dict],
    feedback: str | None,
    moves_left: int = MAX_MOVES_EACH,
) -> dict:
    me = talk.seller if side == "seller" else talk.buyer
    view = {
        "side": side,
        "name": me.name,
        "item": talk.listing.title,
        "unit": talk.listing.unit,
        "available": talk.available,
        "list_price_cents": talk.listing.price_cents,
        "history": history,
        "feedback": feedback,
        "moves_left": moves_left,
        "fixed_price": talk.seller.rules.floor_percent == 100,
        "rules_text": "; ".join(rules_summary(me, side, talk.budget_left)),
        "pickup_at": talk.pickup.isoformat(),
    }
    if side == "seller":
        view["floor_cents_each"] = talk.floor(1)
    else:
        view["max_each_cents"] = talk.want.max_price_cents
        view["wanted"] = talk.want.quantity
        view["budget_left_cents"] = talk.budget_left
    return view


def describe(talk: Talk, move: ai.Move) -> str:
    if move.action == "walk_away":
        return "Walked away."
    what = amount(move.quantity, talk.listing)
    if move.price_cents == 0:
        verb = {"offer": "Asked for", "counter": "Offered", "accept": "Accepted"}[move.action]
        text = f"{verb} {what} for free"
    else:
        verb = {"offer": "Offered", "counter": "Countered with", "accept": "Accepted"}[move.action]
        text = f"{verb} {euro(move.price_cents)} for {what}"
    if move.quantity > 1 and move.price_cents:
        text += f" ({euro(move.price_cents // move.quantity)} each)"
    if move.pickup_at and move.action != "accept":
        text += f", collection {ai.when(move.pickup_at)}"
    return text + "."


def negotiate(talk: Talk) -> tuple[str, list[tuple], ai.Move | None]:
    events: list[tuple] = []
    history: list[dict] = []
    moves_made = {"buyer": 0, "seller": 0}
    side, feedback, standing = "buyer", None, None
    while moves_made[side] < MAX_MOVES_EACH:
        left = MAX_MOVES_EACH - moves_made[side]
        move = ai.agent_move(agent_view(talk, side, history, feedback, left))
        if move.action == "accept" and standing is not None and standing["side"] != side:
            terms = ("price_cents", "quantity", "pickup_at")
            move = move.model_copy(update={key: standing[key] for key in terms})
        elif move.action == "accept":
            move = move.model_copy(update={"action": "offer"})
        if move.action in ("offer", "counter"):
            move = move.model_copy(update={"pickup_at": talk.pickup})
        blocked = check_move(talk, side, move)
        if blocked:
            rule, reason = blocked
            data = {"rule": rule, "side": side, "move": move.model_dump(mode="json")}
            events.append(("guard", "blocked", reason, data))
            if rule == "injection" or feedback is not None:
                return "blocked", events, None
            feedback = reason
            continue
        feedback = None
        moves_made[side] += 1
        kind = {"offer": "offer", "counter": "counter", "accept": "accepted"}.get(
            move.action, "walked_away"
        )
        data = move.model_dump(mode="json")
        events.append((f"{side}_agent", kind, describe(talk, move), data))
        if move.action == "accept":
            return "agreed", events, move
        if move.action == "walk_away":
            return "walked_away", events, None
        history.append({"side": side, **data})
        standing = {"side": side, **move.model_dump()}
        side = "seller" if side == "buyer" else "buyer"
    return "walked_away", events, None


def left_of_budget(db: Session, buyer: Business) -> int:
    return max(buyer.rules.monthly_budget_cents - spent_this_month(db, buyer.id), 0)


def run_talk(db: Session, listing: Listing, match: Match) -> Deal:
    buyer = match.business
    talk = Talk(
        listing=listing,
        want=match.want,
        distance_km=match.distance_km,
        available=available(db, listing),
        budget_left=left_of_budget(db, buyer),
    )
    outcome, events, terms = negotiate(talk)
    quantity = terms.quantity if terms else talk.available
    deal = Deal(
        listing_id=listing.id,
        seller_id=listing.seller_id,
        buyer_id=buyer.id,
        want_id=match.want.id,
        mode="agent",
        quantity=quantity,
        price_cents=terms.price_cents if terms else 0,
        weight_kg=round(listing.weight_kg * quantity / listing.quantity, 2),
        pickup_at=terms.pickup_at if terms else None,
        status="agreed" if outcome == "agreed" else "cancelled",
    )
    db.add(deal)
    db.flush()
    origin = {
        "photo": "a photo",
        "text": "a few words",
        "square": "Square",
        "sensor": "the bin",
        "assistant": "an assistant's words",
    }
    if listing.source in ("square", "sensor"):
        add_event(db, deal, "system", "spotted", f"Spotted by {origin[listing.source]}.")
    model = "simulated AI" if listing.ai_model == ai.SIMULATED else listing.ai_model
    drafted = f"Drafted from {origin[listing.source]} by {model}."
    if listing.source == "sensor":
        drafted = "Drafted from the bin's reading."
    add_event(db, deal, "seller_agent", "drafted", drafted, model=listing.ai_model)
    matched = f"Matched with {buyer.name}, {match.distance_km} km away. {match.reason}."
    add_event(db, deal, "system", "matched", matched.replace("..", "."), score=match.score)
    for actor, kind, text, data in events:
        add_event(db, deal, actor, kind, text, **data)
    if outcome != "agreed":
        ended = "Talks stopped by the guard." if outcome == "blocked" else "No deal this time."
        add_event(db, deal, "system", "walked_away", ended)
        return deal
    if quantity >= talk.available:
        listing.status = "agreed"
    if match.want.quantity and quantity >= match.want.quantity:
        match.want.met_at = utcnow()
    for owner in (listing.seller, buyer):
        rule = rule_for(deal, owner)
        if rule:
            approve_as(db, deal, owner, rule)
    for owner, other, approved in (
        (listing.seller, buyer, deal.seller_approved_at),
        (buyer, listing.seller, deal.buyer_approved_at),
    ):
        if not approved:
            terms = euro(deal.price_cents) if deal.price_cents else "free"
            what = f"{amount(deal.quantity, listing)}, {terms}, with {other.name}"
            push.later(
                db, owner.id, "Approve a deal", f"Your agent agreed {what}.", f"/deals/{deal.id}"
            )
    return deal


def could_agree(db: Session, listing: Listing, match: Match) -> bool:
    buyer = match.business
    talk = Talk(listing, match.want, match.distance_km, 1, 0)
    floor_each = talk.floor(1)
    budget_left = left_of_budget(db, buyer)
    return match.want.max_price_cents >= floor_each and budget_left >= floor_each


# See also: https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-DEADLOCKS
def lock_rules(db: Session, buyers: list[Business]) -> None:
    for buyer in sorted(buyers, key=lambda business: business.id):
        same = (
            update(Rules)
            .where(Rules.business_id == buyer.id)
            .values(floor_percent=Rules.floor_percent)
        )
        db.execute(same)
        db.refresh(buyer.rules)


def after_publish(db: Session, listing: Listing) -> list[Deal]:
    agreed = []
    matches = find_matches(db, listing)
    lock_listing(db, listing.id)
    lock_rules(db, [match.business for match in matches])
    for match in matches:
        if available(db, listing) <= 0:
            break
        if could_agree(db, listing, match):
            deal = run_talk(db, listing, match)
            if deal.status in OPEN_DEAL:
                agreed.append(deal)
    return agreed


def after_want(db: Session, want: Want) -> Deal | None:
    query = select(Listing).where(Listing.status == "live", Listing.seller_id != want.business_id)
    found = []
    for listing in db.scalars(query):
        if worth_asking(listing, want):
            found += [(listing, m) for m in find_matches(db, listing) if m.want.id == want.id]
    found.sort(key=lambda pair: (-pair[1].score, pair[1].distance_km))
    for listing_id in sorted(listing.id for listing, _ in found):
        lock_listing(db, listing_id)
    if found:
        lock_rules(db, [want.business])
    for listing, match in found:
        db.refresh(listing)
        still_live = listing.status == "live" and available(db, listing) > 0
        if still_live and could_agree(db, listing, match):
            deal = run_talk(db, listing, match)
            if deal.status in OPEN_DEAL:
                return deal
    return None


class RulesIn(BaseModel):
    floor_percent: int = Field(90, ge=50, le=100)
    monthly_budget_cents: int = Field(0, ge=0, le=10_000_000)
    max_distance_km: int = Field(5, ge=1, le=50)
    auto_approve_donations: bool = False
    auto_approve_free: bool = False
    auto_approve_sales: bool = False
    auto_list_signals: bool = False
    bin_full_kg: float = Field(20, gt=0, le=1000)


def rules_out(business: Business) -> dict:
    return as_dict(business.rules, exclude=("business_id",))


@router.get("/rules")
def get_rules(business: Business = Depends(current_business)):
    return rules_out(business)


@router.put("/rules")
def put_rules(
    body: RulesIn,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    for key, value in body.model_dump().items():
        setattr(business.rules, key, value)
    db.commit()
    return rules_out(business)
