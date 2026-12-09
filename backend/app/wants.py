from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_business
from app.db import as_dict, get_session
from app.errors import get_or_404, require
from app.models import Business, Category, Want

router = APIRouter()


class NewWant(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    category: Category
    max_price_cents: int = Field(0, ge=0, le=10_000_000)


@router.get("/wants")
def list_wants(
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    query = select(Want).where(Want.business_id == business.id)
    return [as_dict(want) for want in session.scalars(query.order_by(Want.created_at.desc()))]


@router.post("/wants", status_code=201)
def add_want(
    body: NewWant,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    want = Want(business_id=business.id, **body.model_dump())
    session.add(want)
    session.commit()
    return as_dict(want)


@router.delete("/wants/{want_id}", status_code=204)
def delete_want(
    want_id: str,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    want = get_or_404(session, Want, want_id, "That want")
    require(want.business_id == business.id, 403, "not_yours", "That want is not yours.")
    session.delete(want)
    session.commit()
    return Response(status_code=204)
