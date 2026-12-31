import httpx
import pytest

from app import couriers
from app.config import settings
from app.models import AREAS, km_between

QUOTE = (
    200,
    {
        "success": True,
        "data": {
            "price_net": {"amount": 8.0, "currency": "GBP"},
            "price_gross": {"amount": 9.6, "currency": "GBP"},
            "pickup_eta": "2030-01-03T16:10:00+00:00",
            "delivery_eta": "2030-01-03T16:45:00+00:00",
            "vehicle_type": 10,
        },
    },
)
DELIVERY = {"delivery_id": "del-1", "public_tracker_url": "https://gophr.com/track/abc"}
JOB = (
    201,
    {
        "success": True,
        "data": {
            "job_id": "job-1",
            "price_gross": {"amount": 9.6, "currency": "GBP"},
            "deliveries": [{**DELIVERY, "status": "COURIER_PROPOSED"}],
        },
    },
)


def moved(status):
    return 200, {"success": True, "data": {**DELIVERY, "status": status}}


class Server:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, method, url, json=None, headers=None, timeout=None):
        self.calls.append((method, url, json, headers))
        status, body = self.replies.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request(method, url))


@pytest.fixture
def gophr(monkeypatch):
    def use(key, *replies):
        server = Server(replies)
        monkeypatch.setattr(settings, "gophr_api_key", key)
        monkeypatch.setattr(couriers.httpx, "request", server)
        return server

    return use


def paid(client, aine, candles, deal_id):
    client.post(f"/api/deals/{deal_id}/handover", json={"handover": "delivery"}, headers=candles.h)
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    client.post(f"/api/deals/{deal_id}/approve", headers=candles.h)


def phones(client, aine, candles):
    for party, phone in ((aine, "+353 1 555 0101"), (candles, "+353 87 555 0202")):
        assert client.patch("/api/me", json={"phone": phone}, headers=party.h).is_success


def test_the_stand_in_prices_a_courier_by_distance(client, agreed):
    _, candles, deal_id = agreed
    quote = client.get(f"/api/deals/{deal_id}/courier/quote", headers=candles.h).json()
    km = km_between(AREAS["Stoneybatter"], AREAS["The Liberties"])
    assert quote["price_cents"] == round((700 + 150 * km) / 50) * 50
    assert quote["currency"] == "EUR" and quote["delivery_eta"] > quote["pickup_eta"]


def test_only_the_buyer_of_a_paid_delivery_books_a_courier_and_only_once(client, agreed):
    aine, candles, deal_id = agreed
    url = f"/api/deals/{deal_id}/courier"
    assert client.post(url, headers=candles.h).json()["error"]["code"] == "not_delivery"
    client.post(f"/api/deals/{deal_id}/handover", json={"handover": "delivery"}, headers=candles.h)
    assert client.post(url, headers=candles.h).json()["error"]["code"] == "not_ready"
    paid(client, aine, candles, deal_id)
    assert client.post(url, headers=aine.h).status_code == 403
    assert client.get(f"{url}/quote", headers=aine.h).status_code == 403
    assert client.get(url, headers=aine.h).json() is None
    booked = client.post(url, headers=candles.h)
    assert booked.status_code == 201 and booked.json()["status"] == "booked"
    assert client.post(url, headers=candles.h).json()["error"]["code"] == "booked"
    assert client.get(url, headers=aine.h).json()["status"] == "booked"


def test_the_stand_in_moves_a_booking_to_collected_then_delivered(client, agreed):
    aine, candles, deal_id = agreed
    url = f"/api/deals/{deal_id}/courier"
    paid(client, aine, candles, deal_id)
    price = client.post(url, headers=candles.h).json()["price_cents"]
    steps = [client.post(f"{url}/progress", headers=candles.h).json()["status"] for _ in range(2)]
    assert steps == ["collected", "delivered"]
    assert client.post(f"{url}/progress", headers=candles.h).status_code == 409
    deal = client.get(f"/api/deals/{deal_id}", headers=candles.h).json()
    assert [e["text"] for e in deal["events"] if e["kind"] in ("courier", "handed_over")] == [
        f"Booked with Gophr for €{price / 100:.2f}.",
        "Collected by Gophr.",
        "Delivered by Gophr. €54.00 paid to Áine's Café.",
    ]
    assert deal["status"] == "completed"
    assert client.get("/api/impact", headers=aine.h).json()["completed"] == 1


def test_the_real_quote_asks_the_sandbox_with_the_key_and_both_addresses(client, agreed, gophr):
    aine, candles, deal_id = agreed
    mine = {"address": "12 Manor Street, Stoneybatter"}
    assert client.patch("/api/me", json=mine, headers=aine.h).is_success
    server = gophr("sand-abc", QUOTE)
    quote = client.get(f"/api/deals/{deal_id}/courier/quote", headers=candles.h).json()
    assert quote == {
        "price_cents": 960,
        "currency": "GBP",
        "pickup_eta": "2030-01-03T16:10:00+00:00",
        "delivery_eta": "2030-01-03T16:45:00+00:00",
    }
    [(method, url, body, headers)] = server.calls
    assert (method, url, headers) == ("POST", f"{couriers.SANDBOX}/quotes", {"API-KEY": "sand-abc"})
    [pickup], [dropoff] = body["pickups"], body["dropoffs"]
    assert (pickup["pickup_address1"], pickup["pickup_postcode"]) == (
        "12 Manor Street, Stoneybatter",
        "D07",
    )
    assert (dropoff["dropoff_postcode"], dropoff["dropoff_country_code"]) == ("D08", "IE")
    assert pickup["parcels"] == [
        {"parcel_external_id": deal_id, "width": 40, "length": 40, "height": 40, "weight": 2.4}
    ]
    assert dropoff["parcels"] == [{"parcel_external_id": deal_id}]


def test_a_real_booking_confirms_a_job_with_both_contacts(client, agreed, gophr):
    aine, candles, deal_id = agreed
    phones(client, aine, candles)
    paid(client, aine, candles, deal_id)
    server = gophr("live-key", QUOTE, JOB)
    booked = client.post(f"/api/deals/{deal_id}/courier", headers=candles.h).json()
    assert booked == {
        "status": "booked",
        "price_cents": 960,
        "currency": "GBP",
        "pickup_eta": "2030-01-03T16:10:00+00:00",
        "delivery_eta": "2030-01-03T16:45:00+00:00",
        "tracker_url": "https://gophr.com/track/abc",
        "test": False,
    }
    _, (method, url, body, headers) = server.calls
    assert (method, url, headers) == (
        "POST",
        f"{couriers.PRODUCTION}/jobs",
        {"API-KEY": "live-key"},
    )
    assert (body["external_id"], body["is_confirmed"]) == (deal_id, 1)
    [pickup], [dropoff] = body["pickups"], body["dropoffs"]
    assert (pickup["pickup_company_name"], pickup["pickup_mobile_number"]) == (
        "Áine's Café",
        "+353 1 555 0101",
    )
    assert (dropoff["dropoff_person_name"], dropoff["dropoff_mobile_number"]) == (
        "Liberties Candle Co",
        "+353 87 555 0202",
    )


def test_a_real_booking_needs_both_phone_numbers(client, agreed, gophr):
    aine, candles, deal_id = agreed
    paid(client, aine, candles, deal_id)
    gophr("sand-abc")
    r = client.post(f"/api/deals/{deal_id}/courier", headers=candles.h)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "no_phone")


def test_gophrs_refusal_is_said_and_nothing_is_booked(client, agreed, gophr):
    aine, candles, deal_id = agreed
    phones(client, aine, candles)
    paid(client, aine, candles, deal_id)
    error = {"code": "INVALID_ADDRESS", "message": "The address was not found.", "object": "x"}
    gophr("sand-abc", QUOTE, (400, {"success": False, "errors": [error]}))
    r = client.post(f"/api/deals/{deal_id}/courier", headers=candles.h)
    assert (r.status_code, r.json()["error"]["message"]) == (
        502,
        "Gophr refused: The address was not found.",
    )
    assert client.get(f"/api/deals/{deal_id}/courier", headers=candles.h).json() is None


def test_the_sandbox_moves_a_delivery_along_and_the_deal_reads_its_status(client, agreed, gophr):
    aine, candles, deal_id = agreed
    phones(client, aine, candles)
    paid(client, aine, candles, deal_id)
    job = (200, {"data": {"job_id": "job-1", "deliveries": [{**DELIVERY, "status": "DELIVERED"}]}})
    replies = QUOTE, JOB, moved("ACCEPTED_BY_COURIER"), moved("AT_PICKUP"), moved("EN_ROUTE"), job
    server = gophr("sand-abc", *replies)
    url = f"/api/deals/{deal_id}/courier"
    client.post(url, headers=candles.h)
    assert client.post(f"{url}/progress", headers=candles.h).json()["status"] == "collected"
    progress = f"{couriers.SANDBOX}/jobs/job-1/deliveries/del-1/progress"
    assert [call[:2] for call in server.calls[2:5]] == [("POST", progress)] * 3
    assert client.get(url, headers=aine.h).json()["status"] == "delivered"
    assert server.calls[5][:2] == ("GET", f"{couriers.SANDBOX}/jobs/job-1")


def test_the_seller_cannot_move_a_delivery_along_to_take_the_payment(client, agreed):
    aine, candles, deal_id = agreed
    paid(client, aine, candles, deal_id)
    url = f"/api/deals/{deal_id}/courier"
    client.post(url, headers=candles.h)
    r = client.post(f"{url}/progress", headers=aine.h)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "buyer_only")
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "paid"


def test_moving_a_delivery_along_is_only_for_the_sandbox_and_the_stand_in(client, agreed, gophr):
    _, candles, deal_id = agreed
    gophr("live-key")
    r = client.post(f"/api/deals/{deal_id}/courier/progress", headers=candles.h)
    assert r.status_code == 404


def test_a_booked_courier_keeps_the_deal_on_delivery(client, agreed):
    aine, candles, deal_id = agreed
    paid(client, aine, candles, deal_id)
    client.post(f"/api/deals/{deal_id}/courier", headers=candles.h)
    to_collect = {"handover": "collect"}
    r = client.post(f"/api/deals/{deal_id}/handover", json=to_collect, headers=candles.h)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "courier_booked")


def test_the_buyer_cancels_a_courier_before_collection_and_can_book_again(client, agreed):
    aine, candles, deal_id = agreed
    url = f"/api/deals/{deal_id}/courier"
    paid(client, aine, candles, deal_id)
    client.post(url, headers=candles.h)
    refused = client.post(f"/api/deals/{deal_id}/cancel", headers=candles.h)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "courier_booked")
    assert client.post(f"{url}/cancel", headers=candles.h).json()["status"] == "cancelled"
    assert client.get(url, headers=candles.h).json() is None
    assert client.post(url, headers=candles.h).status_code == 201
    client.post(f"{url}/progress", headers=candles.h)
    late = client.post(f"{url}/cancel", headers=candles.h)
    assert (late.status_code, late.json()["error"]["code"]) == (409, "collected")


def test_a_real_cancel_tells_gophr_the_order_was_cancelled(client, agreed, gophr):
    aine, candles, deal_id = agreed
    phones(client, aine, candles)
    paid(client, aine, candles, deal_id)
    cost = (200, {"data": {"cancelation_cost": {"amount": 0, "currency": "GBP"}}})
    server = gophr("sand-abc", QUOTE, JOB, cost)
    client.post(f"/api/deals/{deal_id}/courier", headers=candles.h)
    client.post(f"/api/deals/{deal_id}/courier/cancel", headers=candles.h)
    method, url, body, _ = server.calls[2]
    assert (method, url) == ("POST", f"{couriers.SANDBOX}/jobs/job-1/cancel")
    assert body == {"cancelled_reason": "ORDER_CANCELLED"}


def test_gophr_not_answering_is_said_and_nothing_is_booked(client, agreed, monkeypatch):
    def away(*args, **kwargs):
        raise httpx.ConnectError("no route")

    aine, candles, deal_id = agreed
    phones(client, aine, candles)
    paid(client, aine, candles, deal_id)
    monkeypatch.setattr(settings, "gophr_api_key", "sand-key")
    monkeypatch.setattr(couriers.httpx, "request", away)
    r = client.get(f"/api/deals/{deal_id}/courier/quote", headers=candles.h)
    assert r.status_code == 503 and r.json()["error"]["code"] == "courier_down"
