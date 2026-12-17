import pytest
from sqlalchemy import func, select

from app import ai
from app.config import settings
from app.models import (
    Business,
    Deal,
    Listing,
)
from app.seed import PASSWORD, main, seed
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


def test_the_four_owners_have_their_faces(client, people):
    faces = {who: client.get("/api/me", headers=people[who]).json()["face_url"] for who in people}
    assert faces == {
        "aine": "/seed/face-aine.jpg",
        "grower": "/seed/face-frank.jpg",
        "farm": "/seed/face-niamh.jpg",
        "workshop": "/seed/face-sean.jpg",
    }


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


def test_aines_till_and_bin_are_connected(client, people):
    found = client.get("/api/connections", headers=people["aine"]).json()
    assert sorted((c["provider"], c["name"]) for c in found) == [("bin", "Bin 1"), ("square", "")]


DEMO_CATEGORIES = {"food_beverage", "horticulture_organic", "raw_materials", "furniture_equipment"}


@pytest.fixture
def command(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "demo_mode", False)
    return main


def counts(db):
    return [db.scalar(select(func.count(table.id))) for table in (Business, Listing, Deal)]


def test_seeding_asks_no_model_when_the_ai_is_live(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(ai, "ask", lambda *args, **kwargs: pytest.fail("a model was asked"))
    assert seed(db) is True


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


def test_seeded_people_greet_by_name_and_cafes_sell_food(client, people):
    me = client.get("/api/me", headers=people["aine"]).json()
    assert (me["person_name"], me["sells_food"]) == ("Áine", True)
    rules = client.get("/api/rules", headers=people["aine"]).json()
    assert rules["auto_approve_sales"] is False
