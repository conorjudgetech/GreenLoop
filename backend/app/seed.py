import argparse
import secrets
import sys
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai, auth, payments
from app.bags import bag_times
from app.config import settings
from app.db import SessionLocal, utcnow
from app.deals import add_event
from app.listings import make_drafts
from app.models import (
    Bag,
    BagOrder,
    Business,
    Connection,
    Deal,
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
DONE = [
    *[
        ("aine", "grower", "2 kg spent coffee grounds", 0, 2 + 7 * week, "/seed/ph-grounds.jpg")
        for week in range(9)
    ],
    ("aine", "deli", "30 glass jars", 0, 19, "/seed/ph-jars.jpg"),
    ("grower", "farm", "40 kg spent mushroom compost", 0, 20, "/seed/ph-compost.jpg"),
]
BAGS_SOLD = [3, 10, 17]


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


def past_deal(
    db: Session,
    listing: Listing,
    buyer: Business,
    price: int,
    days_ago: float,
    status: str,
    mode: str = "manual",
) -> Deal:
    at = utcnow() - timedelta(days=days_ago)
    deal = Deal(
        listing_id=listing.id,
        seller_id=listing.seller_id,
        buyer_id=buyer.id,
        mode=mode,
        quantity=listing.quantity,
        price_cents=price,
        weight_kg=listing.weight_kg,
        status=status,
        created_at=at,
        seller_approved_at=at,
        buyer_approved_at=at,
        payment_ref="sim_seed" if price else None,
        pass_code="4821",
        pickup_at=(at + timedelta(days=1)).astimezone(ai.DUBLIN).replace(hour=11, minute=0),
    )
    db.add(deal)
    db.flush()
    what = f"{listing.title.lower()} {'for free' if price == 0 else 'for ' + ai.euro(price)}"
    move = {"price_cents": price, "quantity": listing.quantity, "pickup_at": None, "message": ""}
    talked = [
        ("buyer_agent", "offer", f"Asked for {what}.", {"action": "offer", **move}),
        ("seller_agent", "accepted", f"Accepted {what}.", {"action": "accept", **move}),
        ("buyer", "approved", f"Approved by {buyer.name}.", {}),
    ]
    reserved = [("buyer", "approved", f"Reserved {what}.", {})]
    steps = [
        *(talked if mode == "agent" else reserved),
        ("seller", "approved", f"Approved by {listing.seller.name}.", {}),
    ]
    if price:
        steps.append(("system", "paid", f"{ai.euro(price)} held on the buyer's card.", {}))
    if status == "completed":
        deal.completed_at = at + timedelta(days=1)
        steps.append(("seller", "handed_over", "Handed over and scanned.", {}))
    for minutes, (actor, kind, text, data) in enumerate(steps):
        event = add_event(db, deal, actor, kind, text, **data)
        event.at = at + timedelta(minutes=minutes * 20)
    return deal


def add_bag(db: Session, cafe: Business, now: datetime | None = None, days_ago: int = 0) -> Bag:
    start, end = bag_times(now, days_ago)
    bag = Bag(
        business_id=cafe.id,
        title="Croissant bag",
        price_cents=200,
        worth_cents=600,
        quantity=4,
        collect_from=start,
        collect_to=end,
        photo_url="/seed/ph-croissants.jpg",
    )
    db.add(bag)
    return bag


def sold_bag(db: Session, cafe: Business, days_ago: int) -> None:
    bag = add_bag(db, cafe, days_ago=days_ago)
    bag.status = "closed"
    bag.created_at = bag.collect_from - timedelta(hours=1)
    db.flush()
    for n in range(bag.quantity):
        paid = bag.collect_from - timedelta(minutes=50 - n * 10)
        db.add(
            BagOrder(
                bag_id=bag.id,
                email=f"neighbour{n + 1}@example.ie",
                code=f"{n + 1:04d}",
                status="collected",
                payment_ref="sim_seed",
                token=secrets.token_urlsafe(24),
                created_at=paid,
                paid_at=paid,
                collected_at=bag.collect_from + timedelta(minutes=5 + n * 5),
            )
        )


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
    for seller, buyer, text, each, days_ago, photo in DONE:
        listing = add_listing(db, people[seller], text, "closed", days_ago, photo_url=photo)
        past_deal(
            db, listing, people[buyer], each * listing.quantity, days_ago, "completed", mode="agent"
        )
    for days_ago in BAGS_SOLD:
        sold_bag(db, people["aine"], days_ago)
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
