import time
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
import stripe
from sqlalchemy import select

from app import bags
from app.config import settings
from app.db import utcnow
from app.models import BagOrder
from tests.test_payments import SECRET, signed_post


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


def order(client, bag_id, email="ciara@example.ie"):
    return client.post(f"/api/public/bags/{bag_id}/orders", json={"email": email})


def own(client, party, bag_id):
    return client.get(f"/api/bags/{bag_id}", headers=party.h).json()


def collect(client, party, bag_id, code):
    return client.post(f"/api/bags/{bag_id}/collect", json={"code": code}, headers=party.h)


@pytest.fixture
def stripe_mode(monkeypatch):
    calls = {}
    monkeypatch.setattr(settings, "payments_mode", "stripe")
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_fake")
    monkeypatch.setattr(settings, "stripe_webhook_secret", SECRET)
    sessions = {}

    def create(**kwargs):
        calls["checkout"] = kwargs
        return NS(url="https://checkout.stripe.test/bag")

    def record(name):
        def call(*args, **kwargs):
            calls[name] = args or kwargs

        return call

    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda sid: sessions[sid])
    monkeypatch.setattr(stripe.PaymentIntent, "cancel", record("cancel"))
    monkeypatch.setattr(stripe.Refund, "create", record("refund"))
    calls["sessions"] = sessions
    return calls


def checkout_session(order_id, status="paid", intent="pi_bag"):
    return {
        "id": "cs_bag",
        "object": "checkout.session",
        "payment_intent": intent,
        "payment_status": status,
        "metadata": {"bag_order_id": order_id},
    }


def completed(session):
    return {
        "id": "evt_bag",
        "object": "event",
        "type": "checkout.session.completed",
        "data": {"object": session},
    }


def order_id(db, token):
    return db.scalar(select(BagOrder.id).where(BagOrder.token == token))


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


def test_a_business_lists_only_its_own_bags_with_reserved_and_left(client, signup, bag):
    cafe, made = bag()
    bag(signup("Oxlip Bakery", "Temple Bar"))
    order(client, made["id"])
    [mine] = client.get("/api/bags", headers=cafe.h).json()
    assert (mine["id"], mine["reserved"], mine["left"]) == (made["id"], 1, 2)


def test_an_order_with_simulated_payment_is_paid_at_once_with_a_code(client, bag):
    _, made = bag()
    r = order(client, made["id"])
    assert r.status_code == 201
    body = r.json()["order"]
    assert body["status"] == "paid" and len(body["code"]) == 4 and body["code"].isdigit()
    assert body["paid_at"] and len(body["token"]) >= 32 and "checkout_url" not in r.json()


def test_one_order_for_each_email_on_a_bag(client, bag):
    _, made = bag()
    assert order(client, made["id"], "ciara@example.ie").status_code == 201
    again = order(client, made["id"], "Ciara@Example.ie")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_ordered"
    assert order(client, made["id"], "dara@example.ie").status_code == 201


def test_an_order_needs_an_email(client, bag):
    _, made = bag()
    assert order(client, made["id"], "not an email").status_code == 422


def test_there_are_never_more_orders_than_bags(client, bag):
    _, made = bag()
    for n in range(3):
        assert order(client, made["id"], f"person{n}@example.ie").status_code == 201
    r = order(client, made["id"], "late@example.ie")
    assert r.status_code == 409 and r.json()["error"]["code"] == "sold_out"


def test_codes_are_unique_within_a_bag(client, bag, monkeypatch):
    _, made = bag()
    picks = iter([7, 7, 8])
    monkeypatch.setattr(bags.secrets, "randbelow", lambda _: next(picks))
    codes = [
        order(client, made["id"], f"p{n}@example.ie").json()["order"]["code"] for n in range(2)
    ]
    assert codes == ["0007", "0008"]


def test_a_closed_bag_takes_no_orders(client, bag):
    cafe, made = bag()
    closed = client.post(f"/api/bags/{made['id']}/close", headers=cafe.h).json()
    assert closed["status"] == "closed"
    r = order(client, made["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "closed"


def test_only_the_owner_closes_or_reads_a_bag(client, signup, bag):
    _, made = bag()
    other = signup("Oxlip Bakery", "Temple Bar")
    assert client.post(f"/api/bags/{made['id']}/close", headers=other.h).status_code == 403
    assert client.get(f"/api/bags/{made['id']}", headers=other.h).status_code == 403


def test_the_owner_sees_the_orders_without_their_codes(client, bag):
    cafe, made = bag()
    order(client, made["id"])
    [seen] = own(client, cafe, made["id"])["orders"]
    assert (seen["email"], seen["status"]) == ("ciara@example.ie", "paid")
    assert not {"code", "token", "payment_ref"} & set(seen)


def test_the_right_code_marks_the_order_collected(client, bag):
    cafe, made = bag()
    placed = order(client, made["id"]).json()["order"]
    r = collect(client, cafe, made["id"], placed["code"])
    assert r.status_code == 200 and r.json()["status"] == "collected"
    assert own(client, cafe, made["id"])["collected"] == 1
    page = client.get(f"/api/public/orders/{placed['token']}").json()
    assert page["status"] == "collected" and page["collected_at"]


def test_an_order_is_collected_only_once(client, bag):
    cafe, made = bag()
    code = order(client, made["id"]).json()["order"]["code"]
    collect(client, cafe, made["id"], code)
    r = collect(client, cafe, made["id"], code)
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_collected"


def test_a_wrong_code_is_refused(client, bag):
    cafe, made = bag()
    code = order(client, made["id"]).json()["order"]["code"]
    wrong = "0000" if code != "0000" else "1111"
    r = collect(client, cafe, made["id"], wrong)
    assert r.status_code == 422 and r.json()["error"]["code"] == "wrong_code"


def test_collecting_stops_after_five_wrong_codes(client, bag):
    cafe, made = bag()
    code = order(client, made["id"]).json()["order"]["code"]
    wrong = "0000" if code != "0000" else "1111"
    for _ in range(5):
        collect(client, cafe, made["id"], wrong)
    assert collect(client, cafe, made["id"], code).status_code == 429


def test_only_the_owner_collects(client, signup, bag):
    _, made = bag()
    code = order(client, made["id"]).json()["order"]["code"]
    other = signup("Oxlip Bakery", "Temple Bar")
    assert collect(client, other, made["id"], code).status_code == 403


def test_with_stripe_an_order_opens_a_checkout_for_payment_now(client, db, bag, stripe_mode):
    _, made = bag()
    r = order(client, made["id"])
    assert r.json()["checkout_url"] == "https://checkout.stripe.test/bag"
    body = r.json()["order"]
    assert body["status"] == "reserved" and body["code"] is None
    sent = stripe_mode["checkout"]
    assert sent["mode"] == "payment" and "capture_method" not in sent["payment_intent_data"]
    assert sent["payment_method_types"] == ["card"]
    assert sent["line_items"][0]["price_data"]["unit_amount"] == 400
    assert sent["metadata"] == {"bag_order_id": order_id(db, body["token"])}
    back = f"/orders/{body['token']}?session_id={{CHECKOUT_SESSION_ID}}"
    assert sent["success_url"].endswith(back)
    assert sent["customer_email"] == "ciara@example.ie"


def test_a_reserved_order_holds_its_bag_while_checkout_is_open(client, bag, stripe_mode):
    _, made = bag(quantity=1)
    order(client, made["id"])
    assert order(client, made["id"], "dara@example.ie").status_code == 409


def test_the_payment_page_outlasts_stripes_shortest_expiry_and_the_hold_outlasts_it(
    client, bag, stripe_mode
):
    _, made = bag(quantity=1)
    order(client, made["id"])
    lasts = stripe_mode["checkout"]["expires_at"] - time.time()
    assert 30 * 60 < lasts < bags.HOLD.total_seconds()


def test_a_lapsed_checkout_frees_the_bag(client, db, bag, stripe_mode):
    _, made = bag(quantity=1)
    token = order(client, made["id"]).json()["order"]["token"]
    first = db.get(BagOrder, order_id(db, token))
    first.created_at = utcnow() - bags.HOLD - timedelta(minutes=1)
    db.commit()
    assert order(client, made["id"], "dara@example.ie").status_code == 201
    db.refresh(first)
    assert first.status == "cancelled"


def test_the_webhook_marks_a_bag_order_paid(client, db, bag, stripe_mode):
    _, made = bag()
    token = order(client, made["id"]).json()["order"]["token"]
    r = signed_post(client, completed(checkout_session(order_id(db, token))))
    assert r.json() == {"received": True}
    page = client.get(f"/api/public/orders/{token}").json()
    assert page["status"] == "paid" and len(page["code"]) == 4
    assert "cancel" not in stripe_mode


def test_the_webhook_twice_pays_once_and_refunds_nothing(client, db, bag, stripe_mode):
    _, made = bag()
    token = order(client, made["id"]).json()["order"]["token"]
    event = completed(checkout_session(order_id(db, token)))
    signed_post(client, event)
    signed_post(client, event)
    assert "refund" not in stripe_mode
    assert client.get(f"/api/public/orders/{token}").json()["status"] == "paid"


def test_returning_from_checkout_marks_the_order_paid(client, db, bag, stripe_mode):
    _, made = bag()
    token = order(client, made["id"]).json()["order"]["token"]
    stripe_mode["sessions"]["cs_bag"] = stripe.checkout.Session.construct_from(
        checkout_session(order_id(db, token)), "sk_test_fake"
    )
    page = client.get(f"/api/public/orders/{token}?session_id=cs_bag").json()
    assert page["status"] == "paid" and page["code"]


def test_returning_without_paying_leaves_the_order_reserved(client, db, bag, stripe_mode):
    _, made = bag()
    token = order(client, made["id"]).json()["order"]["token"]
    stripe_mode["sessions"]["cs_bag"] = stripe.checkout.Session.construct_from(
        checkout_session(order_id(db, token), status="unpaid"), "sk_test_fake"
    )
    page = client.get(f"/api/public/orders/{token}?session_id=cs_bag").json()
    assert page["status"] == "reserved" and page["code"] is None


def test_a_payment_for_a_lapsed_order_is_refunded(client, db, bag, stripe_mode):
    _, made = bag()
    token = order(client, made["id"]).json()["order"]["token"]
    stored = db.get(BagOrder, order_id(db, token))
    stored.status = "cancelled"
    db.commit()
    signed_post(client, completed(checkout_session(stored.id)))
    assert stripe_mode["refund"] == {"payment_intent": "pi_bag"}


def test_scanning_a_bag_pass_collects_that_order(client, bag):
    cafe, made = bag()
    placed = order(client, made["id"]).json()["order"]
    scan = client.get(f"/api/public/orders/{placed['token']}").json()["pass"]["scan_url"]
    code = scan.split("code=")[1]
    assert collect(client, cafe, made["id"], code).json()["status"] == "collected"
    assert client.get(f"/api/public/orders/{placed['token']}").json()["status"] == "collected"
