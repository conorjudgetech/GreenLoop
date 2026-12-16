from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import bags
from app.auth import current_business
from app.db import as_dict, get_db, utcnow
from app.deals import deal_out, expire_old
from app.models import (
    Bag,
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


BAG_KG = 0.2
PUBLIC = "The public"


# See also: https://docs.python.org/3/library/datetime.html#datetime.datetime.replace
def period_start(period: str, now: datetime) -> datetime | None:
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "year":
        return now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return None


def deal_row(deal: Deal, business: Business) -> dict:
    sold = deal.seller_id == business.id
    other = deal.buyer if sold else deal.seller
    role = "bought" if not sold else "sold" if deal.price_cents else "given"
    return {
        "id": deal.id,
        "at": deal.completed_at,
        "item": deal.listing.title,
        "quantity": deal.quantity,
        "unit": deal.listing.unit,
        "partner": other.name,
        "role": role,
        "price_cents": deal.price_cents,
        "kg": deal.weight_kg,
        "category": deal.listing.category,
        "earned": deal.price_cents if sold else 0,
        "other": other,
        "photo_url": deal.listing.photo_url,
    }


def bag_row(bag: Bag, orders: list[BagOrder]) -> dict:
    count = len(orders)
    return {
        "id": bag.id,
        "at": max(order.collected_at for order in orders),
        "item": bag.title,
        "quantity": count,
        "unit": "bags",
        "partner": PUBLIC,
        "role": "sold",
        "price_cents": bag.price_cents * count,
        "kg": round(BAG_KG * count, 2),
        "category": "food_beverage",
        "earned": bag.price_cents * count,
        "other": None,
        "photo_url": bag.photo_url,
    }


def activity_rows(db: Session, business: Business, since: datetime | None) -> list[dict]:
    query = select(Deal).where(
        or_(Deal.seller_id == business.id, Deal.buyer_id == business.id),
        Deal.status == "completed",
    )
    if since:
        query = query.where(Deal.completed_at >= since)
    rows = [deal_row(deal, business) for deal in db.scalars(query)]
    collected = (
        select(BagOrder)
        .join(BagOrder.bag)
        .where(Bag.business_id == business.id, BagOrder.status == "collected")
    )
    if since:
        collected = collected.where(BagOrder.collected_at >= since)
    by_bag: dict[str, list[BagOrder]] = {}
    for order in db.scalars(collected):
        by_bag.setdefault(order.bag_id, []).append(order)
    rows += [bag_row(db.get(Bag, bag_id), orders) for bag_id, orders in by_bag.items()]
    rows.sort(key=lambda row: row["at"])
    return rows


def partners_of(rows: list[dict]) -> list[dict]:
    found: dict[str, dict] = {}
    for row in rows:
        other = row["other"]
        partner = found.setdefault(
            row["partner"],
            {
                "name": row["partner"],
                "kind": other.kind if other else "public",
                "face_url": None,
                "area": other.area if other else "",
                "count": 0,
                "kg": 0.0,
                "items": [],
            },
        )
        partner["count"] += 1
        partner["kg"] = round(partner["kg"] + row["kg"], 2)
        if row["item"] not in partner["items"]:
            partner["items"].append(row["item"])
    return sorted(found.values(), key=lambda partner: -partner["kg"])


def by_item_of(rows: list[dict]) -> list[dict]:
    items: dict[str, dict] = {}
    for row in rows:
        item = items.setdefault(
            row["item"], {"item": row["item"], "kg": 0.0, "photo_url": row["photo_url"]}
        )
        item["kg"] = round(item["kg"] + row["kg"], 2)
    return sorted(items.values(), key=lambda item: -item["kg"])


@router.get("/impact")
def impact(
    period: Literal["month", "year", "all"] = "all",
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    rows = activity_rows(db, business, period_start(period, utcnow()))
    months: dict[str, dict] = {}
    totals = {"kg": 0.0, "co2e": 0.0, "euro": 0, "donated": 0}
    for row in rows:
        totals["kg"] += row["kg"]
        totals["co2e"] += row["kg"] * co2e_per_kg(row["category"])
        totals["euro"] += row["earned"]
        totals["donated"] += int(row["role"] == "given")
        month = months.setdefault(f"{row['at']:%Y-%m}", {"kg": 0.0, "euro_cents": 0})
        month["kg"] = round(month["kg"] + row["kg"], 2)
        month["euro_cents"] += row["earned"]
    hidden = ("category", "earned", "other", "photo_url")
    history = [
        {
            **{k: v for k, v in row.items() if k not in hidden},
            "at": row["at"].isoformat(),
            "photo_url": row["photo_url"],
        }
        for row in reversed(rows)
    ]
    return {
        "period": period,
        "completed": len(rows),
        "kg_diverted": round(totals["kg"], 2),
        "kg_co2e_avoided": round(totals["co2e"], 2),
        "euro_reclaimed_cents": totals["euro"],
        "donated_count": totals["donated"],
        "by_month": [{"month": month, **values} for month, values in months.items()],
        "by_item": by_item_of(rows),
        "partners": partners_of(rows),
        "history": history,
        "factor_source": FACTOR_SOURCE,
    }
