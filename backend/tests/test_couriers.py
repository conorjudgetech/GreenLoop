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


def test_the_seller_cannot_move_a_delivery_along_to_take_the_payment(client, agreed):
    aine, candles, deal_id = agreed
    paid(client, aine, candles, deal_id)
    url = f"/api/deals/{deal_id}/courier"
    client.post(url, headers=candles.h)
    r = client.post(f"{url}/progress", headers=aine.h)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "buyer_only")
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "paid"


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
