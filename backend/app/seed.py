import argparse
import secrets
import sys
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import ai, auth, payments, signals
from app.bags import bag_times
from app.config import settings
from app.db import Base, SessionLocal, utcnow
from app.deals import add_event
from app.listings import make_drafts
from app.models import (
    Bag,
    BagOrder,
    Business,
    Connection,
    Deal,
    Identity,
    Listing,
    Passkey,
    PushSubscription,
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


NEIGHBOURS = [
    (
        "halyard",
        "Halyard Print Studio",
        "Stoneybatter",
        (53.3553, -6.2868),
        [
            (
                "4 boxes of paper offcuts",
                2,
                {
                    "title": "Card offcuts",
                    "photo_url": "/seed/ph-card.jpg",
                    "category": "office_supplies",
                    "price_cents": 0,
                    "description": "Corrugated card in large flat sheets.",
                },
            )
        ],
        [("flat cardboard boxes for posting prints", "packaging_containers", 50)],
    ),
    (
        "arbour",
        "Arbour Cycles",
        "Stoneybatter",
        (53.3511, -6.2861),
        [
            (
                "15 worn bike tyres",
                3,
                {
                    "title": "Bike tyres",
                    "photo_url": "/seed/ph-tyres.jpg",
                    "weight_kg": 12,
                    "category": "other",
                    "price_cents": 0,
                    "description": "Worn mountain bike tyres, good for planters and crafts.",
                },
            )
        ],
        [],
    ),
    (
        "kirwan",
        "Kirwan Street Florist",
        "Stoneybatter",
        (53.3542, -6.2821),
        [
            (
                "10 florist buckets",
                4,
                {
                    "title": "Florist buckets",
                    "photo_url": "/seed/ph-buckets.jpg",
                    "category": "packaging_containers",
                    "price_cents": 100,
                    "description": "Plastic and metal buckets, rinsed.",
                },
            )
        ],
        [("ribbon or fabric offcuts for wrapping bouquets", "textiles", 0)],
    ),
    (
        "kiln",
        "Kiln Lane Ceramics",
        "Smithfield",
        (53.3469, -6.2803),
        [
            (
                "6 glaze buckets",
                5,
                {
                    "title": "Glaze buckets",
                    "photo_url": "/seed/ph-glaze.jpg",
                    "category": "packaging_containers",
                    "price_cents": 150,
                    "description": "Twenty-litre buckets with dried glaze, to be washed.",
                },
            )
        ],
        [("old newspaper for wrapping pots", "office_supplies", 0)],
    ),
    (
        "bluecoat",
        "Bluecoat Tailoring",
        "Smithfield",
        (53.3498, -6.2759),
        [
            (
                "3 kg wool suiting offcuts",
                1,
                {
                    "title": "Wool suiting offcuts",
                    "photo_url": "/seed/ph-wool.jpg",
                    "category": "textiles",
                    "price_cents": 300,
                    "description": "Navy and grey worsted, pieces up to half a metre.",
                },
            )
        ],
        [],
    ),
    (
        "halfpenny",
        "Halfpenny Framing",
        "Smithfield",
        (53.3481, -6.2751),
        [
            (
                "40 mount board offcuts",
                6,
                {
                    "title": "Mount board offcuts",
                    "photo_url": "/seed/ph-mountboard.jpg",
                    "weight_kg": 4,
                    "category": "office_supplies",
                    "price_cents": 0,
                    "description": "White and cream, mostly A4 or smaller.",
                },
            )
        ],
        [],
    ),
    (
        "crossguns",
        "Cross Guns Hardware",
        "Phibsborough",
        (53.3629, -6.2767),
        [
            (
                "8 crates",
                2,
                {
                    "title": "Wooden crates",
                    "category": "packaging_containers",
                    "price_cents": 150,
                    "description": "Solid wooden crates from deliveries.",
                    "photo_url": "/seed/ph-crates.jpg",
                },
            )
        ],
        [],
    ),
    (
        "royalcanal",
        "Royal Canal Records",
        "Phibsborough",
        (53.3593, -6.2741),
        [
            (
                "30 record mailers",
                3,
                {
                    "title": "Record mailers",
                    "photo_url": "/seed/ph-mailers.jpg",
                    "weight_kg": 4,
                    "category": "packaging_containers",
                    "price_cents": 0,
                    "description": "White cardboard mailers, used once.",
                },
            )
        ],
        [],
    ),
    (
        "glasshouse",
        "Glasshouse Phone Repair",
        "Phibsborough",
        (53.3613, -6.2714),
        [
            (
                "15 phone chargers",
                4,
                {
                    "title": "Phone chargers",
                    "photo_url": "/seed/ph-chargers.jpg",
                    "weight_kg": 1.5,
                    "category": "electronics",
                    "price_cents": 200,
                    "description": "Chargers and cables, tested.",
                },
            )
        ],
        [("broken phones for parts", "electronics", 0)],
    ),
    (
        "clonliffe",
        "Clonliffe Stationers",
        "Drumcondra",
        (53.3677, -6.2574),
        [
            (
                "20 ring binders",
                5,
                {
                    "title": "Ring binders",
                    "photo_url": "/seed/ph-binders.jpg",
                    "category": "office_supplies",
                    "price_cents": 50,
                    "description": "A4 lever arch files, some with old labels.",
                },
            )
        ],
        [],
    ),
    (
        "hollybank",
        "Hollybank Yoga Studio",
        "Drumcondra",
        (53.3716, -6.2541),
        [
            (
                "12 yoga mats",
                7,
                {
                    "title": "Yoga mats",
                    "photo_url": "/seed/ph-mats.jpg",
                    "category": "other",
                    "price_cents": 300,
                    "description": "Worn but clean, from the studio's old set.",
                },
            )
        ],
        [("small glass jars for loose tea", "packaging_containers", 0)],
    ),
    (
        "marrowbone",
        "Marrowbone Sign Co",
        "The Liberties",
        (53.3397, -6.2843),
        [
            (
                "10 vinyl roll ends",
                2,
                {
                    "title": "Vinyl roll ends",
                    "photo_url": "/seed/ph-vinyl.jpg",
                    "category": "other",
                    "price_cents": 0,
                    "description": "Sign vinyl in mixed colours, a metre or two on each roll.",
                },
            )
        ],
        [],
    ),
    (
        "weavers",
        "Weavers Hall Upholstery",
        "The Liberties",
        (53.3389, -6.2791),
        [
            (
                "2 bags of upholstery fabric offcuts",
                3,
                {
                    "title": "Upholstery fabric offcuts",
                    "photo_url": "/seed/ph-upholstery.jpg",
                    "category": "textiles",
                    "price_cents": 0,
                    "description": "Heavy cotton and velvet pieces.",
                },
            )
        ],
        [],
    ),
    (
        "thomascourt",
        "Thomas Court Bakehouse",
        "The Liberties",
        (53.3432, -6.2794),
        [
            (
                "15 jute sacks",
                1,
                {
                    "title": "Jute sacks",
                    "weight_kg": 1.5,
                    "category": "packaging_containers",
                    "price_cents": 0,
                    "description": "Empty jute flour sacks, shaken out.",
                    "photo_url": "/seed/ph-sacks.jpg",
                },
            )
        ],
        [],
    ),
    (
        "ebbtide",
        "Ebbtide Brewing",
        "Ringsend",
        (53.3417, -6.2249),
        [
            (
                "20 malt sacks",
                4,
                {
                    "title": "Malt sacks",
                    "photo_url": "/seed/ph-malt.jpg",
                    "weight_kg": 4,
                    "category": "packaging_containers",
                    "price_cents": 0,
                    "description": "Woven malt sacks, 25 kg size.",
                },
            )
        ],
        [("bottle crates", "packaging_containers", 200)],
    ),
    (
        "thorncastle",
        "Thorncastle Sailmakers",
        "Ringsend",
        (53.3425, -6.2276),
        [
            (
                "5 kg sailcloth offcuts",
                6,
                {
                    "title": "Sailcloth offcuts",
                    "photo_url": "/seed/ph-sailcloth.jpg",
                    "category": "textiles",
                    "price_cents": 500,
                    "description": "Dacron offcuts, good for bags.",
                },
            )
        ],
        [],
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


# Source: https://www.ofcom.org.uk/phones-and-broadband/phone-numbers/numbers-for-drama
def drama_phone(n: int) -> str:
    return f"+44 7700 900{n:03d}"


def add_neighbours(db: Session, password_hash: str) -> None:
    for n, (handle, name, area, (lat, lon), offers, wants) in enumerate(NEIGHBOURS, start=100):
        business = Business(
            id=seeded_id(handle),
            name=name,
            area=area,
            lat=lat,
            lon=lon,
            kind="business",
            email=f"{handle}@greenloop.example",
            phone=drama_phone(n),
            address=ADDRESSES[handle],
            password_hash=password_hash,
            rules=Rules(auto_approve_sales=True, auto_approve_free=True),
        )
        business.created_at = utcnow() - timedelta(days=45)
        db.add(business)
        db.flush()
        for text, category, most in wants:
            db.add(
                Want(business_id=business.id, text=text, category=category, max_price_cents=most)
            )
        for text, days_ago, changes in offers:
            add_listing(db, business, text, "live", days_ago, **changes)


def seed(db: Session) -> bool:
    if db.scalar(select(Business).where(Business.email == "aine@greenloop.example")):
        return False
    password_hash = auth.hash_password(PASSWORD)
    people = {}
    for n, (handle, name, area, (lat, lon), kind, rules, wants, face) in enumerate(BUSINESSES):
        business = Business(
            id=seeded_id(handle),
            name=name,
            area=area,
            lat=lat,
            lon=lon,
            kind=kind,
            email=f"{handle}@greenloop.example",
            phone=drama_phone(n),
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
        for key, value in payments.demo_card(business).items():
            setattr(business, key, value)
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
            business_id=people["aine"].id, provider="square", access_token=signals.SQUARE_STAND_IN
        )
    )
    db.add(Connection(business_id=people["aine"].id, provider="bin", name="Bin 1", access_token=""))
    add_neighbours(db, password_hash)
    db.commit()
    return True


def rows(db: Session, model) -> list[dict]:
    return [
        {column.key: getattr(row, column.key) for column in model.__table__.columns}
        for row in db.scalars(select(model)).all()
    ]


def owner_made(link: dict) -> bool:
    if link["provider"] in ("bin", "system"):
        return link["access_token"] != ""
    return link["provider"] == "assistant" or (
        link["provider"] == "square" and link["access_token"] != signals.SQUARE_STAND_IN
    )


def reset(db: Session, forget_passkeys: bool = False) -> None:
    passkeys = [] if forget_passkeys else rows(db, Passkey)
    phones = rows(db, PushSubscription)
    links = [link for link in rows(db, Connection) if owner_made(link)]
    operators = [
        row for row in rows(db, Business) if row["email"].lower() in settings.operator_emails
    ]
    theirs = {
        model: [
            row for row in rows(db, model) if row["business_id"] in {x["id"] for x in operators}
        ]
        for model in (Rules, Identity)
    }
    payouts = {
        row["id"]: (row["stripe_account_id"], row["payouts_ready"])
        for row in rows(db, Business)
        if row["stripe_account_id"]
    }
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.commit()
    db.expunge_all()
    seed(db)
    back = {row["id"] for row in operators if db.get(Business, row["id"]) is None}
    db.add_all(Business(**row) for row in operators if row["id"] in back)
    db.flush()
    for model, saved in theirs.items():
        db.add_all(model(**row) for row in saved if row["business_id"] in back)
    db.flush()
    db.add_all(Passkey(**row) for row in passkeys if db.get(Business, row["business_id"]))
    db.add_all(PushSubscription(**row) for row in phones if db.get(Business, row["business_id"]))
    kept = [link for link in links if db.get(Business, link["business_id"])]
    for link in kept:
        same = [
            Connection.business_id == link["business_id"],
            Connection.provider == link["provider"],
        ]
        if link["provider"] in ("bin", "system"):
            same.append(Connection.name == link["name"])
        db.execute(delete(Connection).where(*same))
    db.add_all(Connection(**link) for link in kept)
    for business_id, (account, ready) in payouts.items():
        if business := db.get(Business, business_id):
            business.stripe_account_id, business.payouts_ready = account, ready
    db.commit()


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
    if payments.live() and not payments.is_test_key():
        note = " The Stripe key is not a test key, so the demo businesses have no card."
    with SessionLocal() as session:
        if args.reset:
            reset(session, args.forget_passkeys)
            return "Emptied the database and seeded the demo businesses." + note
        made = seed(session)
    return ("Seeded the demo businesses." if made else "Already seeded; nothing changed.") + note


if __name__ == "__main__":
    print(main())
