from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import current_business
from app.db import as_dict, get_session
from app.models import Business

router = APIRouter()


class RulesIn(BaseModel):
    agent_on: bool = False
    floor_percent: int = Field(90, ge=50, le=100)
    monthly_budget_cents: int = Field(0, ge=0, le=10_000_000)
    max_distance_km: int = Field(5, ge=1, le=50)
    charities_first_for_food: bool = True


def rules_out(business: Business) -> dict:
    out = as_dict(business.rules)
    del out["business_id"]
    return out


@router.get("/rules")
def get_rules(business: Annotated[Business, Depends(current_business)]):
    return rules_out(business)


@router.put("/rules")
def put_rules(
    body: RulesIn,
    business: Annotated[Business, Depends(current_business)],
    session: Annotated[Session, Depends(get_session)],
):
    for key, value in body.model_dump().items():
        setattr(business.rules, key, value)
    session.commit()
    return rules_out(business)
