import os
import re
from datetime import UTC, datetime, timedelta

import pytest
import stripe
from sqlalchemy import select

from app import bags, payments
from app.config import settings
from app.db import utcnow
from app.deals import COLLECTION_WINDOW
from app.models import BagOrder, Business, Deal
from tests.test_bags import order, window
from tests.test_payments import approve_both

SESSION_ID = re.compile(r"/(cs_test_[A-Za-z0-9]+)")


def checked_key(key: str) -> str:
    if not key:
        pytest.skip("STRIPE_CHECK_KEY is not set, so nothing is sent to Stripe.")
    if not key.startswith("sk_test_"):
        pytest.fail(
            "STRIPE_CHECK_KEY is not a Stripe test key, so these refuse to run.", pytrace=False
        )
    return key


@pytest.fixture
def stripe_test_mode(monkeypatch):
    monkeypatch.setattr(settings, "payments_mode", "stripe")
    key = checked_key(os.environ.get("STRIPE_CHECK_KEY", ""))
    monkeypatch.setattr(settings, "stripe_secret_key", key)
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_not_used_here")
    return payments.stripe_api()


def card_on_file(db, party, method=None) -> Business:
    business = db.get(Business, party.id)
    for key, value in payments.demo_card(business).items():
        setattr(business, key, value)
    if method:
        # Source: https://docs.stripe.com/api/payment_methods/attach
        attached = stripe.PaymentMethod.attach(method, customer=business.stripe_customer_id)
        business.card_payment_method_id = attached.id
    db.commit()
    return business


def checkout(url: str):
    assert url.startswith("https://checkout.stripe.com/"), url
    # Source: https://docs.stripe.com/api/checkout/sessions/retrieve
    return stripe.checkout.Session.retrieve(SESSION_ID.search(url).group(1))


def held(client, db, agreed):
    aine, candles, deal_id = agreed
    card_on_file(db, candles)
    body = approve_both(client, aine, candles, deal_id)
    assert "checkout_url" not in body and body["deal"]["status"] == "paid", body
    return body["deal"]["payment_ref"]


def intent(payment_ref: str):
    # Source: https://docs.stripe.com/api/payment_intents/retrieve
    return stripe.PaymentIntent.retrieve(payment_ref)


@pytest.mark.parametrize("key", ["sk_live_abc", "rk_test_abc", "pk_test_abc"])
def test_a_key_that_is_not_a_secret_test_key_is_refused(key):
    with pytest.raises(pytest.fail.Exception, match="refuse"):
        checked_key(key)


def test_without_a_key_nothing_is_sent_to_stripe():
    with pytest.raises(pytest.skip.Exception):
        checked_key("")


def test_the_seeded_card_is_a_visa_ending_4242_saved_on_a_new_customer(
    stripe_test_mode, db, signup
):
    business = card_on_file(db, signup())
    # Source: https://docs.stripe.com/api/payment_methods/retrieve
    method = stripe.PaymentMethod.retrieve(business.card_payment_method_id)
    assert business.stripe_customer_id.startswith("cus_")
    assert method.customer == business.stripe_customer_id
    assert (method.card.brand, method.card.last4) == ("visa", "4242")
    assert (business.card_brand, business.card_last4) == ("visa", "4242")


def test_approving_holds_the_price_on_the_saved_card_without_capturing_it(
    stripe_test_mode, client, db, agreed
):
    # Source: https://docs.stripe.com/api/payment_intents/object
    found = intent(held(client, db, agreed))
    assert (found.status, found.amount, found.currency) == ("requires_capture", 5400, "eur")
    assert (found.capture_method, found.amount_capturable, found.amount_received) == (
        "manual",
        5400,
        0,
    )
    assert found.metadata["deal_id"] == agreed[2]


def test_the_handover_captures_the_hold(stripe_test_mode, client, db, agreed):
    aine, candles, deal_id = agreed
    payment_ref = held(client, db, agreed)
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    assert (
        client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=aine.h).json()[
            "status"
        ]
        == "completed"
    )
    found = intent(payment_ref)
    assert (found.status, found.amount_received) == ("succeeded", 5400)


def test_cancelling_releases_the_hold(stripe_test_mode, client, db, agreed):
    _, candles, deal_id = agreed
    payment_ref = held(client, db, agreed)
    assert (
        client.post(f"/api/deals/{deal_id}/cancel", headers=candles.h).json()["status"]
        == "cancelled"
    )
    assert intent(payment_ref).status == "canceled"


def test_an_uncollected_hold_is_released_after_the_collection_window(
    stripe_test_mode, client, db, agreed
):
    aine, _, deal_id = agreed
    payment_ref = held(client, db, agreed)
    deal = db.get(Deal, deal_id)
    deal.pickup_at = utcnow() - COLLECTION_WINDOW - timedelta(hours=1)
    db.commit()
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "cancelled"
    assert intent(payment_ref).status == "canceled"


# Source: https://docs.stripe.com/testing#declined-payments
# Source: https://docs.stripe.com/testing#authentication-and-setup
@pytest.mark.parametrize("method", ["pm_card_chargeCustomerFail", "pm_card_authenticationRequired"])
def test_a_card_that_is_declined_or_asks_for_authentication_falls_back_to_checkout(
    stripe_test_mode, client, db, agreed, method
):
    aine, candles, deal_id = agreed
    card_on_file(db, candles, method)
    body = approve_both(client, aine, candles, deal_id)
    assert body["deal"]["status"] == "approved" and body["deal"]["payment_ref"] is None
    session = checkout(body["checkout_url"])
    assert (session.mode, session.status, session.amount_total) == ("payment", "open", 5400)
    assert session.metadata["deal_id"] == deal_id


def test_adding_a_card_opens_a_setup_checkout_for_the_business(
    stripe_test_mode, client, db, signup
):
    aine = signup()
    session = checkout(client.post("/api/card/start", headers=aine.h).json()["url"])
    assert (session.mode, session.status) == ("setup", "open")
    assert session.customer == db.get(Business, aine.id).stripe_customer_id


def test_a_bag_order_opens_a_checkout_that_expires_when_the_hold_on_the_bag_does(
    stripe_test_mode, client, db, signup
):
    aine = signup()
    body = {"title": "Bread", "price_cents": 400, "worth_cents": 1200, "quantity": 3, **window()}
    bag = client.post("/api/bags", json=body, headers=aine.h).json()
    placed = order(client, bag["id"]).json()
    session = checkout(placed["checkout_url"])
    assert (session.mode, session.status, session.amount_total) == ("payment", "open", 400)
    token = placed["order"]["token"]
    created = db.scalar(select(BagOrder.created_at).where(BagOrder.token == token))
    expires = datetime.fromtimestamp(session.expires_at, UTC)
    lapse = created + timedelta(minutes=bags.CHECKOUT_MINUTES)
    assert abs(expires - lapse) < timedelta(seconds=10)
    assert expires < created + bags.HOLD


def test_removing_a_card_detaches_it_from_the_customer(stripe_test_mode, client, db, signup):
    aine = signup()
    method_id = card_on_file(db, aine).card_payment_method_id
    assert client.delete("/api/card", headers=aine.h).json() == {
        "card_brand": None,
        "card_last4": None,
    }
    # Source: https://docs.stripe.com/api/payment_methods/detach
    assert stripe.PaymentMethod.retrieve(method_id).customer is None


def test_setting_up_payouts_makes_a_seller_account_and_a_link_to_stripes_onboarding(
    stripe_test_mode, client, db, signup
):
    aine = signup()
    url = client.post("/api/payouts/start", headers=aine.h).json()["url"]
    assert url.startswith("https://connect.stripe.com/"), url
    assert db.get(Business, aine.id).stripe_account_id.startswith("acct_")
