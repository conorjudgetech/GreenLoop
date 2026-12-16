from datetime import timedelta

import pytest

from app.db import utcnow


def window(hours=1):
    start = utcnow() + timedelta(hours=hours)
    end = start + timedelta(minutes=30)
    return {"collect_from": start.isoformat(), "collect_to": end.isoformat()}


@pytest.fixture
def bag(client, signup):
    def make(party=None, **changes):
        party = party or signup()
        body = {"title": "Pastries and a sandwich", "price_cents": 400, "worth_cents": 1200}
        body |= {"quantity": 3, **window(), **changes}
        r = client.post("/api/bags", json=body, headers=party.h)
        assert r.status_code == 201, r.text
        return party, r.json()

    return make


def test_a_business_puts_out_a_bag_saying_what_is_in_it(bag):
    _, made = bag()
    assert made["title"] == "Pastries and a sandwich" and made["status"] == "open"
    assert (made["price_cents"], made["worth_cents"], made["quantity"]) == (400, 1200, 3)
    assert (made["reserved"], made["left"], made["collected"]) == (0, 3, 0)


def test_a_bag_needs_what_is_in_it(client, signup):
    body = {"price_cents": 400, "worth_cents": 1200, "quantity": 3, **window()}
    assert client.post("/api/bags", json=body, headers=signup().h).status_code == 422
    body["title"] = ""
    assert client.post("/api/bags", json=body, headers=signup("Dara's Deli").h).status_code == 422


@pytest.mark.parametrize(
    "changes",
    [
        {"worth_cents": 300},
        {"price_cents": 40},
        {"quantity": 0},
        {"collect_to": (utcnow() + timedelta(minutes=10)).isoformat()},
        {"collect_from": "2026-12-08T17:30:00", "collect_to": "2026-12-08T18:00:00"},
    ],
)
def test_a_bag_needs_a_fair_price_a_quantity_and_a_window_that_makes_sense(client, signup, changes):
    body = {
        "title": "Bread",
        "price_cents": 400,
        "worth_cents": 1200,
        "quantity": 3,
        **window(),
        **changes,
    }
    assert client.post("/api/bags", json=body, headers=signup().h).status_code == 422


def test_a_bag_whose_window_has_passed_is_refused(client, signup):
    start = utcnow() - timedelta(hours=2)
    body = {
        "title": "Pastries and a sandwich",
        "price_cents": 400,
        "worth_cents": 1200,
        "quantity": 3,
        "collect_from": start.isoformat(),
        "collect_to": (start + timedelta(minutes=30)).isoformat(),
    }
    r = client.post("/api/bags", json=body, headers=signup().h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "window_over"


def test_putting_out_a_bag_needs_a_sign_in(client):
    body = {"title": "Bread", "price_cents": 400, "worth_cents": 1200, "quantity": 3, **window()}
    assert client.post("/api/bags", json=body).status_code == 401


def test_only_the_owner_closes_or_reads_a_bag(client, signup, bag):
    _, made = bag()
    other = signup("Oxlip Bakery", "Temple Bar")
    assert client.post(f"/api/bags/{made['id']}/close", headers=other.h).status_code == 403
    assert client.get(f"/api/bags/{made['id']}", headers=other.h).status_code == 403
