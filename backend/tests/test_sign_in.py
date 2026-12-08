import pytest

EMAIL = "aine@cafe.example"
PASSWORD = "harbour-lantern-42"


@pytest.fixture
def registered(client):
    body = {"email": EMAIL, "password": PASSWORD, "name": "Áine's Café", "area": "Stoneybatter"}
    return client.post("/api/auth/register", json=body).json()


def sign_in(client, password=PASSWORD, email=EMAIL):
    return client.post("/api/auth/login", json={"email": email, "password": password})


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
