import pytest
from sqlalchemy import select

from app import ai, signals
from app.config import settings
from app.models import Connection

SNAPSHOT = {
    "items": [
        {"name": "Scones", "category": "Bakery", "quantity": 5},
        {"name": "Mugs", "category": "Retail", "quantity": 6},
        {"name": "Cups", "category": "Retail", "quantity": 4},
        {"name": "Bread", "category": "Bakery", "quantity": 0},
    ],
    "sold": {"Scones": 30, "Cups": 2},
}


def connect(client, party):
    url = client.post("/api/connections/square/start", headers=party.h).json()["url"]
    return client.get(url, follow_redirects=False)


def sync(client, party):
    return client.post("/api/connections/square/sync", headers=party.h)


def suggestions(client, party):
    return client.get("/api/today", headers=party.h).json()["suggestions"]


def test_perishables_left_at_close_and_slow_sellers_are_noticed():
    assert signals.square_rules(SNAPSHOT, at_close=True) == [
        ("Scones", 5, "left_at_close"),
        ("Mugs", 6, "not_selling"),
    ]


def test_before_closing_only_slow_sellers_are_noticed():
    assert signals.square_rules(SNAPSHOT, at_close=False) == [("Mugs", 6, "not_selling")]


def test_simulated_square_connects_through_the_callback(client, signup):
    aine = signup()
    r = connect(client, aine)
    assert r.status_code == 303 and r.headers["location"].endswith("/settings?square=connected")
    [connection] = client.get("/api/connections", headers=aine.h).json()
    assert connection["provider"] == "square" and "access_token" not in connection


def test_a_forged_state_does_not_connect(client, signup):
    r = client.get("/api/connections/square/callback?code=x&state=forged", follow_redirects=False)
    assert r.headers["location"].endswith("/settings?square=failed")


def test_live_square_start_sends_the_owner_to_square(client, signup, monkeypatch):
    monkeypatch.setattr(settings, "square_mode", "live")
    monkeypatch.setattr(settings, "square_app_id", "sq0idp-test")
    url = client.post("/api/connections/square/start", headers=signup().h).json()["url"]
    assert url.startswith(f"{settings.square_base_url}/oauth2/authorize?client_id=sq0idp-test")
    assert "ORDERS_READ" in url


def test_live_callback_exchanges_the_code_for_a_token(client, db, signup, monkeypatch):
    aine = signup()
    start = client.post("/api/connections/square/start", headers=aine.h).json()["url"]
    monkeypatch.setattr(settings, "square_mode", "live")
    sent = {}

    def fake_call(path, token=None, body=None):
        sent.update(path=path, body=body)
        return {"access_token": "EAAA-live"}

    monkeypatch.setattr(signals, "square_call", fake_call)
    client.get(start.replace("code=simulated", "code=abc"), follow_redirects=False)
    assert sent["path"] == "/oauth2/token" and sent["body"]["code"] == "abc"
    assert db.scalar(select(Connection.access_token)) == "EAAA-live"


def test_sync_needs_a_connection(client, signup):
    r = sync(client, signup())
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_connected"


def test_live_sync_reads_catalogue_stock_and_sales(client, signup, monkeypatch):
    aine = signup()
    connect(client, aine)
    monkeypatch.setattr(settings, "square_mode", "live")
    pages = {
        "/v2/catalog/list?types=ITEM,CATEGORY": {
            "objects": [
                {"type": "CATEGORY", "id": "c1", "category_data": {"name": "Bakery"}},
                {
                    "type": "ITEM",
                    "id": "i1",
                    "item_data": {
                        "name": "Scones",
                        "categories": [{"id": "c1"}],
                        "variations": [{"id": "v1"}],
                    },
                },
                {
                    "type": "ITEM",
                    "id": "i2",
                    "item_data": {"name": "Tote bags", "variations": [{"id": "v2"}]},
                },
            ]
        },
        "/v2/inventory/counts/batch-retrieve": {
            "counts": [
                {"catalog_object_id": "v1", "quantity": "5"},
                {"catalog_object_id": "v2", "quantity": "9"},
            ]
        },
        "/v2/locations": {"locations": [{"id": "L1"}]},
        "/v2/orders/search": {
            "orders": [{"line_items": [{"catalog_object_id": "v1", "quantity": "12"}]}]
        },
    }
    monkeypatch.setattr(signals, "square_call", lambda path, token=None, body=None: pages[path])
    found = [(s["item"], s["quantity"], s["reason"]) for s in sync(client, aine).json()]
    assert ("Tote bags", 9, "not_selling") in found
    assert ("Scones", 5, "not_selling") not in found


def test_live_sync_failure_is_reported_plainly(client, signup, monkeypatch):
    aine = signup()
    connect(client, aine)
    monkeypatch.setattr(settings, "square_mode", "live")

    def down(*args, **kwargs):
        raise signals.httpx.ConnectError("down")

    monkeypatch.setattr(signals, "square_call", down)
    assert sync(client, aine).json()["error"]["code"] == "square_failed"


def test_suggestions_belong_to_their_business(client, signup):
    aine = signup()
    connect(client, aine)
    found = sync(client, aine).json()[0]
    other = signup("Ringsend Upholstery", "Ringsend")
    assert client.post(f"/api/signals/{found['id']}/list", headers=other.h).status_code == 403


@pytest.fixture
def device_key(monkeypatch):
    monkeypatch.setattr(settings, "device_key", "bin-key-1")
    return {"X-Device-Key": "bin-key-1"}


GROUNDS = {"weight_kg": 2.1, "item": "Spent coffee grounds"}


def test_a_full_bin_is_listed_without_asking_a_model_even_when_the_ai_is_live(
    client, signup, device_key, monkeypatch
):
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(ai, "ask", lambda *args, **kwargs: pytest.fail("a model was asked"))
    aine = signup(bin_full_kg=2, auto_list_signals=True)
    client.post(
        "/api/devices/readings", json={"business_id": aine.id, **GROUNDS}, headers=device_key
    )
    candles = signup("Liberties Candle Co", "The Liberties")
    [seen] = client.get("/api/listings", headers=candles.h).json()
    assert (seen["title"], seen["category"], seen["price_cents"], seen["ai_model"]) == (
        "Spent coffee grounds",
        "horticulture_organic",
        0,
        ai.SIMULATED,
    )


def test_a_reading_for_an_unknown_email_is_not_found(client, device_key):
    body = {"business_email": "nobody@greenloop.example", "weight_kg": 24.4}
    r = client.post("/api/devices/readings", json=body, headers=device_key)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_a_reading_must_name_its_business(client, device_key):
    r = client.post("/api/devices/readings", json={"weight_kg": 24.4}, headers=device_key)
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_business"


@pytest.mark.parametrize("key", ["wrong", "clé".encode()])
def test_readings_need_the_device_key(client, signup, device_key, key):
    body = {"business_id": signup().id, "weight_kg": 30}
    r = client.post("/api/devices/readings", json=body, headers={"X-Device-Key": key})
    assert r.status_code == 401 and r.json()["error"]["code"] == "bad_device_key"


def test_live_sync_sorts_the_order_search_by_the_closed_at_it_filters_on(
    client, signup, monkeypatch
):
    aine = signup()
    connect(client, aine)
    monkeypatch.setattr(settings, "square_mode", "live")
    sent = []

    def call(path, token=None, body=None):
        if path == "/v2/orders/search":
            sent.append(body)
        return {"/v2/locations": {"locations": [{"id": "L1"}]}}.get(path, {})

    monkeypatch.setattr(signals, "square_call", call)
    sync(client, aine)
    [search] = sent
    assert search["query"]["sort"] == {"sort_field": "CLOSED_AT"}
    assert "closed_at" in search["query"]["filter"]["date_time_filter"]
