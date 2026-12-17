import argparse
import sys
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai, auth, payments
from app.config import settings
from app.db import SessionLocal, utcnow
from app.listings import make_drafts
from app.models import (
    Business,
    Connection,
    Listing,
    Rules,
    Want,
)

PASSWORD = "harbour-lantern-demo-42"
FREE = {"auto_approve_free": True}
PEOPLE = {"aine": "Áine", "grower": "Frank", "farm": "Niamh", "workshop": "Seán"}
FOOD = {"aine", "deli", "roastery", "bakery", "corner"}


def standing(handle: str) -> dict:
    nobody_runs_it = handle != "aine"
    return {"auto_approve_sales": nobody_runs_it, "auto_approve_free": nobody_runs_it}


BUSINESSES = [
    (
        "aine",
        "Áine's Café",
        "Stoneybatter",
        (53.3535, -6.2850),
        "business",
        {"auto_list_signals": True, "bin_full_kg": 2, "monthly_budget_cents": 10000},
        [],
        "face-aine.jpg",
    ),
    (
        "grower",
        "Frank's Mushrooms",
        "Drumcondra",
        (53.3700, -6.2560),
        "business",
        FREE,
        [("coffee grounds", "horticulture_organic", 0)],
        "face-frank.jpg",
    ),
    (
        "farm",
        "Niamh's Urban Farm",
        "Ringsend",
        (53.3430, -6.2270),
        "business",
        FREE | {"floor_percent": 100},
        [("mushroom compost", "horticulture_organic", 0)],
        "face-niamh.jpg",
    ),
    (
        "workshop",
        "Seán's Workshop",
        "The Liberties",
        (53.3345, -6.2700),
        "business",
        FREE | {"monthly_budget_cents": 5000},
        [("pallet wood", "raw_materials", 0)],
        "face-sean.jpg",
    ),
    (
        "kitchen",
        "Smithfield Community Kitchen",
        "Smithfield",
        (53.3478, -6.2792),
        "charity",
        {},
        [("surplus bread and pastries", "food_beverage", 0)],
        None,
    ),
    ("deli", "Finch and Marrow Deli", "Smithfield", (53.3492, -6.2735), "business", {}, [], None),
    ("roastery", "Tern Roasters", "Phibsborough", (53.3605, -6.2735), "business", {}, [], None),
    ("bakery", "Oxlip Bakery", "Temple Bar", (53.3444, -6.2640), "business", {}, [], None),
    ("corner", "Sorrel Coffee", "Portobello", (53.3300, -6.2650), "business", {}, [], None),
    (
        "john",
        "John Byrne",
        "Stoneybatter",
        (53.3560, -6.2830),
        "individual",
        {},
        [],
        "face-john.jpg",
    ),
]
ADDRESSES = {
    "aine": "Manor Street, Stoneybatter, Dublin 7",
    "grower": "Drumcondra Road Upper, Drumcondra, Dublin 9",
    "farm": "Thorncastle Street, Ringsend, Dublin 4",
    "workshop": "Clanbrassil Street Lower, The Liberties, Dublin 8",
    "kitchen": "Smithfield Square, Smithfield, Dublin 7",
    "deli": "Mary's Lane, Smithfield, Dublin 7",
    "roastery": "Phibsborough Road, Phibsborough, Dublin 7",
    "bakery": "Fownes Street Upper, Temple Bar, Dublin 2",
    "corner": "Richmond Street South, Portobello, Dublin 2",
    "john": "Manor Street, Dublin 7",
    "halyard": "Prussia Street, Stoneybatter, Dublin 7",
    "arbour": "Arbour Hill, Stoneybatter, Dublin 7",
    "kirwan": "Kirwan Street, Stoneybatter, Dublin 7",
    "kiln": "Bow Street, Smithfield, Dublin 7",
    "bluecoat": "Blackhall Place, Smithfield, Dublin 7",
    "halfpenny": "Queen Street, Smithfield, Dublin 7",
    "crossguns": "Prospect Road, Phibsborough, Dublin 9",
    "royalcanal": "North Circular Road, Phibsborough, Dublin 7",
    "glasshouse": "Connaught Street, Phibsborough, Dublin 7",
    "clonliffe": "Clonliffe Road, Drumcondra, Dublin 3",
    "hollybank": "Hollybank Road, Drumcondra, Dublin 9",
    "marrowbone": "Marrowbone Lane, The Liberties, Dublin 8",
    "weavers": "Weavers Square, The Liberties, Dublin 8",
    "thomascourt": "Thomas Court, The Liberties, Dublin 8",
    "ebbtide": "Bridge Street, Ringsend, Dublin 4",
    "thorncastle": "Thorncastle Street, Ringsend, Dublin 4",
}
CLOSES = {"aine": "18:00"}
ROUNDS = {"aine": ("4", "15:00"), "farm": ("5", "10:00"), "workshop": ("2", "14:00")}
LIVE = [
    (
        "workshop",
        "8 serving boards (seconds)",
        1,
        {
            "price_cents": 1000,
            "weight_kg": 16,
            "condition": "Imperfect",
            "source": "photo",
            "description": "Oak and ash offcuts.",
            "photo_url": "/seed/ph-boards.jpg",
        },
    ),
    (
        "workshop",
        "2 crates",
        3,
        {
            "title": "Timber offcuts",
            "unit": "crates",
            "price_cents": 400,
            "condition": "By-product",
            "description": "Short oak and ash offcuts, planed on two sides.",
            "photo_url": "/seed/ph-offcuts.jpg",
        },
    ),
    (
        "deli",
        "30 glass jars",
        2,
        {"quantity": 30, "unit": "pieces", "price_cents": 0, "photo_url": "/seed/ph-jars.jpg"},
    ),
]


def seeded_id(handle: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{handle}.greenloop.example"))


def add_listing(
    db: Session, seller: Business, text: str, status: str, days_ago: float, **changes
) -> Listing:
    listing = make_drafts(db, seller, ai.simulated_draft("", text)[:1], "text", ai.SIMULATED)[0]
    for key, value in changes.items():
        setattr(listing, key, value)
    listing.status = status
    listing.created_at = listing.published_at = utcnow() - timedelta(days=days_ago)
    return listing


def seed(db: Session) -> bool:
    if db.scalar(select(Business).where(Business.email == "aine@greenloop.example")):
        return False
    password_hash = auth.hash_password(PASSWORD)
    people = {}
    for handle, name, area, (lat, lon), kind, rules, wants, face in BUSINESSES:
        business = Business(
            id=seeded_id(handle),
            name=name,
            area=area,
            lat=lat,
            lon=lon,
            kind=kind,
            email=f"{handle}@greenloop.example",
            password_hash=password_hash,
            rules=Rules(**(standing(handle) | rules)),
            person_name=PEOPLE.get(handle, ""),
            sells_food=handle in FOOD,
            face_url=f"/seed/{face}" if face else None,
            address=ADDRESSES.get(handle),
            closes_at=CLOSES.get(handle),
        )
        if handle in ROUNDS:
            business.collect_days, business.collect_at = ROUNDS[handle]
        business.created_at = utcnow() - timedelta(days=60)
        db.add(business)
        db.flush()
        for text, category, most in wants:
            db.add(
                Want(business_id=business.id, text=text, category=category, max_price_cents=most)
            )
        people[handle] = business
    for handle, text, days_ago, changes in LIVE:
        add_listing(db, people[handle], text, "live", days_ago, **changes)
    db.add(
        Connection(
            business_id=people["aine"].id, provider="square", access_token="simulated-square-token"
        )
    )
    db.add(Connection(business_id=people["aine"].id, provider="bin", name="Bin 1", access_token=""))
    db.commit()
    return True


def main(argv: list[str] | None = None) -> str:
    parser = argparse.ArgumentParser(description="Seed the demo businesses.")
    parser.add_argument("--reset", action="store_true", help="empty the database first")
    parser.add_argument(
        "--forget-passkeys", action="store_true", help="with --reset, remove the saved passkeys too"
    )
    args = parser.parse_args(argv)
    if args.reset and settings.env == "production" and not settings.demo_mode:
        sys.exit("Refusing to reset a production database unless DEMO_MODE=true.")
    note = ""
    if payments.live():
        note = " The Stripe key is not a test key, so the demo businesses have no card."
    with SessionLocal() as session:
        if args.reset:
            return "Emptied the database and seeded the demo businesses." + note
        made = seed(session)
    return ("Seeded the demo businesses." if made else "Already seeded; nothing changed.") + note


if __name__ == "__main__":
    print(main())
