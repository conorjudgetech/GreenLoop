import re

from pydantic import BaseModel, Field

from app.models import Category

# See also: https://github.com/NYTimes/ingredient-phrase-tagger
ITEM_PATTERN = re.compile(r"^(?:about|around|roughly|approx\.?|~)?\s*(\d+)?\s*(.*)$")


class Item(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    category: Category
    quantity: int = Field(ge=1, le=100_000)
    weight_kg: float = Field(ge=0, le=100_000)


def parse_item(chunk: str) -> Item | None:
    number, rest = ITEM_PATTERN.match(chunk.strip().lower()).groups()
    if not rest.strip():
        return None
    quantity = int(number) if number else 1
    title = rest.strip(" .").capitalize()[:120]
    return Item(
        title=title, category="other", quantity=max(quantity, 1), weight_kg=0.5 * max(quantity, 1)
    )


def simulated_draft(text: str) -> list[Item]:
    chunks = re.split(r",|;|\n|\band\b|\bplus\b", text.lower())
    return [item for chunk in chunks if (item := parse_item(chunk))][:10]
