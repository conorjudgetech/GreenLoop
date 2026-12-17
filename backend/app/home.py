import csv
import io
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import bags, signals
from app.ai import DUBLIN
from app.auth import current_business
from app.db import get_db, utcnow
from app.deals import amount, deal_out, expire_old, next_step, ready_for_handover
from app.models import (
    OPEN_DEAL,
    Bag,
    BagOrder,
    Business,
    Deal,
    Listing,
    Signal,
    Want,
    apart_km,
    km_between,
    place_of,
)

router = APIRouter()
LATELY = timedelta(days=1)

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


def co2e_of(row: dict) -> float:
    return row["kg"] * co2e_per_kg(row["category"])


# Source: https://en.wikipedia.org/wiki/Nearest_neighbour_algorithm
def round_of(start: tuple[float, float], stops: list[dict]) -> tuple[list[dict], float]:
    here, left, ordered, km = start, list(stops), [], 0.0
    while left:
        nearest = min(left, key=lambda stop: km_between(here, (stop["lat"], stop["lon"])))
        left.remove(nearest)
        km += km_between(here, (nearest["lat"], nearest["lon"]))
        here = (nearest["lat"], nearest["lon"])
        ordered.append(nearest)
    if ordered:
        km += km_between(here, start)
    return ordered, round(km, 1)


def collections_for(business: Business, deals: list[Deal]) -> list[dict]:
    ready = [deal for deal in deals if deal.pickup_at and ready_for_handover(deal)]
    recent = utcnow() - timedelta(days=1)
    days: dict[str, dict] = {}
    for deal in sorted(ready, key=lambda deal: deal.pickup_at):
        collecting = deal.buyer_id == business.id
        other = deal.seller if collecting else deal.buyer
        lat, lon = place_of(other)
        date = deal.pickup_at.astimezone(DUBLIN).date().isoformat()
        day = days.setdefault(date, {"collect": [], "hand_over": []})
        day["collect" if collecting else "hand_over"].append(
            {
                "deal_id": deal.id,
                "title": amount(deal.quantity, deal.listing),
                "name": other.name,
                "other_id": other.id,
                "area": other.area,
                "lat": lat,
                "lon": lon,
                "weight_kg": deal.weight_kg,
                "price_cents": deal.price_cents,
                "pickup_at": deal.pickup_at.isoformat(),
                "new": deal.created_at > recent,
            }
        )
    out = []
    for date, day in days.items():
        stops, km = round_of(place_of(business), day["collect"])
        kg = round(sum(stop["weight_kg"] for stop in stops), 1)
        out.append(
            {"day": date, "collect": stops, "km": km, "kg": kg, "hand_over": day["hand_over"]}
        )
    return out


@router.get("/today")
def today(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    expire_old(db)
    query = select(Deal).where(or_(Deal.seller_id == business.id, Deal.buyer_id == business.id))
    deals = list(db.scalars(query.order_by(Deal.created_at.desc())))
    cards = [deal_out(deal, business) for deal in deals]
    found = select(Signal).where(Signal.business_id == business.id, Signal.status == "new")
    mine = select(BagOrder).where(
        BagOrder.business_id == business.id, BagOrder.status.in_(("paid", "collected"))
    )
    moving = [
        progress_row(deal, business)
        for deal, card in zip(deals, cards, strict=True)
        if not card["needs_you"]
        and deal.status in OPEN_DEAL
        and not (deal.pickup_at and ready_for_handover(deal))
    ]
    return {
        "orders": [
            bags.order_out(db, order)
            for order in db.scalars(mine.order_by(BagOrder.created_at.desc()))
        ],
        "needs_you": [card for card in cards if card["needs_you"]],
        "in_progress": moving,
        "collections": collections_for(business, deals),
        "listings": listing_rows(db, business, deals),
        "requests": request_rows(db, business, deals),
        "suggestions": [
            signals.suggestion_out(db, s)
            for s in db.scalars(found.order_by(Signal.created_at.desc()))
        ],
        "start": start_for(db, business, deals),
    }


def progress_row(deal: Deal, business: Business) -> dict:
    selling = deal.seller_id == business.id
    other = deal.buyer if selling else deal.seller
    if deal.status == "agreed":
        step, waiting = 3, f"Waiting for {other.name}"
    elif deal.status == "approved" and deal.price_cents:
        step, waiting = 4, "Waiting for payment"
    else:
        step, waiting = 4, "Collection to agree"
    return {
        "deal_id": deal.id,
        "title": amount(deal.quantity, deal.listing),
        "other": other.name,
        "other_id": other.id,
        "selling": selling,
        "step": step,
        "waiting": waiting,
        "price_cents": deal.price_cents,
        "photo_url": deal.listing.photo_url,
    }


def listing_rows(db: Session, business: Business, deals: list[Deal]) -> list[dict]:
    talked_about = {deal.listing_id for deal in deals}
    mine = select(Listing).where(
        Listing.seller_id == business.id, Listing.status.in_(("live", "agreed"))
    )
    rows = []
    for listing in db.scalars(mine.order_by(Listing.published_at.desc())):
        if listing.status == "agreed":
            step, status = 3, "Agreed"
        elif listing.id in talked_about:
            step, status = 2, "Matched"
        else:
            step, status = 1, "Listed"
        rows.append(
            {
                "listing_id": listing.id,
                "title": listing.title,
                "quantity": listing.quantity,
                "unit": listing.unit,
                "price_cents": listing.price_cents,
                "photo_url": listing.photo_url,
                "category": listing.category,
                "step": step,
                "status": status,
                "at": (listing.published_at or listing.created_at).isoformat(),
            }
        )
    return rows


def request_rows(db: Session, business: Business, deals: list[Deal]) -> list[dict]:
    open_ones = select(Want).where(Want.business_id == business.id, Want.met_at.is_(None))
    matched = {deal.want_id for deal in deals if deal.status in OPEN_DEAL}
    return [
        {
            "want_id": want.id,
            "text": want.text,
            "category": want.category,
            "quantity": want.quantity,
            "max_price_cents": want.max_price_cents,
            "matched": want.id in matched,
            "at": want.created_at.isoformat(),
        }
        for want in db.scalars(open_ones.order_by(Want.created_at.desc()))
    ]


def start_for(db: Session, business: Business, deals: list[Deal]) -> dict:
    listed = (
        select(func.count())
        .select_from(Listing)
        .where(Listing.seller_id == business.id, Listing.published_at.is_not(None))
    )
    asked = select(func.count()).select_from(Want).where(Want.business_id == business.id)
    return {
        "show": not any(deal.status == "completed" for deal in deals),
        "listed": db.scalar(listed) > 0,
        "asked": db.scalar(asked) > 0,
    }


@router.get("/loop")
def loop(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    def point(b: Business) -> dict:
        lat, lon = place_of(b)
        return {"lat": lat, "lon": lon}

    mine = or_(Deal.seller_id == business.id, Deal.buyer_id == business.id)
    query = select(Deal).where(mine, Deal.status.in_((*OPEN_DEAL, "completed")))
    links: dict[str, dict] = {}
    for deal in db.scalars(query.order_by(Deal.created_at)):
        selling = deal.seller_id == business.id
        other = deal.buyer if selling else deal.seller
        link = links.setdefault(
            other.id,
            {
                "id": other.id,
                "name": other.name,
                "area": other.area,
                **point(other),
                "face_url": other.face_url,
                "distance_km": apart_km(business, other),
                "handovers": 0,
                "gives": [],
                "gets": [],
                "open": [],
                "done": [],
            },
        )
        side = link["gives" if selling else "gets"]
        if deal.listing.title not in side:
            side.append(deal.listing.title)
        way = "gives" if selling else "gets"
        if deal.status == "completed":
            link["handovers"] += 1
            lately = deal.completed_at > utcnow() - LATELY
            link["recent"] = link.get("recent") or lately
            if lately and way not in link["done"]:
                link["done"].append(way)
        else:
            link["open"].append(
                {
                    "deal_id": deal.id,
                    "title": deal.listing.title,
                    "status": deal.status,
                    "needs_you": next_step(deal, business) in ("approve", "pay"),
                    "way": way,
                    "step": 3 if deal.status == "agreed" else 4,
                }
            )
    links = {key: link for key, link in links.items() if link["open"] or link.pop("recent", False)}
    for link in links.values():
        link.pop("recent", None)
    others = select(Business).where(
        Business.id != business.id, Business.deleted_at.is_(None), Business.kind != "individual"
    )
    reach = business.rules.max_distance_km
    nearby = [
        point(b) for b in db.scalars(others) if b.id not in links and apart_km(business, b) <= reach
    ]
    me = {
        "id": business.id,
        "name": business.name,
        "area": business.area,
        **point(business),
        "face_url": business.face_url,
    }
    return {"me": me, "links": list(links.values()), "nearby": nearby}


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
    if sold:
        role = "sold" if deal.price_cents else "given"
    else:
        role = "bought" if deal.price_cents else "received"
    return {
        "id": deal.id,
        "at": deal.completed_at,
        "item": deal.listing.title,
        "quantity": deal.quantity,
        "unit": deal.listing.unit,
        "partner": other.name,
        "partner_id": other.id,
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
        "partner_id": None,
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
                "id": row["partner_id"],
                "name": row["partner"],
                "kind": other.kind if other else "public",
                "face_url": other.face_url if other else None,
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
        totals["co2e"] += co2e_of(row)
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


CATEGORY_NAMES = {
    "food_beverage": "Food and drink",
    "packaging_containers": "Packaging",
    "furniture_equipment": "Furniture and equipment",
    "textiles": "Textiles",
    "raw_materials": "Raw materials",
    "horticulture_organic": "Plants and organic",
    "office_supplies": "Office supplies",
    "electronics": "Electronics",
    "other": "Other",
}
EXPORT_HEADER = (
    "Date",
    "Item",
    "Category",
    "Quantity",
    "Unit",
    "Weight (kg)",
    "Partner",
    "Role",
    "Price (EUR)",
    "CO2e avoided (kg)",
)
# Source: https://owasp.org/www-community/attacks/CSV_Injection#excel-resistant-mitigation
FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")


def as_text(value: str) -> str:
    return f"\t{value}" if value.startswith(FORMULA_START) else value


def export_row(row: dict) -> list:
    return [
        row["at"].astimezone(DUBLIN).date().isoformat(),
        as_text(row["item"]),
        CATEGORY_NAMES.get(row["category"], "Other"),
        row["quantity"],
        as_text(row["unit"]),
        row["kg"],
        as_text(row["partner"]),
        row["role"],
        f"{row['price_cents'] / 100:.2f}",
        round(co2e_of(row), 2),
    ]


def export_name(period: str, now: datetime) -> str:
    named = {"month": f"{now:%Y-%m}", "year": f"{now:%Y}"}.get(period, "all")
    return f"greenloop-activity-{named}.csv"


@router.get("/impact/export")
def export(
    period: Literal["month", "year", "all"] = "all",
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    now = utcnow()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(EXPORT_HEADER)
    writer.writerows(
        export_row(row) for row in activity_rows(db, business, period_start(period, now))
    )
    # Source: https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Disposition#as_a_response_header_for_the_main_body
    named = f'attachment; filename="{export_name(period, now)}"'
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": named})
