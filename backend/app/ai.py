import re

from pydantic import BaseModel, Field

from app.models import Category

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
# See also: https://github.com/NYTimes/ingredient-phrase-tagger
ITEM_PATTERN = re.compile(
    r"^(?:about|around|roughly|approx\.?|~)?\s*(\d+|[a-z]+\b)?\s*"
    r"(kg|kgs|kilos|litres|liters|l|boxes|box|bags|bag|trays)?\b\s*(?:of\s+)?(.*)$"
)


class Item(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    category: Category
    quantity: int = Field(ge=1, le=100_000)
    unit: str = Field("pieces", min_length=1, max_length=20)
    weight_kg: float = Field(ge=0, le=100_000)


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
    unit = UNITS.get(unit or "", "pieces")
    title = rest.strip(" .").capitalize()[:120]
    return Item(
        title=title,
        category="other",
        quantity=max(quantity, 1),
        unit=unit,
        weight_kg=0.5 * max(quantity, 1),
    )


def simulated_draft(text: str) -> list[Item]:
    chunks = re.split(r",|;|\n|\band\b|\bplus\b", text.lower())
    return [item for chunk in chunks if (item := parse_item(chunk))][:10]
