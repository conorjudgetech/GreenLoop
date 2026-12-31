import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app import ai, signals
from app.config import settings
from app.db import ApiError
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


def test_simulated_sync_suggests_the_croissants_left_at_close_once(client, signup):
    aine = signup()
    connect(client, aine)
    found = sync(client, aine).json()
    assert [(s["item"], s["reason"]) for s in found] == [("Croissants", "left_at_close")]
    assert sync(client, aine).json() == []
    assert len(suggestions(client, aine)) == 1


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


def test_listing_a_suggestion_makes_a_draft_from_square(client, signup):
    aine = signup()
    connect(client, aine)
    croissants = sync(client, aine).json()[0]
    body = client.post(f"/api/signals/{croissants['id']}/list", headers=aine.h).json()
    [draft] = body["drafts"]
    assert (draft["title"], draft["unit"], draft["source"]) == ("Croissants", "lot", "square")
    assert draft["category"] == "food_beverage"
    assert draft["description"].startswith("About 8 croissants.")
    assert suggestions(client, aine) == []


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


def test_a_heavy_bin_reading_suggests_a_listing_once(client, signup, device_key):
    aine = signup()
    body = {"business_id": aine.id, "weight_kg": 24.4}
    assert client.post("/api/devices/readings", json=body, headers=device_key).status_code == 202
    client.post("/api/devices/readings", json=body, headers=device_key)
    [found] = suggestions(client, aine)
    assert (found["source"], found["reason"], found["quantity"]) == ("sensor", "bin_full", 24)


def test_a_light_bin_reading_suggests_nothing(client, signup, device_key):
    aine = signup()
    body = {"business_id": aine.id, "weight_kg": 3}
    client.post("/api/devices/readings", json=body, headers=device_key)
    assert suggestions(client, aine) == []


def test_a_waiting_suggestion_counts_among_what_needs_the_owner(client, signup, device_key):
    aine = signup()
    body = {"business_id": aine.id, "weight_kg": 24.4}
    client.post("/api/devices/readings", json=body, headers=device_key)
    said = client.post("/api/say", json={"text": "What needs me?"}, headers=aine.h).json()
    assert said["text"].startswith("Needs you: 1.")


GROUNDS = {"weight_kg": 2.1, "item": "Spent coffee grounds"}


def test_the_owner_sets_when_a_bin_counts_as_full(client, signup, device_key):
    aine = signup(bin_full_kg=2)
    body = {"business_id": aine.id, **GROUNDS}
    client.post("/api/devices/readings", json=body, headers=device_key)
    [found] = suggestions(client, aine)
    assert (found["item"], found["quantity"], found["unit"]) == ("Spent coffee grounds", 2, "kg")


def test_a_full_bin_lists_itself_when_the_rule_says_so(client, signup, device_key):
    aine = signup(bin_full_kg=2, auto_list_signals=True)
    body = {"business_id": aine.id, **GROUNDS}
    client.post("/api/devices/readings", json=body, headers=device_key)
    client.post("/api/devices/readings", json=body, headers=device_key)
    assert suggestions(client, aine) == []
    candles = signup("Liberties Candle Co", "The Liberties")
    [seen] = client.get("/api/listings", headers=candles.h).json()
    assert (seen["title"], seen["status"], seen["source"]) == (
        "Spent coffee grounds",
        "live",
        "sensor",
    )


def test_a_reading_repeated_while_the_agents_are_still_talking_lists_once(
    client, file_db, signup, device_key, monkeypatch
):
    aine = signup(bin_full_kg=2, auto_list_signals=True)
    body = {"business_id": aine.id, **GROUNDS}
    repeats = []

    def slow_talks(db, listing):
        again = client.post("/api/devices/readings", json=body, headers=device_key)
        repeats.append(again.status_code)
        return []

    monkeypatch.setattr(signals, "after_publish", slow_talks)
    assert client.post("/api/devices/readings", json=body, headers=device_key).status_code == 202
    assert repeats == [202]
    candles = signup("Liberties Candle Co", "The Liberties")
    assert len(client.get("/api/listings", headers=candles.h).json()) == 1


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


def test_a_reading_can_name_its_business_by_sign_in_email(client, signup, device_key):
    aine = signup()
    email = client.get("/api/me", headers=aine.h).json()["email"]
    body = {"business_email": f" {email.upper()} ", "weight_kg": 24.4}
    assert client.post("/api/devices/readings", json=body, headers=device_key).status_code == 202
    [found] = suggestions(client, aine)
    assert found["quantity"] == 24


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


def test_a_listing_from_a_bin_carries_the_bin_name(client, signup, device_key):
    aine = signup(bin_full_kg=2)
    body = {"business_id": aine.id, "bin": "Bin 2", **GROUNDS}
    client.post("/api/devices/readings", json=body, headers=device_key)
    [found] = suggestions(client, aine)
    [draft] = client.post(f"/api/signals/{found['id']}/list", headers=aine.h).json()["drafts"]
    assert draft["origin"] == {"kind": "bin", "name": "Bin 2"}


def test_a_bin_that_gives_no_name_is_bin_1(client, signup, device_key):
    aine = signup(bin_full_kg=2, auto_list_signals=True)
    body = {"business_id": aine.id, **GROUNDS}
    client.post("/api/devices/readings", json=body, headers=device_key)
    [listing] = client.get("/api/listings", headers=signup("Tern Roasters").h).json()
    assert listing["origin"] == {"kind": "bin", "name": "Bin 1"}


def test_a_listing_from_the_till_names_no_one(client, signup):
    aine = signup()
    connect(client, aine)
    sync(client, aine)
    croissants = next(s for s in suggestions(client, aine) if s["item"] == "Croissants")
    [draft] = client.post(f"/api/signals/{croissants['id']}/list", headers=aine.h).json()["drafts"]
    assert draft["origin"] == {"kind": "till", "name": ""}


def test_the_owner_sets_a_closing_time(client, signup):
    aine = signup()
    r = client.patch("/api/me", json={"closes_at": "18:00"}, headers=aine.h)
    assert r.json()["closes_at"] == "18:00"
    assert client.patch("/api/me", json={"closes_at": "6pm"}, headers=aine.h).status_code == 422


def test_the_till_is_checked_once_at_closing_time_without_the_button(client, signup, db):
    from datetime import UTC, datetime

    aine = signup()
    connect(client, aine)
    client.patch("/api/me", json={"closes_at": "18:00"}, headers=aine.h)
    signals.checked_on.clear()
    before = datetime(2026, 12, 14, 17, 59, tzinfo=UTC)
    after = datetime(2026, 12, 14, 18, 1, tzinfo=UTC)
    assert signals.check_at_close(db, before) == []
    found = signals.check_at_close(db, after)
    assert ("Croissants", "left_at_close") in {(s.item, s.reason) for s in found}
    assert signals.check_at_close(db, after) == []
    assert any(s["item"] == "Croissants" for s in suggestions(client, aine))


def test_a_till_with_no_closing_time_waits_for_the_button(client, signup, db):
    from datetime import UTC, datetime

    aine = signup()
    connect(client, aine)
    signals.checked_on.clear()
    assert signals.check_at_close(db, datetime(2026, 12, 14, 23, 0, tzinfo=UTC)) == []
    assert sync(client, aine).status_code == 200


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


def test_a_bin_that_sends_a_reading_is_listed_with_its_name_once(client, signup, device_key):
    aine = signup()
    body = {"business_id": aine.id, "weight_kg": 1, "bin": "Bin 2"}
    client.post("/api/devices/readings", json=body, headers=device_key)
    client.post("/api/devices/readings", json=body, headers=device_key)
    [found] = client.get("/api/connections", headers=aine.h).json()
    assert (found["provider"], found["name"], found["status"]) == ("bin", "Bin 2", "connected")


@pytest.mark.parametrize(("kind", "name"), [("bin", "Back door bin"), ("system", "Stock system")])
def test_a_device_added_by_its_owner_gets_its_own_key_and_reports_with_it(
    client, signup, kind, name
):
    aine = signup(bin_full_kg=2)
    body = {"kind": kind, "name": name}
    added = client.post("/api/connections/devices", json=body, headers=aine.h)
    assert added.status_code == 201 and "access_token" not in added.json()
    key = {"X-Device-Key": added.json()["key"]}
    assert client.post("/api/devices/readings", json=GROUNDS, headers=key).status_code == 202
    [found] = suggestions(client, aine)
    [draft] = client.post(f"/api/signals/{found['id']}/list", headers=aine.h).json()["drafts"]
    assert draft["origin"] == {"kind": "bin", "name": name}
    [listed] = client.get("/api/connections", headers=aine.h).json()
    assert listed["provider"] == kind and "key" not in listed and "access_token" not in listed


def test_the_key_of_a_bin_that_was_removed_is_refused(client, signup):
    aine = signup(bin_full_kg=2)
    added = client.post("/api/connections/devices", json={"name": "Bin 3"}, headers=aine.h).json()
    removed = client.delete(f"/api/connections/devices/{added['id']}", headers=aine.h)
    assert removed.status_code == 204
    r = client.post("/api/devices/readings", json=GROUNDS, headers={"X-Device-Key": added["key"]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "bad_device_key"
    assert suggestions(client, aine) == []


def test_an_owner_cannot_remove_another_owners_bin(client, signup):
    aine, other = signup(), signup("Tern Roasters")
    added = client.post("/api/connections/devices", json={"name": "Bin 1"}, headers=aine.h).json()
    r = client.delete(f"/api/connections/devices/{added['id']}", headers=other.h)
    assert r.status_code == 404
    assert len(client.get("/api/connections", headers=aine.h).json()) == 1


def test_a_reading_with_no_key_at_all_is_refused(client, signup, device_key):
    r = client.post("/api/devices/readings", json={"business_id": signup().id, "weight_kg": 30})
    assert r.status_code == 401


def croissants(client, aine):
    connect(client, aine)
    sync(client, aine)
    return next(s for s in suggestions(client, aine) if s["item"] == "Croissants")


def test_croissants_left_at_close_are_offered_as_bags_of_two(client, signup):
    offer = croissants(client, signup())["bag"]
    assert (offer["title"], offer["quantity"]) == ("Croissant bag", 4)
    assert (offer["price_cents"], offer["worth_cents"]) == (200, 600)
    assert offer["collect_to"] > offer["collect_from"]


def test_a_slow_seller_is_not_offered_as_bags(client, signup, monkeypatch):
    monkeypatch.setattr(signals, "SIMULATED_SQUARE", SNAPSHOT)
    aine = signup()
    connect(client, aine)
    sync(client, aine)
    mugs = next(s for s in suggestions(client, aine) if s["item"] == "Mugs")
    assert mugs["bag"] is None
    assert client.post(f"/api/signals/{mugs['id']}/bag", headers=aine.h).status_code == 409


def test_approving_the_bags_opens_them_to_the_public_and_clears_the_card(client, signup):
    aine = signup()
    found = croissants(client, aine)
    r = client.post(f"/api/signals/{found['id']}/bag", headers=aine.h)
    assert r.status_code == 201 and r.json()["quantity"] == 4
    [bag] = client.get("/api/public/bags").json()
    assert (bag["title"], bag["left"], bag["open"]) == ("Croissant bag", 4, True)
    assert all(s["id"] != found["id"] for s in suggestions(client, aine))
    assert client.post(f"/api/signals/{found['id']}/bag", headers=aine.h).status_code == 409


def test_a_call_to_square_carries_its_version_the_token_and_the_body(monkeypatch):
    calls = []

    def request(method, url, json=None, headers=None, timeout=None):
        calls.append((method, url, json, headers))
        return httpx.Response(200, json={"ok": True}, request=httpx.Request(method, url))

    monkeypatch.setattr(signals.httpx, "request", request)
    assert signals.square_call("/v2/locations", "EAAA") == {"ok": True}
    assert signals.square_call("/oauth2/token", None, {"code": "abc"}) == {"ok": True}
    [(read, url, nothing, signed), (write, _, body, unsigned)] = calls
    assert (read, url, nothing) == ("GET", f"{settings.square_base_url}/v2/locations", None)
    assert signed == {"Square-Version": signals.SQUARE_VERSION, "Authorization": "Bearer EAAA"}
    assert (write, body) == ("POST", {"code": "abc"}) and "Authorization" not in unsigned


def test_an_answer_square_refuses_is_an_error(monkeypatch):
    def request(method, url, **kwargs):
        return httpx.Response(401, request=httpx.Request(method, url))

    monkeypatch.setattr(signals.httpx, "request", request)
    with pytest.raises(httpx.HTTPStatusError):
        signals.square_call("/v2/locations", "expired")


def test_a_till_with_more_than_a_page_is_read_to_the_end(monkeypatch):
    def item(n):
        data = {"name": f"Item {n}", "variations": [{"id": f"v{n}"}]}
        return {"type": "ITEM", "id": f"i{n}", "item_data": data}

    def call(path, token=None, body=None):
        if path == "/v2/locations":
            return {"locations": [{"id": "L1"}]}
        first = "cursor=" not in path and "cursor" not in (body or {})
        n = 1 if first else 2
        line = {"catalog_object_id": f"v{n}", "quantity": str(n)}
        page = {"objects": [item(n)], "counts": [line], "orders": [{"line_items": [line]}]}
        return page | ({"cursor": "next"} if first else {})

    monkeypatch.setattr(signals, "square_call", call)
    found = signals.live_square("EAAA")
    assert [(i["name"], i["quantity"]) for i in found["items"]] == [("Item 1", 1), ("Item 2", 2)]
    assert found["sold"] == {"Item 1": 1, "Item 2": 2}


def test_one_till_that_does_not_answer_at_closing_does_not_stop_the_next(
    client, signup, db, monkeypatch
):
    cafes = [signup(name) for name in ("First Café", "Second Café")]
    for cafe in cafes:
        connect(client, cafe)
        client.patch("/api/me", json={"closes_at": "18:00"}, headers=cafe.h)
    signals.checked_on.clear()
    real, asked = signals.check_till, []

    def check(session, business, connection, at_close):
        asked.append(business.name)
        if len(asked) == 1:
            raise ApiError(502, "square_failed", "Square did not answer.")
        return real(session, business, connection, at_close=at_close)

    monkeypatch.setattr(signals, "check_till", check)
    found = signals.check_at_close(db, datetime(2026, 12, 14, 18, 1, tzinfo=UTC))
    assert len(asked) == 2 and found and {s.business_id for s in found} <= {c.id for c in cafes}


def test_the_closing_time_is_looked_at_again_and_again(monkeypatch):
    looks = []

    def check(db, now):
        looks.append(now)
        if len(looks) == 3:
            raise TimeoutError

    monkeypatch.setattr(signals, "WATCH_SECONDS", 0)
    monkeypatch.setattr(signals, "check_at_close", check)
    with pytest.raises(TimeoutError):
        asyncio.run(signals.watch_closing_time())
    assert len(looks) == 3
