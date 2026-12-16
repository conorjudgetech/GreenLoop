import math
import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.db import utcnow
from app.models import Category, Condition

PROMPT_VERSION = "lean-1"
SIMULATED = "simulated"
DUBLIN = ZoneInfo("Europe/Dublin")


# See also: https://fastapi.tiangolo.com/tutorial/body-fields/#declare-model-attributes
class Item(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=500)
    category: Category
    quantity: int = Field(ge=1, le=100_000)
    unit: str = Field("pieces", min_length=1, max_length=20)
    weight_kg: float = Field(ge=0, le=100_000)
    condition: Condition = "Good"


class Fit(BaseModel):
    want_id: str
    score: float = Field(ge=0, le=1)
    reason: str = Field("", max_length=200)


class Wanted(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    category: Category
    quantity: int | None = Field(None, ge=1, le=100_000)
    max_price_cents: int = Field(0, ge=0, le=10_000_000)


class Move(BaseModel):
    action: Literal["offer", "counter", "accept", "walk_away"]
    price_cents: int = Field(0, ge=0)
    quantity: int = Field(0, ge=0)
    pickup_at: datetime | None = None
    message: str = Field("", max_length=600)


KNOWN = [
    (
        ("keepcup", "keep cup", "reusable cup"),
        "Keep cups",
        "packaging_containers",
        0.2,
        400,
        600,
        "Reusable keep cups, clean and ready to use.",
    ),
    (
        ("cardboard", "box"),
        "Cardboard boxes",
        "packaging_containers",
        0.3,
        0,
        40,
        "Flat-packed cardboard boxes.",
    ),
    (
        ("boards (seconds", "boards, seconds", "oak and ash offcuts"),
        "Serving boards",
        "furniture_equipment",
        1.0,
        800,
        1200,
        "Oak and ash offcuts, with small knots and uneven edges.",
    ),
    (
        ("board",),
        "Serving boards",
        "furniture_equipment",
        1.0,
        400,
        600,
        "Wooden serving boards with light marks from use.",
    ),
    (
        ("jar",),
        "Glass jars",
        "packaging_containers",
        0.25,
        12,
        21,
        "Clean glass jars, about 200 to 300 ml, lids included.",
    ),
    (
        ("coffee ground", "grounds"),
        "Spent coffee grounds",
        "horticulture_organic",
        1,
        0,
        0,
        "Spent coffee grounds from today's service, bagged.",
    ),
    (
        ("bread", "loaf", "loaves", "sourdough", "baguette"),
        "Bread",
        "food_beverage",
        0.5,
        0,
        150,
        "Today's bread, baked this morning.",
    ),
    (
        ("pastr", "croissant", "scone", "muffin", "brownie", "cake"),
        "Pastries",
        "food_beverage",
        0.1,
        0,
        120,
        "Today's pastries, baked this morning.",
    ),
    (("milk", "juice", "cordial"), "Drinks", "food_beverage", 1, 50, 150, "Sealed and in date."),
    (
        ("sack", "hessian"),
        "Hessian coffee sacks",
        "textiles",
        0.5,
        100,
        200,
        "Empty hessian sacks from green coffee beans.",
    ),
    (
        ("fabric", "offcut", "linen", "cloth", "towel"),
        "Fabric offcuts",
        "textiles",
        0.3,
        100,
        200,
        "Clean fabric offcuts in mixed sizes.",
    ),
    (("chair", "stool"), "Chairs", "furniture_equipment", 5, 1000, 2500, "Sturdy, some wear."),
    (("table",), "Tables", "furniture_equipment", 15, 2000, 5000, "Sturdy, some wear."),
    (
        ("pallet",),
        "Broken pallets",
        "raw_materials",
        12,
        200,
        400,
        "Broken pallets. The timber is dry and sound.",
    ),
    (("crate",), "Wooden crates", "raw_materials", 3, 200, 500, "Solid wooden crates."),
    (
        ("mug", "plate", "bowl"),
        "Crockery",
        "furniture_equipment",
        0.4,
        100,
        300,
        "Café crockery, some with small chips.",
    ),
    (
        ("paper", "folder", "envelope", "printer"),
        "Office supplies",
        "office_supplies",
        0.5,
        50,
        200,
        "Unused office supplies.",
    ),
    (
        ("laptop", "monitor", "keyboard", "cable"),
        "Electronics",
        "electronics",
        1.5,
        500,
        3000,
        "Working, wiped and tested.",
    ),
    (
        ("spent compost", "mushroom compost"),
        "Spent mushroom compost",
        "horticulture_organic",
        1,
        0,
        0,
        "Spent compost from mushroom growing, bagged. Good for beds and borders.",
    ),
    (
        ("plant", "compost", "soil", "seed"),
        "Plants and compost",
        "horticulture_organic",
        1,
        0,
        300,
        "Healthy plants and garden material.",
    ),
    (("wax", "candle"), "Candle wax", "raw_materials", 1, 200, 400, "Clean wax offcuts."),
]
NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "dozen": 12,
    "twelve": 12,
    "twenty": 20,
    "thirty": 30,
}
UNITS = {
    "kg": "kg",
    "kgs": "kg",
    "kilos": "kg",
    "litres": "litres",
    "liters": "litres",
    "l": "litres",
    "boxes": "boxes",
    "box": "boxes",
    "bags": "bags",
    "bag": "bags",
    "trays": "trays",
}
ITEM_PATTERN = re.compile(
    r"^(?:about|around|roughly|approx\.?|~)?\s*(\d+|[a-z]+\b)?\s*"
    r"(kg|kgs|kilos|litres|liters|l|boxes|box|bags|bag|trays)?\b\s*(?:of\s+)?(.*)$"
)
DEMO_PHOTO_TEXT = "12 keep cups, 2 serving boards, about 30 glass jars"


def known(text: str):
    lowered = text.lower()
    for entry in KNOWN:
        if any(stem in lowered for stem in entry[0]):
            return entry
    return None


CONDITION_WORDS = (
    (
        "Imperfect",
        ("seconds", "imperfect", "knots", "uneven", "chipped", "dented", "broken", "scratched"),
    ),
    ("By-product", ("spent", "grounds", "offcut", "chaff", "sawdust", "by-product", "trimmings")),
    ("New", ("unused", "unopened", "sealed", "brand new")),
)


def condition_of(text: str) -> str:
    lowered = text.lower()
    for condition, words in CONDITION_WORDS:
        if any(word in lowered for word in words):
            return condition
    return "Good"


def parse_item(chunk: str) -> Item | None:
    match = ITEM_PATTERN.match(chunk.strip().lower())
    if not match:
        return None
    number, unit, rest = match.groups()
    if number and not number.isdigit() and number not in NUMBER_WORDS:
        rest, number, unit = " ".join(f"{number} {unit or ''} {rest}".split()), None, None
    if not rest.strip():
        return None
    quantity = int(number) if number and number.isdigit() else NUMBER_WORDS.get(number or "", 1)
    entry = known(rest)
    unit = UNITS.get(unit or "", "pieces")
    if entry is None:
        title = rest.strip(" .").capitalize()[:120]
        return Item(
            title=title,
            category="other",
            quantity=max(quantity, 1),
            unit=unit,
            weight_kg=0.5 * max(quantity, 1),
            condition=condition_of(chunk),
        )
    _, title, category, kg_each, _, _, description = entry
    weight = quantity if unit in ("kg", "litres") else round(kg_each * quantity, 2)
    return Item(
        title=title,
        description=description,
        category=category,
        quantity=max(quantity, 1),
        unit=unit,
        weight_kg=weight,
        condition=condition_of(f"{chunk} {description}"),
    )


def simulated_draft(filename: str, text: str) -> list[Item]:
    name = filename.lower()
    if not text and ("shelf" in name or "demo" in name):
        text = DEMO_PHOTO_TEXT
    elif not text:
        text = re.sub(r"\.[a-z0-9]+$|[-_]+|\d{3,}", " ", name).strip() or "item from photo"
    text = ASKED_PRICE.sub(" ", FREE_PATTERN.sub(" ", text.lower()))
    chunks = re.split(r",|;|\n|\band\b|\bplus\b", text)
    return [item for chunk in chunks if (item := parse_item(chunk))][:10]


def draft(text: str, filename: str = "") -> tuple[list[Item], str]:
    return simulated_draft(filename, text), SIMULATED


# See also: https://docs.python.org/3/library/re.html#regular-expression-syntax
PRICE_PATTERN = re.compile(
    r"(?:€|\beur(?:o|os)?\b)\s*(\d+(?:[.,]\d{1,2})?)|(\d+(?:[.,]\d{1,2})?)\s*(?:€|euros?\b)"
)
AMOUNT = r"(\d+(?:[.,]\d{1,2})?)"
EACH = r"\s*(?:each|apiece|a piece|per\s+\w+)"
FOR_ALL = r"\s*(?:for\s+)?(?:the\s+lot|all|everything|in\s+total|altogether)\b"
AFTER_EUROS = r"(?=\s*(?:$|[,;.!]|each|apiece|a piece|per\b|for\b|in\b|altogether))"
ASKED_PRICE = re.compile(
    rf"(?:\b(?:at|for)\s+)?(?:€\s*{AMOUNT}|{AMOUNT}\s*(?:€|euros?\b){AFTER_EUROS})"
    rf"(?:(?P<each>{EACH})|{FOR_ALL})?"
)
FREE_PATTERN = re.compile(
    r"^free\b(?![\s-]*(?:range|of|from)\b)|(?:[,;.]\s*|\bfor\s+)free\b(?=\s*(?:$|[,;.!]|to\b))"
)
ASKING = (
    r"(?:find|needs?(?!\s+(?:me|my|you|your)\b)|looking for|look for|wanted|get me|source|buy"
    r"|searching for)"
)
REQUEST_PATTERN = re.compile(rf"\b{ASKING}\b")
ASKED_PATTERN = re.compile(
    rf"\b{ASKING}\s+(?:me\s+|us\s+)?(?:some\s+|a\s+|an\s+|\d+\s+)?([a-z][a-z -]{{2,60}}?)"
    r"(?=[,.]|\s+up to|\s+for\b|\s+under\b|$)"
)


def said(text: str) -> str:
    return "request" if REQUEST_PATTERN.search(text.lower()) else "listing"


def cents_of(priced: re.Match) -> int:
    return round(float((priced.group(1) or priced.group(2)).replace(",", ".")) * 100)


def stated_price(text: str, quantity: int) -> int | None:
    lowered = text.lower().strip()
    if FREE_PATTERN.search(lowered):
        return 0
    priced = ASKED_PRICE.search(lowered)
    if priced and (quantity == 1 or priced.group("each")):
        return cents_of(priced)
    return None


def simulated_want(text: str) -> Wanted:
    lowered = text.lower()
    priced = PRICE_PATTERN.search(lowered)
    most = cents_of(priced) if priced else 0
    words = re.findall(r"[a-z]+|\d+", PRICE_PATTERN.sub(" ", lowered))
    counts = [word for word in words if word.isdigit() or word in NUMBER_WORDS]
    firm = [word for word in counts if word not in ("a", "an")]
    quantity = None
    if firm:
        quantity = int(firm[0]) if firm[0].isdigit() else NUMBER_WORDS[firm[0]]
        quantity = min(max(quantity, 1), 100_000)
    elif counts:
        quantity = 1
    entry = known(lowered)
    if entry:
        return Wanted(text=entry[1], category=entry[2], quantity=quantity, max_price_cents=most)
    asked = ASKED_PATTERN.search(lowered)
    item = (asked.group(1) if asked else lowered).strip(" .").capitalize()[:300]
    if len(item) < 3:
        item = text[:300]
    return Wanted(text=item, category="other", quantity=quantity, max_price_cents=most)


def want_from(text: str) -> tuple[Wanted, str]:
    return simulated_want(text), SIMULATED


def known_price(item: Item) -> tuple[int, int]:
    entry = known(f"{item.title} {item.description}")
    return (entry[4], entry[5]) if entry else (100, 300)


def stems(text: str) -> set[str]:
    stop = {"for", "and", "the", "with", "from", "some", "any", "our", "your", "about", "making"}
    words = re.findall(r"[a-z]{3,}", text.lower().replace("keepcup", "keep cup"))
    return {word.rstrip("s")[:5] for word in words if word not in stop}


def match(listing_text: str, wants: list[tuple[str, str]]) -> list[Fit]:
    if not wants:
        return []
    listing_stems = stems(listing_text)
    fits = []
    for want_id, text in wants:
        shared = listing_stems & stems(text)
        if shared:
            score = min(1.0, 0.5 + 0.25 * len(shared))
            fits.append(Fit(want_id=want_id, score=score, reason=f"Wants {text}"))
    return fits


def next_pickup(now: datetime | None = None) -> datetime:
    local = (now or utcnow()).astimezone(DUBLIN) + timedelta(days=1)
    local += timedelta(days=(3 - local.weekday()) % 7)
    return local.replace(hour=16, minute=0, second=0, microsecond=0).astimezone(UTC)


def when(moment: datetime) -> str:
    local = moment.astimezone(DUBLIN)
    return f"{local:%A %-d %B} at {local:%H:%M}"


def euro(cents: int) -> str:
    return f"€{cents / 100:,.2f}"


def round_50(cents: float) -> int:
    return int(cents / 50 + 0.5) * 50


def simulated_move(talk: dict) -> Move:
    last = talk["history"][-1] if talk["history"] else None
    wanted = talk.get("wanted") or talk["available"]
    quantity = last["quantity"] if last else min(talk["available"], wanted)
    if talk["side"] == "buyer":
        if talk["feedback"]:
            return Move(action="walk_away", message="That does not work for us. Thanks anyway.")
        if last is None:
            share = 1 if talk.get("fixed_price") else 0.8
            each = min(round_50(talk["list_price_cents"] * share), talk["max_each_cents"])
            pickup = next_pickup()
            count = f"all {quantity}" if quantity == talk["available"] else str(quantity)
            return Move(
                action="offer",
                price_cents=each * quantity,
                quantity=quantity,
                pickup_at=pickup,
                message=(
                    f"We can offer {euro(each)} each for {count}. "
                    if each
                    else f"We would be glad to take {count} for free. "
                )
                + f"We can collect {when(pickup)}.",
            )
        limit = min(talk["max_each_cents"] * quantity, talk["budget_left_cents"])
        if last["price_cents"] <= limit:
            return Move(action="accept", message="That works for us. Thank you.")
        return Move(action="walk_away", message="That is more than we can spend this month.")
    if talk["feedback"]:
        each = min(math.ceil(talk["floor_cents_each"] / 50) * 50, talk["list_price_cents"])
        return Move(
            action="counter",
            price_cents=each * quantity,
            quantity=quantity,
            pickup_at=last["pickup_at"] if last else None,
            message=f"We can do {euro(each)} each. Collection then works.",
        )
    return Move(action="accept", message="Happy with that.")


def agent_move(talk: dict) -> Move:
    return simulated_move(talk)
