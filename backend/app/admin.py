import re
from datetime import timedelta

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select, union
from sqlalchemy.orm import Session

from app.auth import current_business
from app.config import settings
from app.db import get_db, require, utcnow
from app.models import Business, Deal, DealEvent, Listing, Mail, ModelCall, PageView, Want

router = APIRouter()

PRICES = {"gpt-4.1-mini": (0.40, 1.60), "gemini-3.8-flash": (0.75, 3.75)}
CALLS = {
    "Items": "Read words",
    "Items photo": "Read a photo",
    "Said": "Sort a message",
    "Reply": "Answer a question",
    "Wanted": "Read a request",
    "PriceRange": "Price an item",
    "Fits": "Match",
    "Move": "Agent move",
}
IDS = re.compile(r"/(?:[0-9a-f]{8}-[0-9a-f-]{27}|\d+|[\w-]{20,})(?=/|$)")
DAYS = 30
OUTBOX = 10


def is_operator(business: Business) -> bool:
    return business.email.lower() in settings.operator_emails


def operator(business: Business = Depends(current_business)) -> Business:
    require(is_operator(business), 403, "not_operator", "This page is for GreenLoop's operators.")
    return business


class Seen(BaseModel):
    path: str = Field(min_length=1, max_length=200)


@router.post("/seen", status_code=204)
def seen(body: Seen, db: Session = Depends(get_db)):
    db.add(PageView(path=IDS.sub("/:id", body.path.split("?")[0])[:80]))
    db.commit()
    return Response(status_code=204)


def per_day(db: Session, column, since) -> list[dict]:
    day = func.date(column)
    rows = db.execute(select(day, func.count()).where(column >= since).group_by(day).order_by(day))
    return [{"day": str(at), "count": count} for at, count in rows]


def cost(model: str, read: int, wrote: int) -> float:
    per_read, per_write = PRICES.get(model, (0.0, 0.0))
    return round((read * per_read + wrote * per_write) / 1_000_000, 4)


def model_rows(db: Session, since) -> list[dict]:
    query = (
        select(
            ModelCall.kind,
            ModelCall.model,
            func.count(),
            func.sum(case((ModelCall.ok.is_(False), 1), else_=0)),
            func.sum(ModelCall.input_tokens),
            func.sum(ModelCall.output_tokens),
            func.avg(ModelCall.ms),
        )
        .where(ModelCall.created_at >= since)
        .group_by(ModelCall.kind, ModelCall.model)
        .order_by(func.count().desc(), ModelCall.kind)
    )
    return [
        {
            "call": CALLS.get(kind, kind),
            "model": model,
            "calls": calls,
            "failed": int(failed or 0),
            "input_tokens": int(read or 0),
            "output_tokens": int(wrote or 0),
            "ms": round(ms or 0),
            "usd": cost(model, int(read or 0), int(wrote or 0)),
        }
        for kind, model, calls, failed, read, wrote, ms in db.execute(query)
    ]


def mail_out(mail: Mail) -> dict:
    keys = ("id", "email", "subject", "text", "status", "reason")
    return {key: getattr(mail, key) for key in keys} | {"at": mail.created_at.isoformat()}


@router.get("/admin")
def overview(_: Business = Depends(operator), db: Session = Depends(get_db)):
    now = utcnow()
    since, week = now - timedelta(days=DAYS), now - timedelta(days=7)
    live = Business.deleted_at.is_(None)
    kinds = dict(
        db.execute(select(Business.kind, func.count()).where(live).group_by(Business.kind))
        .tuples()
        .all()
    )
    acted = union(
        select(Listing.seller_id).where(Listing.created_at >= week),
        select(Want.business_id).where(Want.created_at >= week),
        select(Deal.buyer_id).where(Deal.created_at >= week),
        select(Deal.seller_id).where(Deal.created_at >= week),
    )
    statuses = dict(
        db.execute(select(Deal.status, func.count()).group_by(Deal.status)).tuples().all()
    )
    agreed = select(DealEvent.deal_id).where(DealEvent.kind == "accepted")
    by_agents = (
        db.scalar(
            select(func.count()).select_from(Deal).where(Deal.mode == "agent", Deal.id.in_(agreed))
        )
        or 0
    )
    moves = (
        db.scalar(
            select(func.count())
            .select_from(DealEvent)
            .where(
                DealEvent.kind.in_(("offer", "counter", "accepted")),
                DealEvent.deal_id.in_(agreed),
            )
        )
        or 0
    )
    calls = model_rows(db, since)
    newest_mail = select(Mail).order_by(Mail.created_at.desc()).limit(OUTBOX)
    pages = db.execute(
        select(PageView.path, func.count())
        .where(PageView.created_at >= since)
        .group_by(PageView.path)
        .order_by(func.count().desc())
        .limit(12)
    )
    return {
        "days": DAYS,
        "accounts": {
            "businesses": kinds.get("business", 0),
            "organisations": kinds.get("charity", 0),
            "individuals": kinds.get("individual", 0),
            "active_this_week": len(db.execute(acted).all()),
            "signups": per_day(db, Business.created_at, since),
        },
        "market": {
            "listings_live": db.scalar(
                select(func.count()).select_from(Listing).where(Listing.status == "live")
            ),
            "requests_open": db.scalar(
                select(func.count()).select_from(Want).where(Want.met_at.is_(None))
            ),
            "deals": statuses,
            "kg_kept": round(
                db.scalar(select(func.sum(Deal.weight_kg)).where(Deal.status == "completed")) or 0,
                1,
            ),
        },
        "agents": {
            "deals": by_agents,
            "moves_per_deal": round(moves / by_agents, 1) if by_agents else 0,
            "blocked": db.scalar(
                select(func.count()).select_from(DealEvent).where(DealEvent.kind == "blocked")
            ),
        },
        "models": calls,
        "model_usd": round(sum(row["usd"] for row in calls), 4),
        "pages": [{"path": path, "views": views} for path, views in pages],
        "views": per_day(db, PageView.created_at, since),
        "outbox": [mail_out(mail) for mail in db.scalars(newest_mail)],
    }
