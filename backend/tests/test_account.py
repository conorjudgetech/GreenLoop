import jwt
import pytest

from app.auth import check_password, hash_password
from app.config import settings
from tests.conftest import PASSWORD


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
