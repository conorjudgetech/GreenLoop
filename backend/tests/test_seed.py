import re
import runpy
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import stripe
from sqlalchemy import func, select

from app import ai
from app.config import settings
from app.models import (
    AREAS,
    Bag,
    Business,
    Connection,
    Deal,
    DealEvent,
    Identity,
    Listing,
    Passkey,
    Want,
    km_between,
)
from app.seed import NEIGHBOURS, PASSWORD, add_bag, main, past_deal, seed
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


def test_before_the_demo_nothing_needs_aine_and_her_handovers_are_done(client, people):
    body = today(client, people["aine"])
    assert body["needs_you"] == [] and body["suggestions"] == []
    assert body["in_progress"] == [] and body["collections"] == []
    assert body["start"]["show"] is False
    assert today(client, people["grower"])["collections"] == []


def test_every_demo_business_has_a_card_on_file(client, people):
    me = client.get("/api/me", headers=people["workshop"]).json()
    assert (me["card_brand"], me["card_last4"]) == ("visa", "4242")


def test_every_demo_business_has_its_own_phone_number_from_ofcoms_drama_range(db, people):
    phones = list(db.scalars(select(Business.phone)))
    assert all(re.fullmatch(r"\+44 7700 900\d{3}", phone) for phone in phones)
    assert len(set(phones)) == len(phones)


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


def test_one_the_bin_fills_and_aine_approves_the_grounds_for_frank(client, db, people, monkeypatch):
    aine = db.scalar(select(Business).where(Business.name == "Áine's Café"))
    fill_the_bin(client, monkeypatch, aine.id)
    [card] = today(client, people["aine"])["needs_you"]
    assert (card["other"]["name"], card["price_cents"]) == ("Frank's Mushrooms", 0)
    assert card["listing"]["origin"] == {"kind": "bin", "name": "Bin 1"}
    assert card["listing"]["photo_url"] == "/seed/ph-grounds.jpg"
    assert [step["text"] for step in card["steps"][:3]] == [
        "From Bin 1, 2 kg spent coffee grounds",
        "Frank's Mushrooms asked for coffee grounds",
        "Free",
    ]
    assert today(client, people["grower"])["needs_you"] == []
    client.post(f"/api/deals/{card['id']}/approve", headers=people["aine"])
    [day] = today(client, people["grower"])["collections"]
    assert [stop["name"] for stop in day["collect"]] == ["Áine's Café"]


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


def test_four_the_boards_are_agreed_inside_both_rules_and_paid_at_the_scan(client, people):
    aine, workshop = people["aine"], people["workshop"]
    deal_id = boards_deal(client, aine)
    deal = client.get(f"/api/deals/{deal_id}", headers=aine).json()
    assert summary(deal) == ("Seán's Workshop", 7200, "agreed")
    assert deal["offers"] | {"moves": None} == {"count": 4, "blocked": 1, "moves": None}
    assert deal["offers"]["moves"][1]["result"] == "Blocked by the rules of Seán's Workshop"
    assert [step["text"] for step in deal["steps"][:3]] == [
        "Seán's Workshop, 8 serving boards at €10",
        "Your request, up to €10 each",
        "€9 each",
    ]
    assert deal["steps"][0]["detail"] == [
        "Listed by Seán's Workshop from a photo",
        "Oak and ash offcuts, imperfect, €10 each",
    ]
    [card] = today(client, aine)["needs_you"]
    assert card["id"] == deal_id
    client.post(f"/api/deals/{deal_id}/approve", headers=workshop)
    assert client.get(f"/api/deals/{deal_id}", headers=aine).json()["steps"][3]["text"] == (
        "Seán's Workshop approved"
    )
    held = client.post(f"/api/deals/{deal_id}/approve", headers=aine).json()["deal"]
    assert held["status"] == "paid"
    code = client.get(f"/api/deals/{deal_id}/pass", headers=aine).json()["code"]
    done = client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=workshop)
    assert done.json()["status"] == "completed"
    assert today(client, aine)["collections"] == []


def test_the_loop_on_a_home_starts_with_only_her_own_pin(client, people):
    body = client.get("/api/loop", headers=people["aine"]).json()
    assert body["links"] == []
    assert all(set(point) == {"lat", "lon"} for point in body["nearby"])


def test_a_link_counts_every_past_handover_once_a_deal_is_open_again(client, people, monkeypatch):
    aine = people["aine"]
    reading = {
        "business_email": "aine@greenloop.example",
        "weight_kg": 2.1,
        "item": "Spent coffee grounds",
    }
    monkeypatch.setattr(settings, "device_key", "bin-key")
    client.post("/api/devices/readings", json=reading, headers={"X-Device-Key": "bin-key"})
    [frank] = client.get("/api/loop", headers=aine).json()["links"]
    assert (frank["name"], frank["handovers"], frank["distance_km"]) == (
        "Frank's Mushrooms",
        9,
        2.7,
    )
    assert frank["face_url"] == "/seed/face-frank.jpg" and len(frank["open"]) == 1


def test_a_deal_waiting_for_aine_is_an_open_link_to_a_business_new_to_her(client, people):
    aine = people["aine"]
    deal_id = boards_deal(client, aine)
    links = {link["name"]: link for link in client.get("/api/loop", headers=aine).json()["links"]}
    workshop = links["Seán's Workshop"]
    assert (workshop["handovers"], workshop["gets"]) == (0, ["Serving boards"])
    assert workshop["open"] == [
        {
            "deal_id": deal_id,
            "title": "Serving boards",
            "status": "agreed",
            "needs_you": True,
            "way": "gets",
            "step": 3,
        }
    ]
    assert workshop["done"] == []
    other = client.get(f"/api/deals/{deal_id}", headers=aine).json()["other"]
    assert (other["distance_km"], other["partner"]) == (2.3, False)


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


def test_reset_empties_the_database_and_seeds_it_again(client, db, signup, command):
    command([])
    seeded = counts(db)
    signup("Ringsend Upholstery", "Ringsend")
    assert command(["--reset"]) == "Emptied the database and seeded the demo businesses."
    assert counts(db) == seeded
    assert not db.scalar(select(Business).where(Business.name == "Ringsend Upholstery"))
    assert login(client, "aine")["Authorization"].startswith("Bearer ")


def test_reset_keeps_the_operator_and_how_they_sign_in(client, db, signup, command, monkeypatch):
    command([])
    me = signup("Conor Judge", "Stoneybatter", max_distance_km=7)
    guest = signup("Ringsend Upholstery", "Ringsend")
    monkeypatch.setattr(settings, "operator_emails", {me.email})
    db.add(Identity(business_id=me.id, provider="google", subject="sub-1", email=me.email))
    db.commit()
    command(["--reset"])
    db.expire_all()
    assert client.get("/api/me", headers=me.h).json()["id"] == me.id
    assert client.get("/api/rules", headers=me.h).json()["max_distance_km"] == 7
    assert db.scalar(select(Identity.subject).where(Identity.business_id == me.id)) == "sub-1"
    assert client.get("/api/me", headers=guest.h).status_code == 401
    assert client.get("/api/admin", headers=me.h).status_code == 200


def test_a_session_from_before_a_reset_still_works(client, command):
    command([])
    headers = login(client, "aine")
    before = client.get("/api/me", headers=headers).json()["id"]
    command(["--reset"])
    assert client.get("/api/me", headers=headers).json()["id"] == before


def test_reset_keeps_the_passkeys_of_the_demo_businesses_and_no_others(db, signup, command):
    command([])
    aine_id = db.scalar(select(Business.id).where(Business.email == "aine@greenloop.example"))
    guest = signup("Ringsend Upholstery", "Ringsend")
    for business_id, credential in ((aine_id, "on-the-ipad"), (guest.id, "on-a-phone")):
        db.add(
            Passkey(
                business_id=business_id,
                credential_id=credential,
                public_key=b"key",
                sign_count=3,
                label="iPad",
            )
        )
    db.commit()
    command(["--reset"])
    [kept] = db.scalars(select(Passkey)).all()
    assert (kept.business_id, kept.credential_id, kept.public_key, kept.sign_count) == (
        aine_id,
        "on-the-ipad",
        b"key",
        3,
    )
    command(["--reset", "--forget-passkeys"])
    assert db.scalars(select(Passkey)).all() == []


def test_reset_keeps_what_an_owner_connected(db, command):
    command([])
    aine = db.scalar(select(Business).where(Business.email == "aine@greenloop.example"))
    aine_id = aine.id
    aine.stripe_account_id, aine.payouts_ready = "acct_test", True
    mine = (Connection.business_id == aine_id,)
    till = db.scalar(select(Connection).where(*mine, Connection.provider == "square"))
    till.access_token = "a-token-from-square"
    db.add(Connection(business_id=aine_id, provider="assistant", name="", access_token="a-hash"))
    db.commit()
    command(["--reset"])
    db.expire_all()
    links = db.scalars(select(Connection).where(*mine)).all()
    assert {link.provider: link.access_token for link in links} == {
        "bin": "",
        "square": "a-token-from-square",
        "assistant": "a-hash",
    }
    aine = db.get(Business, aine_id)
    assert (aine.stripe_account_id, aine.payouts_ready) == ("acct_test", True)


def test_a_bin_with_its_own_key_still_reports_after_a_reset(client, db, command):
    command([])
    aine = login(client, "aine")
    body = {"kind": "bin", "name": "Bin 2"}
    key = client.post("/api/connections/devices", json=body, headers=aine).json()["key"]
    command(["--reset"])
    db.expire_all()
    reading = {"weight_kg": 2.1, "item": "Spent coffee grounds", "bin": "Bin 2"}
    r = client.post("/api/devices/readings", json=reading, headers={"x-device-key": key})
    assert r.status_code == 202
    bins = select(Connection.name).where(Connection.provider == "bin").order_by(Connection.name)
    assert db.scalars(bins).all() == ["Bin 1", "Bin 2"]


def test_the_four_businesses_of_the_loop_collect_on_their_own_days(db, people):
    loop = ("aine", "grower", "farm", "workshop")
    rounds = {
        business.email.split("@")[0]: (business.collect_days, business.collect_at)
        for business in db.scalars(select(Business))
    }
    assert len({rounds[handle] for handle in loop}) == 4
    assert rounds["grower"] == ("3", "16:00")


def test_reset_puts_the_stand_in_till_back(db, command):
    command([])
    command(["--reset"])
    tills = select(Connection.access_token).where(Connection.provider == "square")
    assert db.scalars(tills).all() == ["simulated-square-token"]


def test_the_bin_still_reaches_aine_by_email_after_a_reset(client, db, command, monkeypatch):
    command([])
    command(["--reset"])
    monkeypatch.setattr(settings, "device_key", "bin-key-1")
    reading = {
        "business_email": "aine@greenloop.example",
        "weight_kg": 2.1,
        "item": "Spent coffee grounds",
    }
    r = client.post("/api/devices/readings", json=reading, headers={"x-device-key": "bin-key-1"})
    assert r.status_code == 202
    [card] = today(client, login(client, "aine"))["needs_you"]
    assert card["listing"]["title"] == "Spent coffee grounds"


def test_reset_refuses_a_production_database(db, signup, command, monkeypatch):
    command([])
    signup("Ringsend Upholstery", "Ringsend")
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(SystemExit, match="DEMO_MODE"):
        command(["--reset"])
    assert db.scalar(select(Business).where(Business.name == "Ringsend Upholstery"))


def test_reset_runs_in_production_in_demo_mode(db, signup, command, monkeypatch):
    command([])
    signup("Ringsend Upholstery", "Ringsend")
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "demo_mode", True)
    command(["--reset"])
    assert not db.scalar(select(Business).where(Business.name == "Ringsend Upholstery"))


@pytest.fixture
def stripe_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(settings, "payments_mode", "stripe")
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_fake")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_test_secret")

    def customer(**kwargs):
        calls.append(("customer", kwargs))
        return NS(id=f"cus_{len(calls)}")

    def setup(**kwargs):
        calls.append(("setup", kwargs))
        method = {"id": f"pm_{len(calls)}", "card": {"brand": "visa", "last4": "4242"}}
        return {"status": "succeeded", "payment_method": method}

    monkeypatch.setattr(stripe.Customer, "create", customer)
    monkeypatch.setattr(stripe.SetupIntent, "create", setup)
    return calls


def test_with_a_stripe_test_key_each_demo_business_gets_stripes_test_visa(db, stripe_calls):
    seed(db)
    workshop = db.scalar(select(Business).where(Business.email == "workshop@greenloop.example"))
    assert workshop.stripe_customer_id.startswith("cus_")
    assert workshop.card_payment_method_id.startswith("pm_")
    assert (workshop.card_brand, workshop.card_last4) == ("visa", "4242")
    setups = [kwargs for name, kwargs in stripe_calls if name == "setup"]
    assert len(setups) == 10
    assert setups[0] | {"customer": None} == {
        "customer": None,
        "payment_method": "pm_card_visa",
        "confirm": True,
        "usage": "off_session",
        "expand": ["payment_method"],
        "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
    }
    customers = [kwargs for name, kwargs in stripe_calls if name == "customer"]
    assert customers[0]["email"] == "aine@greenloop.example"


def test_a_stripe_error_leaves_no_card_and_the_seed_still_finishes(db, stripe_calls, monkeypatch):
    def refuse(**kwargs):
        raise stripe.AuthenticationError("Invalid API Key provided")

    monkeypatch.setattr(stripe.Customer, "create", refuse)
    assert seed(db) is True
    workshop = db.scalar(select(Business).where(Business.email == "workshop@greenloop.example"))
    assert (workshop.stripe_customer_id, workshop.card_last4) == (None, None)
    assert db.scalar(select(func.count(Business.id))) == 26


def test_the_one_tap_hold_uses_the_seeded_stripe_card(client, db, stripe_calls, monkeypatch):
    holds = []
    monkeypatch.setattr(
        stripe.PaymentIntent,
        "create",
        lambda **kwargs: holds.append(kwargs) or {"id": "pi_card", "status": "requires_capture"},
    )
    seed(db)
    aine, workshop = login(client, "aine"), login(client, "workshop")
    deal_id = boards_deal(client, aine)
    client.post(f"/api/deals/{deal_id}/approve", headers=workshop)
    paid = client.post(f"/api/deals/{deal_id}/approve", headers=aine).json()["deal"]
    buyer = db.scalar(select(Business).where(Business.email == "aine@greenloop.example"))
    assert paid["status"] == "paid"
    [hold] = holds
    assert (hold["customer"], hold["payment_method"]) == (
        buyer.stripe_customer_id,
        buyer.card_payment_method_id,
    )


def test_a_live_stripe_key_makes_nothing_in_stripe_and_leaves_no_card(
    db, stripe_calls, monkeypatch, command
):
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_live_fake")
    assert command([]).endswith("not a test key, so the demo businesses have no card.")
    assert stripe_calls == []
    workshop = db.scalar(select(Business).where(Business.email == "workshop@greenloop.example"))
    assert (workshop.stripe_customer_id, workshop.card_payment_method_id) == (None, None)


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


def test_a_past_deal_with_a_price_records_its_hold(client, db, people):
    aine, buyer = (
        db.scalar(select(Business).where(Business.email == f"{who}@greenloop.example"))
        for who in ("aine", "grower")
    )
    item = db.scalar(select(Listing).where(Listing.seller_id == aine.id))
    deal = past_deal(db, item, buyer, 1200, 2, "completed")
    db.commit()
    said = select(DealEvent.text).where(DealEvent.deal_id == deal.id)
    assert "€12.00 held on the buyer's card." in db.scalars(said).all()
    assert deal.payment_ref == "sim_seed"


def test_the_seed_runs_from_the_command_line(db, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["app.seed"])
    runpy.run_module("app.seed", run_name="__main__")
    runpy.run_module("app.seed", run_name="__main__")
    assert capsys.readouterr().out.splitlines() == [
        "Seeded the demo businesses.",
        "Already seeded; nothing changed.",
    ]
