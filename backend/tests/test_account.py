import pytest

from app.auth import check_password, hash_password
from tests.conftest import PASSWORD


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


def test_patch_me_changes_profile_fields(client, signup):
    aine = signup()
    body = {"name": "Áine's", "area": "Smithfield", "phone": "01 555 0100"}
    me = client.patch("/api/me", json=body, headers=aine.h).json()
    assert (me["name"], me["area"], me["phone"]) == ("Áine's", "Smithfield", "01 555 0100")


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


def test_export_never_includes_the_pass_code(client, agreed):
    aine, candles, deal_id = agreed
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    client.post(f"/api/deals/{deal_id}/approve", headers=candles.h)
    [deal] = client.get("/api/me/export", headers=aine.h).json()["deals"]
    assert deal["status"] == "paid" and "pass_code" not in deal
