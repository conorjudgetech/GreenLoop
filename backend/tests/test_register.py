import pytest
from sqlalchemy import select

from app.auth import check_password
from app.models import Business

BODY = {
    "email": "aine@cafe.example",
    "password": "harbour-lantern-42",
    "name": "Áine's Café",
    "area": "Stoneybatter",
}


def test_registering_returns_the_new_business(client):
    response = client.post("/api/auth/register", json=BODY)

    assert response.status_code == 201
    business = response.json()["business"]
    assert business.keys() == {"id", "email", "name", "kind", "area"}
    assert business["name"] == "Áine's Café"
    assert business["kind"] == "business"


def test_the_password_is_stored_as_a_hash(client, session):
    client.post("/api/auth/register", json=BODY)

    password_hash = session.scalar(select(Business.password_hash))
    assert password_hash != BODY["password"]
    assert check_password(BODY["password"], password_hash)


def test_an_email_can_only_register_once(client):
    client.post("/api/auth/register", json=BODY)

    response = client.post("/api/auth/register", json={**BODY, "email": "AINE@cafe.example"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize(
    ("password", "status"),
    [("1234567", 422), ("12345678", 201), ("é" * 36, 201), ("é" * 37, 422)],
)
def test_a_password_is_8_characters_to_72_bytes(client, password, status):
    response = client.post("/api/auth/register", json={**BODY, "password": password})

    assert response.status_code == status
