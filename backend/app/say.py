from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import ai
from app.auth import current_business
from app.db import get_db, require
from app.listings import listing_out, make_drafts
from app.models import Business, Listing

router = APIRouter()


class Sentence(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


def read_words(
    db: Session, business: Business, text: str, source: str, origin_name: str = "", kind: str = ""
) -> tuple[ai.Wanted | None, list[Listing]]:
    kind = kind or ai.said(text)
    if kind == "request":
        wanted, _ = ai.want_from(text)
        return wanted, []
    items, model = ai.draft(text, None)
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    return None, make_drafts(db, business, items, source, model, said=text, origin_name=origin_name)


@router.post("/say")
def say(
    body: Sentence,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    text = body.text.strip()
    if ai.said(text) == "request":
        wanted, _ = ai.want_from(text)
        return {"kind": "request", "request": wanted.model_dump()}
    items, model = ai.draft(text, None)
    require(bool(items), 422, "nothing_spotted", "Nothing to list was found. Try a few words.")
    drafts = make_drafts(db, business, items, "text", model, said=text)
    return {"kind": "listing", "drafts": [listing_out(draft) for draft in drafts]}
