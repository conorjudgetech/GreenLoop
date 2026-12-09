import re

from pydantic import BaseModel, Field

from app.models import Category

SIMULATED = "simulated"
PROMPT_VERSION = "lean-1"
KNOWN = [
    (
        ("keepcup", "keep cup", "reusable cup"),
        "Keep cups",
        "packaging_containers",
        0.2,
        "Reusable keep cups, clean and ready to use.",
    ),
    (
        ("cardboard", "box"),
        "Cardboard boxes",
        "packaging_containers",
        0.3,
        "Flat-packed cardboard boxes.",
    ),
    (
        ("boards (seconds", "boards, seconds", "oak and ash offcuts"),
        "Serving boards",
        "furniture_equipment",
        1.0,
        "Oak and ash offcuts, with small knots and uneven edges.",
    ),
    (
        ("board",),
        "Serving boards",
        "furniture_equipment",
        1.0,
        "Wooden serving boards with light marks from use.",
    ),
    (
        ("jar",),
        "Glass jars",
        "packaging_containers",
        0.25,
        "Clean glass jars, about 200 to 300 ml, lids included.",
    ),
    (
        ("coffee ground", "grounds"),
        "Spent coffee grounds",
        "horticulture_organic",
        1,
        "Spent coffee grounds from today's service, bagged.",
    ),
    (
        ("bread", "loaf", "loaves", "sourdough", "baguette"),
        "Bread",
        "food_beverage",
        0.5,
        "Today's bread, baked this morning.",
    ),
    (
        ("pastr", "croissant", "scone", "muffin", "brownie", "cake"),
        "Pastries",
        "food_beverage",
        0.1,
        "Today's pastries, baked this morning.",
    ),
    (("milk", "juice", "cordial"), "Drinks", "food_beverage", 1, "Sealed and in date."),
    (
        ("sack", "hessian"),
        "Hessian coffee sacks",
        "textiles",
        0.5,
        "Empty hessian sacks from green coffee beans.",
    ),
    (
        ("fabric", "offcut", "linen", "cloth", "towel"),
        "Fabric offcuts",
        "textiles",
        0.3,
        "Clean fabric offcuts in mixed sizes.",
    ),
    (("chair", "stool"), "Chairs", "furniture_equipment", 5, "Sturdy, some wear."),
    (("table",), "Tables", "furniture_equipment", 15, "Sturdy, some wear."),
    (
        ("pallet",),
        "Broken pallets",
        "raw_materials",
        12,
        "Broken pallets. The timber is dry and sound.",
    ),
    (("crate",), "Wooden crates", "raw_materials", 3, "Solid wooden crates."),
    (
        ("mug", "plate", "bowl"),
        "Crockery",
        "furniture_equipment",
        0.4,
        "Café crockery, some with small chips.",
    ),
    (
        ("paper", "folder", "envelope", "printer"),
        "Office supplies",
        "office_supplies",
        0.5,
        "Unused office supplies.",
    ),
    (
        ("laptop", "monitor", "keyboard", "cable"),
        "Electronics",
        "electronics",
        1.5,
        "Working, wiped and tested.",
    ),
    (
        ("spent compost", "mushroom compost"),
        "Spent mushroom compost",
        "horticulture_organic",
        1,
        "Spent compost from mushroom growing, bagged. Good for beds and borders.",
    ),
    (
        ("plant", "compost", "soil", "seed"),
        "Plants and compost",
        "horticulture_organic",
        1,
        "Healthy plants and garden material.",
    ),
    (("wax", "candle"), "Candle wax", "raw_materials", 1, "Clean wax offcuts."),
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
# See also: https://github.com/NYTimes/ingredient-phrase-tagger
ITEM_PATTERN = re.compile(
    r"^(?:about|around|roughly|approx\.?|~)?\s*(\d+|[a-z]+\b)?\s*"
    r"(kg|kgs|kilos|litres|liters|l|boxes|box|bags|bag|trays)?\b\s*(?:of\s+)?(.*)$"
)


class Item(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=500)
    category: Category
    quantity: int = Field(ge=1, le=100_000)
    unit: str = Field("pieces", min_length=1, max_length=20)
    weight_kg: float = Field(ge=0, le=100_000)


def known(text: str):
    lowered = text.lower()
    for entry in KNOWN:
        if any(stem in lowered for stem in entry[0]):
            return entry
    return None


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
        )
    _, title, category, kg_each, description = entry
    weight = quantity if unit in ("kg", "litres") else round(kg_each * quantity, 2)
    return Item(
        title=title,
        description=description,
        category=category,
        quantity=max(quantity, 1),
        unit=unit,
        weight_kg=weight,
    )


def simulated_draft(text: str) -> list[Item]:
    chunks = re.split(r",|;|\n|\band\b|\bplus\b", text.lower())
    return [item for chunk in chunks if (item := parse_item(chunk))][:10]


def draft(text: str) -> tuple[list[Item], str]:
    return simulated_draft(text), SIMULATED
