import os
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app import ai
from app.auth import current_business
from app.config import settings
from app.db import as_dict, get_session
from app.deals import amount
from app.errors import require
from app.models import Business, Listing, new_id

router = APIRouter()
PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
PHOTO_SIGNATURES = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG", "webp": b"RIFF"}
MAX_PHOTO_BYTES = 8 * 1024 * 1024


def listing_out(listing: Listing) -> dict:
    out = as_dict(listing)
    seller = listing.seller
    out["seller"] = {"id": seller.id, "name": seller.name, "area": seller.area}
    return out


# Source: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
def save_photo(photo: UploadFile) -> str:
    extension = PHOTO_TYPES.get(photo.content_type or "")
    require(extension is not None, 422, "bad_photo", "Use a JPEG, PNG or WebP photo.")
    data = photo.file.read(MAX_PHOTO_BYTES + 1)
    require(len(data) <= MAX_PHOTO_BYTES, 422, "photo_too_large", "Use a photo under 8 MB.")
    signature_ok = data.startswith(PHOTO_SIGNATURES[extension])
    # Source: https://developers.google.com/speed/webp/docs/riff_container
    if extension == "webp":
        signature_ok = signature_ok and data[8:12] == b"WEBP"
    require(signature_ok, 422, "bad_photo", "That file is not a readable photo.")
    name = f"{new_id()}.{extension}"
    with open(os.path.join(settings.upload_dir, name), "wb") as out:
        out.write(data)
    return f"/api/uploads/{name}"


def make_drafts(
    session: Session,
    seller: Business,
    items: list[ai.Item],
    source: str,
    model: str,
    photo_url: str | None = None,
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
            photo_url=photo_url,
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
    photo: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str, Form(max_length=2000)] = "",
):
    require(bool(photo or text.strip()), 422, "nothing_to_draft", "Add a photo or a line of text.")
    photo_url = save_photo(photo) if photo else None
    items, model = ai.draft(text.strip(), (photo.filename or "") if photo else "")
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    source = "photo" if photo else "text"
    drafts = make_drafts(session, business, items, source, model, photo_url, text)
    return {"drafts": [listing_out(listing) for listing in drafts]}
