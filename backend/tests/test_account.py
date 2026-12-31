from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import jwt
import pytest

from app import auth
from app.auth import check_password, hash_password, make_token
from app.config import Settings, settings
from app.db import utcnow
from app.models import Business, Connection, Passkey
from tests.conftest import JPEG, PASSWORD


def login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_register_returns_a_token_and_the_business(client, signup):
    aine = signup()
    me = client.get("/api/me", headers=aine.h).json()
    assert me["name"] == "Áine's Café" and me["payouts_ready"] is False
    assert "password_hash" not in me


def test_register_refuses_a_taken_email(client, signup):
    aine = signup()
    body = {"email": aine.email.upper(), "password": PASSWORD, "name": "X", "area": "Smithfield"}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"


def test_register_refuses_an_unknown_area_and_a_short_password(client):
    body = {"email": "a@b.ie", "password": PASSWORD, "name": "X", "area": "Cork"}
    assert client.post("/api/auth/register", json=body).status_code == 422
    body = {"email": "a@b.ie", "password": "short", "name": "X", "area": "Smithfield"}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"


def test_login_with_the_right_password_returns_a_token(client, signup):
    aine = signup()
    assert login(client, aine.email).json()["business"]["id"] == aine.id


def test_login_with_a_wrong_password_is_refused(client, signup):
    aine = signup()
    r = login(client, aine.email, "wrong-password")
    assert r.status_code == 401 and r.json()["error"]["code"] == "wrong_login"


def test_login_is_rate_limited_after_five_failures(client, signup):
    aine = signup()
    for _ in range(5):
        login(client, aine.email, "wrong-password")
    r = login(client, aine.email)
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_attempts"


@pytest.mark.parametrize(
    ("password", "status"),
    [("1234567", 422), ("12345678", 201), ("é" * 36, 201), ("é" * 37, 422)],
)
def test_a_password_is_8_characters_to_72_bytes(client, password, status):
    body = {"email": "aine@test.example", "name": "Áine's Café", "area": "Stoneybatter"}
    r = client.post("/api/auth/register", json={**body, "password": password})
    assert r.status_code == status


def test_a_password_longer_than_72_bytes_never_matches():
    assert not check_password("é" * 37, hash_password(PASSWORD))


def test_me_needs_a_valid_token(client):
    assert client.get("/api/me").status_code == 401
    r = client.get("/api/me", headers={"Authorization": "Bearer nonsense"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_signed_in"


def test_me_refuses_a_token_with_no_expiry(client, signup):
    aine = signup()
    claims = {"sub": aine.id, "purpose": "session"}
    token = jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    r = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_signed_in"


def test_patch_me_changes_profile_fields(client, signup):
    aine = signup()
    body = {"name": "Áine's", "area": "Smithfield", "phone": "01 555 0100"}
    me = client.patch("/api/me", json=body, headers=aine.h).json()
    assert (me["name"], me["area"], me["phone"]) == ("Áine's", "Smithfield", "01 555 0100")


def test_register_keeps_the_persons_name_and_whether_the_business_sells_food(client):
    body = {
        "email": "aine@cafe.example",
        "password": PASSWORD,
        "name": "Áine's Café",
        "kind": "business",
        "area": "Stoneybatter",
        "person_name": " Áine ",
        "sells_food": True,
    }
    me = client.post("/api/auth/register", json=body).json()["business"]
    assert (me["person_name"], me["sells_food"]) == ("Áine", True)
    person = {
        **body,
        "email": "john@home.example",
        "kind": "individual",
        "address": "Manor Street, Stoneybatter",
    }
    assert client.post("/api/auth/register", json=person).json()["business"]["sells_food"] is False


def test_patch_me_changes_the_persons_name_and_food(client, signup):
    aine = signup()
    body = {"person_name": "Áine", "sells_food": True}
    me = client.patch("/api/me", json=body, headers=aine.h).json()
    assert (me["person_name"], me["sells_food"]) == ("Áine", True)


def test_patch_me_refuses_an_unknown_area(client, signup):
    aine = signup()
    assert client.patch("/api/me", json={"area": "Galway"}, headers=aine.h).status_code == 422


def test_export_has_everything_but_secrets(client, signup):
    aine = signup()
    data = client.get("/api/me/export", headers=aine.h).json()
    assert data["business"]["email"] == aine.email
    assert "password_hash" not in data["business"]
    assert data["rules"]["floor_percent"] == 90 and data["listings"] == []


def test_delete_anonymises_and_blocks_login(client, signup):
    aine = signup()
    assert client.delete("/api/me", headers=aine.h).status_code == 204
    assert login(client, aine.email).status_code == 401
    assert client.get("/api/me", headers=aine.h).status_code == 401


def test_closing_an_account_removes_the_persons_name_and_photo(client, db, signup):
    aine = signup()
    face = {"photo": ("me.jpg", JPEG, "image/jpeg")}
    url = client.post("/api/me/face", files=face, headers=aine.h).json()["face_url"]
    profile = {"name": aine.name, "person_name": "Áine"}
    assert client.patch("/api/me", json=profile, headers=aine.h).is_success
    assert client.delete("/api/me", headers=aine.h).status_code == 204
    assert client.get(url).status_code == 404
    closed = db.get(Business, aine.id)
    assert (closed.person_name, closed.face_url) == ("", None)


def test_closing_an_account_clears_the_address_the_card_and_the_payouts(client, db, signup):
    aine = signup()
    client.post("/api/card/start", headers=aine.h)
    business = db.get(Business, aine.id)
    business.address, business.lat, business.lon = "12 Manor Street, Dublin 7", 53.35, -6.28
    business.stripe_account_id, business.payouts_ready = "acct_123", True
    db.commit()
    assert business.card_last4 == "4242"
    assert client.delete("/api/me", headers=aine.h).status_code == 204
    db.refresh(business)
    cleared = ("address", "lat", "lon", "stripe_customer_id", "stripe_account_id")
    cleared += ("card_payment_method_id", "card_brand", "card_last4")
    assert {getattr(business, key) for key in cleared} == {None}
    assert business.payouts_ready is False


def test_export_never_includes_the_pass_code(client, agreed):
    aine, candles, deal_id = agreed
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    client.post(f"/api/deals/{deal_id}/approve", headers=candles.h)
    [deal] = client.get("/api/me/export", headers=aine.h).json()["deals"]
    assert deal["status"] == "paid" and "pass_code" not in deal


def individual(client, address="Manor Street, Dublin 7"):
    body = {
        "email": "john.byrne@example.ie",
        "password": "harbour-lantern-demo-42",
        "name": "John Byrne",
        "kind": "individual",
        "address": address,
    }
    return client.post("/api/auth/register", json=body)


def test_an_individual_registers_with_an_address_and_the_area_is_found_from_it(client):
    r = individual(client)
    assert r.status_code == 201, r.text
    me = r.json()["business"]
    assert (me["kind"], me["area"], me["address"]) == (
        "individual",
        "Stoneybatter",
        "Manor Street, Dublin 7",
    )


def test_an_organisation_registers_as_a_kind_of_its_own(signup):
    kitchen = signup("Smithfield Community Kitchen", "Smithfield", kind="charity")
    assert (kitchen.kind, kitchen.area) == ("charity", "Smithfield")


def test_an_address_outside_the_areas_is_turned_away(client):
    r = individual(client, "Main Street, Galway")
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_address"


def test_an_area_named_in_the_address_wins_over_the_district(client):
    assert individual(client, "Ringsend Road, Dublin 4").json()["business"]["area"] == "Ringsend"


def test_a_signed_in_individual_sees_their_bag_orders_with_the_pass_today(client, signup):
    from datetime import timedelta

    from app.db import utcnow

    cafe = signup()
    start = utcnow() + timedelta(minutes=5)
    bag = client.post(
        "/api/bags",
        json={
            "title": "Bread",
            "price_cents": 200,
            "worth_cents": 600,
            "quantity": 4,
            "collect_from": start.isoformat(),
            "collect_to": (start + timedelta(hours=1)).isoformat(),
        },
        headers=cafe.h,
    ).json()
    john = {"Authorization": f"Bearer {individual(client).json()['token']}"}
    r = client.post(
        f"/api/public/bags/{bag['id']}/orders",
        json={"email": "john.byrne@example.ie"},
        headers=john,
    )
    assert r.status_code == 201
    [mine] = client.get("/api/today", headers=john).json()["orders"]
    assert (mine["pass"]["to"], mine["pass"]["from"]) == ("John Byrne", "Áine's Café")
    assert client.get("/api/today", headers=cafe.h).json()["orders"] == []


def test_a_profile_photo_can_be_set_shown_and_removed(client, signup):
    aine = signup()
    face = {"photo": ("me.jpg", JPEG, "image/jpeg")}
    url = client.post("/api/me/face", files=face, headers=aine.h).json()["face_url"]
    assert url.startswith("/api/photos/") and client.get(url).content == JPEG
    assert client.get("/api/me", headers=aine.h).json()["face_url"] == url
    assert client.delete("/api/me/face", headers=aine.h).json()["face_url"] is None


def test_a_profile_photo_must_be_a_photo(client, signup):
    face = {"photo": ("me.txt", b"hello", "text/plain")}
    r = client.post("/api/me/face", files=face, headers=signup().h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_photo"


def test_a_password_is_hashed_with_a_cost_of_12(monkeypatch):
    monkeypatch.setattr(settings, "bcrypt_rounds", Settings({}).bcrypt_rounds)
    hashed = hash_password(PASSWORD)
    assert hashed.startswith("$2b$12$") and check_password(PASSWORD, hashed)


def test_a_session_lasts_seven_days(signup):
    token = signup().h["Authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    left = datetime.fromtimestamp(claims["exp"], UTC) - utcnow()
    assert timedelta(days=7) - timedelta(minutes=1) < left <= timedelta(days=7)


def test_a_session_that_has_ended_is_refused(client, signup):
    ended = make_token(signup().id, lifetime=timedelta(seconds=-1))
    r = client.get("/api/me", headers={"Authorization": f"Bearer {ended}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_signed_in"


@pytest.mark.parametrize("minutes, status", [(14, 429), (16, 200)])
def test_a_locked_email_opens_again_after_15_minutes(client, signup, monkeypatch, minutes, status):
    aine = signup()
    for _ in range(5):
        login(client, aine.email, "wrong-password")
    later = auth.time.monotonic() + minutes * 60
    monkeypatch.setattr(auth, "time", NS(monotonic=lambda: later))
    assert login(client, aine.email).status_code == status


def test_register_refuses_an_address_that_is_not_an_email(client):
    body = {"email": "aine", "password": PASSWORD, "name": "Áine's Café", "area": "Stoneybatter"}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 422 and "add a valid email" in r.json()["error"]["message"]


def test_a_value_that_is_refused_is_named(client, signup):
    aine = signup()
    rules = client.get("/api/rules", headers=aine.h).json()
    r = client.put("/api/rules", json={**rules, "floor_percent": 40}, headers=aine.h)
    assert r.status_code == 422
    assert r.json()["error"]["message"].startswith("Check floor_percent: ")


def test_export_leaves_out_access_tokens_and_the_public_keys_of_passkeys(client, db, signup):
    aine = signup()
    db.add(Connection(business_id=aine.id, provider="square", access_token="EAAA-kept-back"))
    db.add(
        Passkey(business_id=aine.id, credential_id="cred-1", public_key=b"kept-back", label="iPad")
    )
    db.commit()
    r = client.get("/api/me/export", headers=aine.h)
    [connection], [passkey] = r.json()["connections"], r.json()["passkeys"]
    assert connection["provider"] == "square" and "access_token" not in connection
    assert passkey["label"] == "iPad" and "public_key" not in passkey
    assert "kept-back" not in r.text
