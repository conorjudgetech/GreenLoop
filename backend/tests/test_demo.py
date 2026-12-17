from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app import signals
from app.ai import DUBLIN
from app.config import settings
from app.models import Business, Deal, Listing, Passkey
from app.seed import PASSWORD, seed

KEY = {"x-reset-key": "reset-key-1"}


@pytest.fixture
def demo_mode(db, monkeypatch):
    seed(db)
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "reset_key", "reset-key-1")


def businesses(db):
    return db.scalar(select(func.count(Business.id)))


def counts(db):
    return [db.scalar(select(func.count(table.id))) for table in (Business, Listing, Deal)]


def test_reset_puts_the_demo_data_back_to_the_start(client, db, signup, listing, demo_mode):
    seeded = counts(db)
    listing(signup("Ringsend Upholstery", "Ringsend"))
    assert counts(db) != seeded
    assert client.post("/api/demo/reset", headers=KEY).json() == {"status": "reset", "cards": 10}
    assert counts(db) == seeded


def test_after_a_reset_the_till_is_left_alone_until_tomorrows_closing_time(client, db, demo_mode):
    signals.checked_on.clear()
    client.post("/api/demo/reset", headers=KEY)
    tonight = datetime.now(DUBLIN).replace(hour=23, minute=30)
    assert signals.check_at_close(db, tonight) == []
    assert [found.item for found in signals.check_at_close(db, tonight + timedelta(days=1))]


def test_a_device_signed_in_before_a_reset_stays_signed_in(client, demo_mode):
    login = {"email": "aine@greenloop.example", "password": PASSWORD}
    token = client.post("/api/auth/login", json=login).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/demo/reset", headers=KEY)
    assert client.get("/api/me", headers=headers).json()["name"] == "Áine's Café"


@pytest.mark.parametrize(
    "address, kept", [("/api/demo/reset", 1), ("/api/demo/reset?forget_passkeys=true", 0)]
)
def test_reset_keeps_the_passkeys_unless_asked_to_forget_them(client, db, demo_mode, address, kept):
    aine_id = db.scalar(select(Business.id).where(Business.email == "aine@greenloop.example"))
    db.add(
        Passkey(business_id=aine_id, credential_id="on-the-ipad", public_key=b"key", label="iPad")
    )
    db.commit()
    assert client.post(address, headers=KEY).status_code == 200
    assert db.scalar(select(func.count(Passkey.id))) == kept


@pytest.mark.parametrize(
    "headers", [{}, {"x-reset-key": "reset-key-2"}, {"x-reset-key": "clé".encode()}]
)
def test_reset_refuses_a_missing_or_wrong_key(client, db, signup, demo_mode, headers):
    signup("Ringsend Upholstery", "Ringsend")
    r = client.post("/api/demo/reset", headers=headers)
    assert (r.status_code, r.json()["error"]["code"]) == (401, "bad_reset_key")
    assert businesses(db) == 27


@pytest.mark.parametrize("setting, value", [("demo_mode", False), ("reset_key", "")])
def test_there_is_no_reset_outside_demo_mode_or_without_a_key(
    client, db, signup, demo_mode, monkeypatch, setting, value
):
    signup("Ringsend Upholstery", "Ringsend")
    monkeypatch.setattr(settings, setting, value)
    r = client.post("/api/demo/reset", headers={"x-reset-key": settings.reset_key})
    assert r.status_code == 404
    assert r.json() == client.post("/api/nowhere").json()
    assert businesses(db) == 27
