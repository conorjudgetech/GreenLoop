from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import auth
from app.config import settings
from app.db import get_session
from app.main import app
from app.models import Base


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    monkeypatch.setattr(settings, "bcrypt_rounds", 4)


@pytest.fixture(autouse=True)
def no_failed_logins():
    auth.failed_logins.clear()


# Source: https://sqlmodel.tiangolo.com/tutorial/fastapi/tests/#pytest-fixtures
@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


# Source: https://sqlmodel.tiangolo.com/tutorial/fastapi/tests/#client-fixture
@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


PASSWORD = "harbour-lantern-42"


@pytest.fixture
def signup(client):
    def make(name="Áine's Café", area="Stoneybatter", kind="business", **rules):
        email = "".join(c for c in name.lower() if c.isalnum()) + "@test.example"
        body = {"email": email, "password": PASSWORD, "name": name, "kind": kind, "area": area}
        response = client.post("/api/auth/register", json=body)
        assert response.status_code == 201, response.text
        headers = {"Authorization": f"Bearer {response.json()['token']}"}
        if rules:
            current = client.get("/api/rules", headers=headers).json()
            assert client.put("/api/rules", json={**current, **rules}, headers=headers).is_success
        return SimpleNamespace(h=headers, **response.json()["business"])

    return make


JARS = "glass jars or cups for candle making, 200 to 300 ml"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture
def listing(client):
    def make(party, text="12 keep cups", publish=True, **changes):
        response = client.post("/api/listings/draft", data={"text": text}, headers=party.h)
        assert response.status_code == 201, response.text
        item = response.json()["drafts"][0]
        if changes:
            url = f"/api/listings/{item['id']}"
            item = client.patch(url, json=changes, headers=party.h).json()
        if not publish:
            return item
        response = client.post(f"/api/listings/{item['id']}/publish", headers=party.h)
        assert response.status_code == 200, response.text
        return response.json()

    return make


@pytest.fixture
def want(client):
    def make(party, text, category="packaging_containers", max_price_cents=500):
        body = {"text": text, "category": category, "max_price_cents": max_price_cents}
        response = client.post("/api/wants", json=body, headers=party.h)
        assert response.status_code == 201, response.text
        return response.json()

    return make


@pytest.fixture
def demo(signup, want):
    aine = signup(agent_on=True)
    candles = signup(
        "Liberties Candle Co", "The Liberties", agent_on=True, monthly_budget_cents=6000
    )
    want(candles, JARS)
    return aine, candles


@pytest.fixture
def agreed(demo, listing):
    aine, candles = demo
    return aine, candles, listing(aine)["deals"][0]["id"]
