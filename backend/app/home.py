from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import bags
from app.auth import current_business
from app.db import as_dict, get_db
from app.deals import deal_out, expire_old
from app.models import (
    BagOrder,
    Business,
    Deal,
    Signal,
)

router = APIRouter()

TCO2E_PER_SHORT_TON = {
    "food_beverage": 0.68,
    "horticulture_organic": 0.54,
    "electronics": 0.02,
    "office_supplies": 0.84,
    "packaging_containers": 0.75,
    "furniture_equipment": 0.17,
    "other": 0.58,
    "textiles": None,
    "raw_materials": None,
}
# Source: https://www.epa.gov/climateleadership/ghg-emission-factors-hub
FACTOR_SOURCE = (
    "US EPA GHG Emission Factors Hub (2025), Table 9, landfilled column, from the WARM model; "
    "GreenLoop factors 2026.1. Textiles and raw materials are pending."
)


def co2e_per_kg(category: str) -> float:
    tons = TCO2E_PER_SHORT_TON.get(category)
    return 0.0 if tons is None else tons * 1000 / 907.18474


@router.get("/today")
def today(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    expire_old(db)
    query = select(Deal).where(or_(Deal.seller_id == business.id, Deal.buyer_id == business.id))
    deals = list(db.scalars(query.order_by(Deal.created_at.desc())))
    cards = [deal_out(deal, business) for deal in deals]
    found = select(Signal).where(Signal.business_id == business.id, Signal.status == "new")
    mine = select(BagOrder).where(BagOrder.status.in_(("paid", "collected")))
    return {
        "orders": [
            bags.order_out(db, order)
            for order in db.scalars(mine.order_by(BagOrder.created_at.desc()))
        ],
        "needs_you": [card for card in cards if card["needs_you"]],
        "suggestions": [as_dict(s) for s in db.scalars(found.order_by(Signal.created_at.desc()))],
    }


@router.get("/impact")
def impact(
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Deal).where(
        or_(Deal.seller_id == business.id, Deal.buyer_id == business.id),
        Deal.status == "completed",
    )
    deals = list(db.scalars(query.order_by(Deal.completed_at)))
    months: dict[str, dict] = {}
    totals = {"kg": 0.0, "co2e": 0.0, "euro": 0, "donated": 0}
    for deal in deals:
        sold = deal.seller_id == business.id
        euro_cents = deal.price_cents if sold else 0
        totals["kg"] += deal.weight_kg
        totals["co2e"] += deal.weight_kg * co2e_per_kg(deal.listing.category)
        totals["euro"] += euro_cents
        totals["donated"] += int(sold and deal.price_cents == 0)
        month = months.setdefault(f"{deal.completed_at:%Y-%m}", {"kg": 0.0, "euro_cents": 0})
        month["kg"] = round(month["kg"] + deal.weight_kg, 2)
        month["euro_cents"] += euro_cents
    return {
        "completed": len(deals),
        "kg_diverted": round(totals["kg"], 2),
        "kg_co2e_avoided": round(totals["co2e"], 2),
        "euro_reclaimed_cents": totals["euro"],
        "donated_count": totals["donated"],
        "by_month": [{"month": month, **values} for month, values in months.items()],
        "factor_source": FACTOR_SOURCE,
    }
