from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, object_session

from app import ai
from app.agents import after_publish
from app.auth import current_business
from app.db import ApiError, as_dict, get_db, get_or_404, require, utcnow
from app.deals import amount, available, deal_out, lock_listing
from app.models import (
    Business,
    Category,
    Condition,
    Deal,
    Listing,
    Photo,
    apart_km,
    handovers,
    origin_of,
    place_of,
)

router = APIRouter()
PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
PHOTO_SIGNATURES = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG", "webp": b"RIFF"}
MAX_PHOTO_BYTES = 8 * 1024 * 1024


def listing_out(listing: Listing, viewer: Business | None = None) -> dict:
    out = as_dict(listing)
    out["origin"] = origin_of(listing)
    seller = listing.seller
    out["seller"] = {
        "id": seller.id,
        "name": seller.name,
        "area": seller.area,
        "face_url": seller.face_url,
    }
    if viewer is not None:
        db = object_session(listing)
        out["distance_km"] = apart_km(viewer, seller)
        out["seller"]["handovers"] = handovers(db, seller)
        out["seller"]["partner"] = handovers(db, seller, viewer) > 0
        out["seller"]["lat"], out["seller"]["lon"] = place_of(seller)
    return out


def own_listing(db: Session, listing_id: str, business: Business) -> Listing:
    listing = get_or_404(db, Listing, listing_id, "That listing")
    require(listing.seller_id == business.id, 403, "not_yours", "That listing is not yours.")
    return listing


# Source: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
def save_photo(db: Session, business: Business, photo: UploadFile) -> tuple[bytes, str, str]:
    extension = PHOTO_TYPES.get(photo.content_type or "")
    require(extension is not None, 422, "bad_photo", "Use a JPEG, PNG or WebP photo.")
    data = photo.file.read(MAX_PHOTO_BYTES + 1)
    require(len(data) <= MAX_PHOTO_BYTES, 422, "photo_too_large", "Use a photo under 8 MB.")
    signature_ok = data.startswith(PHOTO_SIGNATURES[extension])
    # Source: https://developers.google.com/speed/webp/docs/riff_container
    if extension == "webp":
        signature_ok = signature_ok and data[8:12] == b"WEBP"
    require(signature_ok, 422, "bad_photo", "That file is not a readable photo.")
    kept = Photo(business_id=business.id, media_type=photo.content_type or "", data=data)
    db.add(kept)
    db.flush()
    return data, kept.media_type, f"/api/photos/{kept.id}"


# Source: https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control#immutable
# See also: https://fastapi.tiangolo.com/advanced/custom-response/#response
@router.get("/photos/{photo_id}")
def get_photo(photo_id: str, db: Session = Depends(get_db)):
    photo = get_or_404(db, Photo, photo_id)
    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    return Response(photo.data, media_type=photo.media_type, headers=headers)


def last_photo(db: Session, seller: Business, title: str) -> str | None:
    query = select(Listing.photo_url).where(
        Listing.seller_id == seller.id, Listing.title == title, Listing.photo_url.is_not(None)
    )
    return db.scalar(query.order_by(Listing.created_at.desc()).limit(1))


# See also: https://docs.sqlalchemy.org/en/20/tutorial/data_select.html#order-by
def last_listing(db: Session, seller: Business, title: str) -> Listing | None:
    query = select(Listing).where(Listing.seller_id == seller.id, Listing.title == title)
    return db.scalar(query.order_by(Listing.created_at.desc()).limit(1))


def make_drafts(
    db: Session,
    seller: Business,
    items: list[ai.Item],
    source: str,
    model: str,
    photo_url: str | None = None,
    said: str = "",
    origin_name: str = "",
) -> list[Listing]:
    drafts = []
    for item in items:
        kilos = ai.stated_weight(said, item.unit) if len(items) == 1 else None
        if kilos:
            item = item.model_copy(update={"quantity": kilos, "unit": "kg", "weight_kg": kilos})
        stated = ai.stated_price(said, item.quantity) if len(items) == 1 else None
        if stated is not None:
            low, high, why = stated, stated, "The price you gave."
        elif model == ai.SIMULATED:
            low, high = ai.known_price(item)
            why = ai.SIMILAR if ai.known(f"{item.title} {item.description}") else ai.GUESS
        else:
            low, high, why = ai.priced(item)
        listing = Listing(
            seller_id=seller.id,
            title=item.title,
            description=item.description,
            category=item.category,
            quantity=item.quantity,
            unit=item.unit,
            weight_kg=item.weight_kg,
            photo_url=photo_url or last_photo(db, seller, item.title),
            source=source,
            ai_model=model,
            origin_name=origin_name,
            condition=item.condition,
            brand=item.brand.strip(),
            condition_reason=item.condition_reason.strip(),
            price_reason=why,
            prompt_version=ai.PROMPT_VERSION,
        )
        uncounted = said and not ai.COUNTED.search(said)
        before = last_listing(db, seller, item.title) if uncounted else None
        if before:
            listing.quantity, listing.unit = before.quantity, before.unit
            listing.weight_kg = before.weight_kg
        if 0 < (low + high) / 2 < 100 and listing.quantity > 1:
            low, high = low * listing.quantity, high * listing.quantity
            counted = amount(listing.quantity, listing)
            listing.description = f"About {counted}. {listing.description}".strip()
            listing.quantity, listing.unit = 1, "lot"
        listing.suggested_low_cents, listing.suggested_high_cents = low, high
        listing.price_cents = low if stated is not None else ai.round_50((low + high) / 2)
        db.add(listing)
        drafts.append(listing)
    db.commit()
    return drafts


# Source: https://fastapi.tiangolo.com/tutorial/request-forms-and-files/#define-file-and-form-parameters
@router.post("/listings/draft", status_code=201)
def draft(
    photo: UploadFile | None = File(None),
    text: str = Form("", max_length=2000),
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    require(bool(photo or text.strip()), 422, "nothing_to_draft", "Add a photo or a line of text.")
    image, photo_url = None, None
    if photo:
        data, media_type, photo_url = save_photo(db, business, photo)
        image = (data, media_type)
    items, model = ai.draft(text.strip(), image, (photo.filename or "") if photo else "")
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    source = "photo" if photo else "text"
    drafts = make_drafts(db, business, items, source, model, photo_url, text)
    return {"drafts": [listing_out(x) for x in drafts]}


# See also: https://docs.python.org/3/library/zoneinfo.html#using-zoneinfo
def open_later_today(seller: Business, now: datetime) -> bool:
    if not seller.closes_at:
        return True
    return now.astimezone(ai.DUBLIN).strftime("%H:%M") < seller.closes_at


@router.get("/listings")
def list_listings(
    q: str = "",
    sort: Literal["nearest", "price", "newest"] = "newest",
    free: bool = False,
    within_km: float | None = Query(None, gt=0, le=100),
    collect_today: bool = False,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    query = (
        select(Listing)
        .join(Listing.seller)
        .where(
            Listing.status == "live",
            Listing.seller_id != business.id,
            Business.deleted_at.is_(None),
        )
    )
    if q.strip():
        pattern = f"%{q.strip()}%"
        query = query.where(or_(Listing.title.ilike(pattern), Listing.description.ilike(pattern)))
    if free:
        query = query.where(Listing.price_cents == 0)
    found = list(db.scalars(query.order_by(Listing.published_at.desc())))
    if within_km is not None:
        found = [x for x in found if apart_km(business, x.seller) <= within_km]
    if collect_today:
        now = utcnow()
        found = [x for x in found if open_later_today(x.seller, now)]
    if sort == "nearest":
        found.sort(key=lambda x: apart_km(business, x.seller))
    elif sort == "price":
        found.sort(key=lambda x: x.price_cents)
    return [listing_out(x, business) for x in found]


@router.get("/listings/{listing_id}")
def get_listing(
    listing_id: str,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    listing = get_or_404(db, Listing, listing_id, "That listing")
    if listing.seller_id != business.id and listing.status in ("draft", "withdrawn"):
        raise ApiError(404, "not_found", "That listing was not found.")
    return listing_out(listing, business)


class ListingChange(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=2000)
    category: Category | None = None
    quantity: int | None = Field(None, ge=1, le=100_000)
    unit: str | None = Field(None, min_length=1, max_length=20)
    condition: Condition | None = None
    price_cents: int | None = Field(None, ge=0, le=10_000_000)
    brand: str | None = Field(None, max_length=60)


@router.patch("/listings/{listing_id}")
def change_listing(
    listing_id: str,
    body: ListingChange,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    lock_listing(db, listing_id)
    listing = own_listing(db, listing_id, business)
    editable = listing.status in ("draft", "live") and available(db, listing) == listing.quantity
    require(editable, 409, "not_editable", "Only a draft or live listing with no deal can change.")
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "quantity" in changes and listing.quantity:
        listing.weight_kg = round(listing.weight_kg * changes["quantity"] / listing.quantity, 2)
    for key, value in changes.items():
        setattr(listing, key, value)
    db.commit()
    return listing_out(listing)


def publish_draft(db: Session, listing_id: str, business: Business) -> tuple[Listing, list[Deal]]:
    lock_listing(db, listing_id)
    listing = own_listing(db, listing_id, business)
    require(listing.status == "draft", 409, "not_draft", "This listing is already published.")
    listing.status, listing.published_at = "live", utcnow()
    deals = after_publish(db, listing)
    db.commit()
    return listing, deals


@router.post("/listings/{listing_id}/publish")
def publish(
    listing_id: str,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    listing, deals = publish_draft(db, listing_id, business)
    return {"listing": listing_out(listing), "deals": [deal_out(deal, business) for deal in deals]}


@router.post("/listings/{listing_id}/withdraw")
def withdraw(
    listing_id: str,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    lock_listing(db, listing_id)
    listing = own_listing(db, listing_id, business)
    allowed = listing.status in ("draft", "live") and available(db, listing) == listing.quantity
    require(allowed, 409, "cannot_withdraw", "This listing has a deal. Cancel the deal first.")
    listing.status = "withdrawn"
    db.commit()
    return listing_out(listing)


@router.get("/public/listings/{listing_id}")
def public_listing(listing_id: str, db: Session = Depends(get_db)):
    listing = get_or_404(db, Listing, listing_id, "That listing")
    if listing.status not in ("live", "agreed", "closed"):
        raise ApiError(404, "not_found", "That listing was not found.")
    keys = (
        "id",
        "title",
        "description",
        "quantity",
        "unit",
        "price_cents",
        "photo_url",
        "category",
        "status",
    )
    out = {key: getattr(listing, key) for key in keys}
    out["seller"] = {
        "name": listing.seller.name,
        "area": listing.seller.area,
        "face_url": listing.seller.face_url,
    }
    out["origin"] = origin_of(listing)
    return out
