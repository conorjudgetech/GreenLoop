from typing import Annotated

from fastapi import APIRouter, Depends, Form
from sqlalchemy.orm import Session

from app import ai
from app.auth import current_business
from app.db import as_dict, get_session
from app.deals import amount
from app.errors import require
from app.models import Business, Listing

router = APIRouter()


def listing_out(listing: Listing) -> dict:
    out = as_dict(listing)
    seller = listing.seller
    out["seller"] = {"id": seller.id, "name": seller.name, "area": seller.area}
    return out


def make_drafts(
    session: Session,
    seller: Business,
    items: list[ai.Item],
    source: str,
    model: str,
    said: str = "",
) -> list[Listing]:
    drafts = []
    for item in items:
        listing = Listing(
            seller_id=seller.id,
            title=item.title,
            description=item.description,
            category=item.category,
            quantity=item.quantity,
            unit=item.unit,
            weight_kg=item.weight_kg,
            source=source,
            ai_model=model,
            prompt_version=ai.PROMPT_VERSION,
        )
        stated = ai.stated_price(said, item.quantity) if len(items) == 1 else None
        low, high = (stated, stated) if stated is not None else ai.known_price(item)
        if 0 < (low + high) / 2 < 100 and listing.quantity > 1:
            low, high = low * listing.quantity, high * listing.quantity
            counted = amount(listing.quantity, listing)
            listing.description = f"About {counted}. {listing.description}".strip()
            listing.quantity, listing.unit = 1, "lot"
        listing.suggested_low_cents, listing.suggested_high_cents = low, high
        listing.price_cents = low if stated is not None else ai.round_50((low + high) / 2)
        session.add(listing)
        drafts.append(listing)
    session.commit()
    return drafts


@router.post("/listings/draft", status_code=201)
def draft(
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
    text: Annotated[str, Form(max_length=2000)] = "",
):
    require(bool(text.strip()), 422, "nothing_to_draft", "Add a few words.")
    items, model = ai.draft(text.strip())
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    drafts = make_drafts(session, business, items, "text", model, text)
    return {"drafts": [listing_out(listing) for listing in drafts]}
