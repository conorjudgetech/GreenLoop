from fastapi import APIRouter, Depends, Header
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import auth, seed, signals
from app.config import settings
from app.db import get_db, require, utcnow
from app.models import Business

router = APIRouter()


# See also: https://fastapi.tiangolo.com/tutorial/header-params/#declare-header-parameters
@router.post("/demo/reset")
def reset(
    forget_passkeys: bool = False, x_reset_key: str = Header(""), db: Session = Depends(get_db)
):
    require(settings.demo_mode and bool(settings.reset_key), 404, "not_found", "Not Found")
    require(
        auth.same_key(x_reset_key, settings.reset_key),
        401,
        "bad_reset_key",
        "That key is not recognised.",
    )
    seed.reset(db, forget_passkeys)
    signals.wait_for_tomorrow(db, utcnow())
    cards = select(func.count(Business.id)).where(Business.card_last4.is_not(None))
    return {"status": "reset", "cards": db.scalar(cards)}
