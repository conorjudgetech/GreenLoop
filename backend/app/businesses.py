from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_business
from app.db import get_db, get_or_404, require
from app.models import Business, Listing, Want, handovers

router = APIRouter()


def shown_name(business: Business) -> str:
    if business.kind == "individual":
        return (business.name.split() or [""])[0]
    return business.name


def listing_row(listing: Listing) -> dict:
    keys = ("id", "title", "quantity", "unit", "price_cents", "photo_url", "category")
    return {key: getattr(listing, key) for key in keys}


@router.get("/businesses/{business_id}")
def get_business(
    business_id: str,
    viewer: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    business = get_or_404(db, Business, business_id, "That business")
    require(business.deleted_at is None, 404, "not_found", "That business was not found.")
    live = select(Listing).where(Listing.seller_id == business.id, Listing.status == "live")
    # See also: https://docs.sqlalchemy.org/en/20/tutorial/data_select.html#aggregate-functions-with-group-by-having
    asking = select(func.count(Want.id)).where(
        Want.business_id == business.id, Want.met_at.is_(None)
    )
    return {
        "id": business.id,
        "name": shown_name(business),
        "kind": business.kind,
        "area": business.area,
        "face_url": business.face_url,
        "member_since": business.created_at.isoformat(),
        "handovers": handovers(db, business),
        "with_you": 0 if viewer.id == business.id else handovers(db, business, viewer),
        "listings": [
            listing_row(x) for x in db.scalars(live.order_by(Listing.published_at.desc()))
        ],
        "requests": db.scalar(asking),
    }
