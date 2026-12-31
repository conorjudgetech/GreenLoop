import os
import unicodedata
from concurrent.futures import ThreadPoolExecutor

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite://")
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["GEOCODER_URL"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import Base, engine, get_db, make_engine
from app.main import app


class Inline:
    def submit(self, work, *args):
        work(*args)


@pytest.fixture(autouse=True)
def pushes(monkeypatch):
    from app import push

    sent = []
    monkeypatch.setattr(push, "pool", Inline())
    monkeypatch.setattr(
        push, "send", lambda endpoint, p256dh, auth, note: sent.append((endpoint, note)) or 201
    )
    return sent


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


PASSWORD = "harbour-lantern-demo-42"


@pytest.fixture(autouse=True)
def no_failed_logins():
    from app import auth

    auth.failed_logins.clear()


@pytest.fixture
def signup(client):
    def make(name="Áine's Café", area="Stoneybatter", kind="business", **rules):
        plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
        email = "".join(c for c in plain if c.isalnum()) + "@test.example"
        body = {"email": email, "password": PASSWORD, "name": name, "kind": kind, "area": area}
        r = client.post("/api/auth/register", json=body)
        assert r.status_code == 201, r.text
        headers = {"Authorization": f"Bearer {r.json()['token']}"}
        if rules:
            current = client.get("/api/rules", headers=headers).json()
            assert client.put("/api/rules", json={**current, **rules}, headers=headers).is_success
        return type("Party", (), {"h": headers, "email": email, **r.json()["business"]})

    return make


JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture
def listing(client):
    def make(party, text="12 keep cups", publish=True, **changes):
        r = client.post("/api/listings/draft", data={"text": text}, headers=party.h)
        assert r.status_code == 201, r.text
        item = r.json()["drafts"][0]
        if changes:
            item = client.patch(f"/api/listings/{item['id']}", json=changes, headers=party.h).json()
        if not publish:
            return item
        r = client.post(f"/api/listings/{item['id']}/publish", headers=party.h)
        assert r.status_code == 200, r.text
        return r.json()

    return make


@pytest.fixture
def db():
    from app.db import SessionLocal

    with SessionLocal() as session:
        yield session


@pytest.fixture
def want(client):
    def make(party, text, category="packaging_containers", max_price_cents=500):
        body = {"text": text, "category": category, "max_price_cents": max_price_cents}
        r = client.post("/api/wants", json=body, headers=party.h)
        assert r.status_code == 201, r.text
        return r.json()

    return make


JARS = "glass jars or cups for candle making, 200 to 300 ml"


@pytest.fixture
def demo(signup, want):
    aine = signup()
    candles = signup("Liberties Candle Co", "The Liberties", monthly_budget_cents=6000)
    want(candles, JARS)
    return aine, candles


@pytest.fixture
def agreed(demo, listing):
    aine, candles = demo
    published = listing(aine)
    return aine, candles, published["deals"][0]["id"]


@pytest.fixture
def file_db(tmp_path):
    if os.environ.get("TEST_DATABASE_URL"):
        yield
        return
    file_engine = make_engine(f"sqlite:///{tmp_path / 'race.db'}")
    Base.metadata.create_all(file_engine)
    sessions = sessionmaker(file_engine, expire_on_commit=False)

    def file_session():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = file_session
    yield
    app.dependency_overrides.clear()


def at_once(*calls):
    with ThreadPoolExecutor(len(calls)) as pool:
        return [future.result() for future in [pool.submit(call) for call in calls]]
