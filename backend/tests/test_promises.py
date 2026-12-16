import math
from dataclasses import replace
from types import SimpleNamespace as NS

from hypothesis import HealthCheck
from hypothesis import settings as runs
from hypothesis import strategies as st

from app import ai
from app.agents import Talk

MANY = runs(
    max_examples=1000,
    deadline=None,
    derandomize=True,
    database=None,
    suppress_health_check=[HealthCheck.too_slow],
)


RULES = ["floor", "limit", "budget", "distance", "available", "asked"]


def probe_one_rule(draw, case, most):
    rule, step = draw(st.sampled_from(RULES)), draw(st.sampled_from([-1, 0, 1]))
    count = draw(st.integers(1, most))
    lowest = math.ceil(case.price * count * case.floor / 100)
    total = draw(st.integers(lowest, case.max_each * count))
    if rule == "floor":
        total = max(lowest + step, 0)
    if rule == "limit":
        total = max(case.max_each * count + step, 0)
    if rule == "available":
        count, case.wanted = max(case.available + step, 1), None
        total = case.max_each * count
    if rule == "asked":
        case.wanted = draw(st.integers(1, case.available))
        count = max(case.wanted + step, 1)
        case.available = max(case.available, count)
        total = case.max_each * count
    case.budget = total - step if rule == "budget" else max(case.budget, total + 10)
    if rule == "distance":
        case.distance = max(min(case.seller_reach, case.buyer_reach) + step / 4, 0)
    opening = ai.Move(action="offer", quantity=count, price_cents=total)
    case.buyer_moves = [opening, *case.buyer_moves]
    case.seller_moves = [ai.Move(action="accept"), *case.seller_moves]


class FloorOneCentLower(Talk):
    def floor(self, quantity):
        return super().floor(quantity) - 1


def wanting(talk, **changed):
    return replace(talk, want=NS(**{**vars(talk.want), **changed}))


ONE_STEP_TOO_GENEROUS = {
    "a floor one cent lower": lambda talk: FloorOneCentLower(**vars(talk)),
    "a limit one cent higher": lambda talk: wanting(
        talk, max_price_cents=talk.want.max_price_cents + 1
    ),
    "a budget one cent higher": lambda talk: replace(talk, budget_left=talk.budget_left + 1),
    "the month's whole budget in place of what is left": lambda talk: replace(
        talk, budget_left=talk.buyer.rules.monthly_budget_cents
    ),
    "one more than is available": lambda talk: replace(talk, available=talk.available + 1),
    "one more than was asked for": lambda talk: wanting(
        talk, quantity=talk.want.quantity and talk.want.quantity + 1
    ),
    "a quarter of a kilometre further": lambda talk: replace(
        talk, distance_km=talk.distance_km - 0.25
    ),
}
