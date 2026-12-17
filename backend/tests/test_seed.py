from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import ai
from app.config import settings
from app.models import (
    AREAS,
    Bag,
    Business,
    Deal,
    Listing,
    Want,
    km_between,
)
from app.seed import NEIGHBOURS, PASSWORD, add_bag, main, seed
from tests.conftest import JPEG


def login(client, handle):
    body = {"email": f"{handle}@greenloop.example", "password": PASSWORD}
    return {"Authorization": f"Bearer {client.post('/api/auth/login', json=body).json()['token']}"}


@pytest.fixture
def people(client, db):
    assert seed(db) is True
    return {handle: login(client, handle) for handle in ("aine", "grower", "farm", "workshop")}


def today(client, headers):
    return client.get("/api/today", headers=headers).json()


def summary(deal):
    return deal["other"]["name"], deal["price_cents"], deal["status"]


def test_seeding_twice_changes_nothing(db, people):
    listings = db.scalar(select(func.count(Listing.id)))
    assert seed(db) is False
    assert db.scalar(select(func.count(Listing.id))) == listings
    assert db.scalar(select(func.count(Business.id))) == 26


def test_the_four_owners_have_their_faces(client, people):
    faces = {who: client.get("/api/me", headers=people[who]).json()["face_url"] for who in people}
    assert faces == {
        "aine": "/seed/face-aine.jpg",
        "grower": "/seed/face-frank.jpg",
        "farm": "/seed/face-niamh.jpg",
        "workshop": "/seed/face-sean.jpg",
    }


def test_browse_shows_what_the_others_have(client, people):
    found = client.get("/api/listings", headers=people["aine"]).json()
    titles = {x["title"] for x in found}
    assert {
        "Serving boards",
        "Timber offcuts",
        "Glass jars",
        "Jute sacks",
        "Wooden crates",
    } <= titles
    assert len(found) == 19
    boards = next(x for x in found if x["title"] == "Serving boards")
    assert (boards["quantity"], boards["price_cents"], boards["distance_km"]) == (8, 1000, 2.3)
    assert boards["seller"]["name"] == "Seán's Workshop"
    assert boards["seller"]["face_url"] == "/seed/face-sean.jpg"
    assert boards["origin"] == {"kind": "photo", "name": ""}
    prices = {x["title"]: (x["seller"]["name"], x["distance_km"], x["price_cents"]) for x in found}
    assert prices["Glass jars"] == ("Finch and Marrow Deli", 0.9, 0)
    assert prices["Jute sacks"] == ("Thomas Court Bakehouse", 1.2, 0)
    assert prices["Wooden crates"] == ("Cross Guns Hardware", 1.2, 150)


def fill_the_bin(client, monkeypatch, aine_id):
    monkeypatch.setattr(settings, "device_key", "bin-key-1")
    reading = {"business_id": aine_id, "weight_kg": 2.1, "item": "Spent coffee grounds"}
    r = client.post("/api/devices/readings", json=reading, headers={"x-device-key": "bin-key-1"})
    assert r.status_code == 202


def test_the_history_of_a_bin_listing_names_the_bin_and_no_model(client, db, people, monkeypatch):
    aine = db.scalar(select(Business).where(Business.name == "Áine's Café"))
    fill_the_bin(client, monkeypatch, aine.id)
    deal = db.scalar(select(Deal).order_by(Deal.created_at.desc()))
    events = client.get(f"/api/deals/{deal.id}", headers=people["aine"]).json()["events"]
    said = {event["kind"]: event["text"] for event in events}
    assert said["spotted"] == "Spotted by the bin."
    assert said["drafted"] == "Drafted from the bin's reading."


def test_two_franks_assistant_lists_the_compost_for_niamh_and_frank_approves(client, people):
    url = client.post("/api/connections/assistant", headers=people["grower"]).json()["url"]
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "tell_greenloop",
            "arguments": {"words": "40 kg of spent compost is full. Try to find a buyer for it."},
        },
    }
    headers = {
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25",
        "Host": "localhost:5301",
    }
    r = client.post(url.removeprefix(settings.public_url), json=body, headers=headers)
    assert r.status_code == 200, r.text
    [card] = today(client, people["grower"])["needs_you"]
    assert summary(card) == ("Niamh's Urban Farm", 0, "agreed")
    assert card["listing"]["origin"]["kind"] == "assistant"
    assert card["listing"]["photo_url"] == "/seed/ph-compost.jpg"
    assert card["steps"][1]["text"] == "Niamh's Urban Farm asked for mushroom compost"
    assert today(client, people["farm"])["needs_you"] == []


def test_three_one_photo_of_broken_pallets_goes_to_sean_for_free(client, people):
    farm = people["farm"]
    photo = {"photo": ("6-broken-pallets.jpg", JPEG, "image/jpeg")}
    [draft] = client.post("/api/listings/draft", files=photo, headers=farm).json()["drafts"]
    assert (draft["title"], draft["quantity"], draft["price_cents"]) == ("Broken pallets", 6, 0)
    [deal] = client.post(f"/api/listings/{draft['id']}/publish", headers=farm).json()["deals"]
    assert summary(deal) == ("Seán's Workshop", 0, "approved")
    assert deal["steps"][1]["text"] == "Seán's Workshop asked for pallet wood"


def boards_deal(client, aine):
    draft = client.post("/api/say", json={"text": "Need new serving boards"}, headers=aine).json()[
        "draft"
    ]
    assert (draft["item"], draft["limit_cents"], draft["suggested"]) == (
        "Serving boards",
        1000,
        True,
    )
    want = {
        "text": draft["item"],
        "category": draft["category"],
        "max_price_cents": draft["limit_cents"],
    }
    return client.post("/api/wants", json=want, headers=aine).json()["deal_id"]


def test_aines_activity_has_her_grounds_jars_and_croissant_bags(client, people):
    body = client.get("/api/impact", headers=people["aine"]).json()
    partners = {p["name"]: (p["count"], p["kg"]) for p in body["partners"]}
    assert partners == {
        "Frank's Mushrooms": (9, 18),
        "Finch and Marrow Deli": (1, 7.5),
        "The public": (3, 2.4),
    }
    assert (body["completed"], body["euro_reclaimed_cents"]) == (13, 2400)
    assert {row["role"] for row in body["history"]} == {"given", "sold"}
    assert body["by_item"][0]["item"] == "Spent coffee grounds"


def test_aines_cafe_has_no_open_bag_until_her_till_finds_croissants(client, people):
    assert client.get("/api/public/bags").json() == []
    mine = client.get("/api/bags", headers=people["aine"]).json()
    assert sorted(b["collected"] for b in mine) == [4, 4, 4]


def test_aines_till_and_bin_are_connected(client, people):
    found = client.get("/api/connections", headers=people["aine"]).json()
    assert sorted((c["provider"], c["name"]) for c in found) == [("bin", "Bin 1"), ("square", "")]


def test_the_seeded_bag_is_collected_this_evening_or_tomorrow_in_dublin(db, signup):
    cafe = db.get(Business, signup().id)
    noon = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    today = add_bag(db, cafe, noon)
    late = add_bag(db, cafe, datetime(2026, 12, 8, 18, 30, tzinfo=UTC))
    assert (today.collect_from, today.collect_to) == (
        datetime(2026, 12, 8, 17, 30, tzinfo=UTC),
        datetime(2026, 12, 8, 18, 0, tzinfo=UTC),
    )
    assert late.collect_from == datetime(2026, 12, 9, 17, 30, tzinfo=UTC)
    summer = add_bag(db, cafe, datetime(2026, 7, 1, 9, 0, tzinfo=UTC))
    assert summer.collect_from == datetime(2026, 7, 1, 16, 30, tzinfo=UTC)
    assert (today.price_cents, today.worth_cents, today.quantity) == (200, 600, 4)


DEMO_CATEGORIES = {"food_beverage", "horticulture_organic", "raw_materials", "furniture_equipment"}


def test_every_seeded_picture_is_in_the_web_app(db, people):
    public = Path(__file__).resolve().parents[2] / "frontend" / "public"
    photos = {x.photo_url for x in db.scalars(select(Listing)).all() if x.photo_url}
    photos |= {x.photo_url for x in db.scalars(select(Bag)).all()}
    photos |= {x.face_url for x in db.scalars(select(Business)).all() if x.face_url}
    assert {"/seed/ph-croissants.jpg", "/seed/face-sean.jpg"} <= photos
    assert all((public / photo.lstrip("/")).is_file() for photo in photos)


def test_the_neighbours_fill_six_areas_each_inside_its_own(db, people):
    names = [name for _, name, *_ in NEIGHBOURS]
    neighbours = db.scalars(select(Business).where(Business.name.in_(names))).all()
    assert len(neighbours) == 16
    assert {b.area for b in neighbours} == {
        "Stoneybatter",
        "Smithfield",
        "Phibsborough",
        "Drumcondra",
        "The Liberties",
        "Ringsend",
    }
    assert all(km_between((b.lat, b.lon), AREAS[b.area]) < 0.6 for b in neighbours)
    assert {b.kind for b in neighbours} == {"business"}


def test_the_neighbours_offer_and_ask_only_outside_what_the_demo_trades(db, people):
    names = [name for _, name, *_ in NEIGHBOURS]
    ids = select(Business.id).where(Business.name.in_(names))
    listings = db.scalars(select(Listing).where(Listing.seller_id.in_(ids))).all()
    wants = db.scalars(select(Want).where(Want.business_id.in_(ids))).all()
    assert len(listings) == 16 and len(wants) == 6
    assert not {x.category for x in [*listings, *wants]} & DEMO_CATEGORIES
    assert {listing.status for listing in listings} == {"live"}


@pytest.fixture
def command(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "demo_mode", False)
    return main


def counts(db):
    return [db.scalar(select(func.count(table.id))) for table in (Business, Listing, Deal)]


def test_the_operator_page_counts_the_seeded_deals_as_agreed_by_agents(
    client, db, people, monkeypatch
):
    monkeypatch.setattr(settings, "operator_emails", {"aine@greenloop.example"})
    agents = client.get("/api/admin", headers=people["aine"]).json()["agents"]
    by_agents = select(func.count()).select_from(Deal).where(Deal.mode == "agent")
    assert agents["deals"] == db.scalar(by_agents) > 0
    assert agents["moves_per_deal"] == 2


def test_a_seeded_past_deal_shows_its_two_offers(client, db, people):
    done = select(Deal.id).where(Deal.status == "completed", Deal.mode == "agent").limit(1)
    deal = db.get(Deal, db.scalar(done))
    seller = db.get(Business, deal.seller_id)
    headers = login(client, seller.email.split("@")[0])
    offers = client.get(f"/api/deals/{deal.id}", headers=headers).json()["offers"]
    assert (offers["count"], offers["blocked"]) == (2, 0)
    assert [move["action"] for move in offers["moves"]] == ["Offer", "Accept"]
    assert offers["moves"][1]["result"] == "Agreed"


def test_seeding_asks_no_model_when_the_ai_is_live(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(ai, "ask", lambda *args, **kwargs: pytest.fail("a model was asked"))
    assert seed(db) is True


def test_seeding_from_the_command_line_twice_changes_nothing(db, command):
    assert command([]) == "Seeded the demo businesses."
    seeded = counts(db)
    assert command([]) == "Already seeded; nothing changed."
    assert counts(db) == seeded and seeded[0] == 26


def test_the_four_businesses_of_the_loop_collect_on_their_own_days(db, people):
    loop = ("aine", "grower", "farm", "workshop")
    rounds = {
        business.email.split("@")[0]: (business.collect_days, business.collect_at)
        for business in db.scalars(select(Business))
    }
    assert len({rounds[handle] for handle in loop}) == 4
    assert rounds["grower"] == ("3", "16:00")


def test_john_lives_round_the_corner_from_the_cafe(client, people):
    john = login(client, "john")
    me = client.get("/api/me", headers=john).json()
    assert (me["name"], me["kind"], me["address"], me["face_url"]) == (
        "John Byrne",
        "individual",
        "Manor Street, Dublin 7",
        "/seed/face-john.jpg",
    )


def test_aines_cafe_closes_at_six(client, people):
    assert client.get("/api/me", headers=people["aine"]).json()["closes_at"] == "18:00"


def test_a_seeded_neighbour_approves_a_new_accounts_reservation(client, db, people, signup):
    newcomer = signup("Bridgefoot Yard", "Smithfield")
    crates = db.scalar(select(Listing).where(Listing.title == "Wooden crates"))
    url = f"/api/listings/{crates.id}/reserve"
    deal = client.post(url, json={"quantity": 2}, headers=newcomer.h).json()
    assert (deal["status"], deal["pickup_at"] is not None) == ("approved", True)
    sacks = db.scalar(select(Listing).where(Listing.title == "Jute sacks"))
    free = client.post(f"/api/listings/{sacks.id}/reserve", json={}, headers=newcomer.h).json()
    assert free["status"] == "approved"


def test_seeded_people_greet_by_name_and_cafes_sell_food(client, people):
    me = client.get("/api/me", headers=people["aine"]).json()
    assert (me["person_name"], me["sells_food"]) == ("Áine", True)
    rules = client.get("/api/rules", headers=people["aine"]).json()
    assert rules["auto_approve_sales"] is False
