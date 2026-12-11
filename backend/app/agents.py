import math
import re
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import ai
from app.ai import euro
from app.auth import current_business
from app.db import as_dict, get_session
from app.models import Business, Listing, Want

router = APIRouter()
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

    def floor(self, quantity: int) -> int:
        rules = self.seller.rules
        food_for_charity = self.listing.category == "food_beverage" and self.buyer.kind == "charity"
        if food_for_charity and rules.charities_first_for_food:
            return 0
        return math.ceil(self.listing.price_cents * quantity * rules.floor_percent / 100)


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


class RulesIn(BaseModel):
    agent_on: bool = False
    floor_percent: int = Field(90, ge=50, le=100)
    monthly_budget_cents: int = Field(0, ge=0, le=10_000_000)
    max_distance_km: int = Field(5, ge=1, le=50)
    charities_first_for_food: bool = True


def rules_out(business: Business) -> dict:
    out = as_dict(business.rules)
    del out["business_id"]
    return out


@router.get("/rules")
def get_rules(business: Annotated[Business, Depends(current_business)]):
    return rules_out(business)


@router.put("/rules")
def put_rules(
    body: RulesIn,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    for key, value in body.model_dump().items():
        setattr(business.rules, key, value)
    session.commit()
    return rules_out(business)
