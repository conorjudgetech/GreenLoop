from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app import auth
from app.config import settings
from app.models import utcnow

EMAIL = "aine@cafe.example"
PASSWORD = "harbour-lantern-42"


@pytest.fixture
def registered(client):
    body = {"email": EMAIL, "password": PASSWORD, "name": "Áine's Café", "area": "Stoneybatter"}
    return client.post("/api/auth/register", json=body).json()


def sign_in(client, password=PASSWORD, email=EMAIL):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def me(client, token):
    return client.get("/api/me", headers={"Authorization": f"Bearer {token}"})


def test_signing_in_returns_the_business(client, registered):
    response = sign_in(client)

    assert response.status_code == 200
    assert response.json()["business"] == registered["business"]


def test_the_email_can_be_typed_in_any_case(client, registered):
    assert sign_in(client, email=EMAIL.upper()).status_code == 200


@pytest.mark.parametrize(
    ("email", "password"),
    [
        (EMAIL, "wrong-password"),
        (EMAIL, "é" * 37),
        ("nobody@cafe.example", PASSWORD),
    ],
)
def test_a_wrong_email_or_password_gets_the_same_reply(client, registered, email, password):
    response = sign_in(client, password, email)

    assert response.status_code == 401
    assert response.json() == {
        "error": {"code": "wrong_login", "message": "That email and password do not match."}
    }


def test_signing_in_returns_a_token_for_the_business(client, registered):
    token = sign_in(client).json()["token"]

    assert me(client, token).json() == registered["business"]


def test_registering_signs_the_business_in(client, registered):
    assert me(client, registered["token"]).json() == registered["business"]


def test_a_token_lasts_seven_days(client, registered):
    claims = jwt.decode(registered["token"], settings.jwt_secret, algorithms=["HS256"])
    time_left = datetime.fromtimestamp(claims["exp"], UTC) - utcnow()

    assert timedelta(days=6, hours=23) < time_left <= timedelta(days=7)


def test_me_needs_a_token(client):
    response = client.get("/api/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_signed_in"


def test_me_refuses_a_token_it_cannot_trust(client, registered):
    business_id = registered["business"]["id"]
    expired = jwt.encode(
        {"sub": business_id, "exp": utcnow() - timedelta(minutes=1)},
        settings.jwt_secret,
        algorithm="HS256",
    )
    forged = jwt.encode(
        {"sub": business_id, "exp": utcnow() + timedelta(days=1)},
        "another-secret-of-at-least-32-bytes",
        algorithm="HS256",
    )
    unknown_business = auth.make_token("no-such-business")

    for token in ("nonsense", expired, forged, unknown_business):
        response = me(client, token)

        assert response.status_code == 401
        assert response.json()["error"]["code"] == "not_signed_in"
