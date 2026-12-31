import hashlib
import hmac
import json
import time
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
import stripe

from app import payments
from app.config import settings
from app.db import utcnow
from app.models import Business, Deal

SECRET = "whsec_test_secret"


@pytest.fixture
def stripe_mode(monkeypatch):
    calls = {}
    monkeypatch.setattr(settings, "payments_mode", "stripe")
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_fake")
    monkeypatch.setattr(settings, "stripe_webhook_secret", SECRET)

    def record(name, result=None):
        def call(*args, **kwargs):
            calls[name] = args or kwargs
            return result

        return call

    monkeypatch.setattr(
        stripe.checkout.Session,
        "create",
        record("checkout", NS(url="https://checkout.stripe.test/s")),
    )
    monkeypatch.setattr(stripe.PaymentIntent, "capture", record("capture", NS(transfer_data=None)))
    monkeypatch.setattr(stripe.PaymentIntent, "cancel", record("cancel"))
    made = stripe.StripeResponse('{"id": "acct_123"}', 200, {})
    monkeypatch.setattr(stripe.StripeClient, "raw_request", record("account", made))
    monkeypatch.setattr(
        stripe.AccountLink, "create", record("link", NS(url="https://connect.stripe.test/onboard"))
    )
    monkeypatch.setattr(stripe.Account, "retrieve", record("status", {"charges_enabled": False}))
    monkeypatch.setattr(stripe.Customer, "create", record("customer", NS(id="cus_123")))
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", record("retrieve", setup_session()))
    monkeypatch.setattr(stripe.PaymentMethod, "detach", record("detach"))
    monkeypatch.setattr(
        stripe.PaymentIntent,
        "create",
        record("hold", {"id": "pi_card", "status": "requires_capture"}),
    )
    return calls


def setup_session(customer="cus_123", status="complete"):
    method = {"id": "pm_card", "type": "card", "card": {"brand": "mastercard", "last4": "4444"}}
    return {
        "id": "cs_setup",
        "status": status,
        "customer": customer,
        "setup_intent": {"id": "seti_1", "payment_method": method},
    }


def signed_post(client, event, secret=SECRET):
    payload = json.dumps(event)
    stamp = int(time.time())
    signature = hmac.new(secret.encode(), f"{stamp}.{payload}".encode(), hashlib.sha256)
    headers = {
        "stripe-signature": f"t={stamp},v1={signature.hexdigest()}",
        "content-type": "application/json",
    }
    return client.post("/api/payments/webhook", content=payload, headers=headers)


def completed_checkout(deal_id):
    session = {
        "id": "cs_1",
        "object": "checkout.session",
        "payment_intent": "pi_123",
        "metadata": {"deal_id": deal_id},
    }
    return {
        "id": "evt_1",
        "object": "event",
        "type": "checkout.session.completed",
        "data": {"object": session},
    }


def approve_both(client, aine, candles, deal_id):
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    return client.post(f"/api/deals/{deal_id}/approve", headers=candles.h).json()


def test_simulated_payouts_are_ready_at_once(client, signup):
    aine = signup()
    assert client.post("/api/payouts/start", headers=aine.h).json() == {
        "url": "/settings?payouts=ready"
    }
    assert client.get("/api/me", headers=aine.h).json()["payouts_ready"] is True


def test_the_webhook_does_not_exist_with_simulated_payments(client):
    assert signed_post(client, completed_checkout("x")).status_code == 404


def test_buyer_approval_opens_a_checkout_with_a_manual_capture_hold(client, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    body = approve_both(client, aine, candles, deal_id)
    assert body["checkout_url"] == "https://checkout.stripe.test/s"
    assert body["deal"]["status"] == "approved"
    sent = stripe_mode["checkout"]
    assert sent["payment_intent_data"]["capture_method"] == "manual"
    assert sent["line_items"][0]["price_data"]["unit_amount"] == 5400
    assert sent["line_items"][0]["price_data"]["currency"] == "eur"
    assert sent["metadata"] == {"deal_id": deal_id}


def test_a_signed_checkout_webhook_marks_the_deal_paid(client, db, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    assert signed_post(client, completed_checkout(deal_id)).json() == {"received": True}
    db.expire_all()
    deal = db.get(Deal, deal_id)
    assert (deal.status, deal.payment_ref) == ("paid", "pi_123") and deal.pass_code


def test_the_same_checkout_webhook_sent_twice_leaves_the_hold_alone(
    client, db, agreed, stripe_mode
):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    for _ in range(2):
        assert signed_post(client, completed_checkout(deal_id)).status_code == 200
    deal = db.get(Deal, deal_id)
    assert (deal.status, deal.payment_ref) == ("paid", "pi_123")
    assert "cancel" not in stripe_mode


def test_a_webhook_with_a_bad_signature_is_refused(client, agreed, stripe_mode):
    r = signed_post(client, completed_checkout(agreed[2]), secret="whsec_wrong")
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_signature"


def test_handover_captures_the_held_payment(client, db, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    signed_post(client, completed_checkout(deal_id))
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=aine.h)
    assert stripe_mode["capture"] == ("pi_123",)


def test_cancelling_a_paid_deal_releases_the_hold(client, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    signed_post(client, completed_checkout(deal_id))
    client.post(f"/api/deals/{deal_id}/cancel", headers=candles.h)
    assert stripe_mode["cancel"] == ("pi_123",)


def test_stripe_payouts_create_an_express_account_and_link(client, db, signup, stripe_mode):
    aine = signup()
    assert client.post("/api/payouts/start", headers=aine.h).json() == {
        "url": "https://connect.stripe.test/onboard"
    }
    _, method, path = stripe_mode["account"]
    assert (method, path) == ("post", "/v2/core/accounts")
    assert stripe_mode["link"]["account"] == "acct_123"
    assert db.get(Business, aine.id).stripe_account_id == "acct_123"


def test_set_up_again_after_onboarding_asks_stripe_and_marks_payouts_ready(
    client, db, signup, stripe_mode, monkeypatch
):
    aine = signup()
    client.post("/api/payouts/start", headers=aine.h)
    again = client.post("/api/payouts/start", headers=aine.h).json()
    assert again == {"url": "https://connect.stripe.test/onboard"}
    assert stripe_mode["status"] == ("acct_123",)
    done = {"charges_enabled": True, "payouts_enabled": True}
    monkeypatch.setattr(stripe.Account, "retrieve", lambda *_: done)
    finished = client.post("/api/payouts/start", headers=aine.h).json()
    assert finished == {"url": "/settings?payouts=ready"}
    assert client.get("/api/me", headers=aine.h).json()["payouts_ready"] is True


def test_a_new_stripe_account_can_take_transfers_and_gets_the_express_dashboard(
    signup, db, stripe_mode, monkeypatch
):
    asked = {}

    def raw_request(self, method, path, **body):
        asked.update(body)
        return stripe.StripeResponse('{"id": "acct_456"}', 200, {})

    monkeypatch.setattr(stripe.StripeClient, "raw_request", raw_request)
    aine = db.get(Business, signup().id)
    assert payments.new_account(aine, stripe) == "acct_456"
    assert (asked["display_name"], asked["dashboard"]) == (aine.name, "express")
    assert asked["contact_email"] == aine.email
    assert asked["identity"] == {"country": "ie"}
    transfers = asked["configuration"]["recipient"]["capabilities"]["stripe_balance"]
    assert transfers == {"stripe_transfers": {"requested": True}}
    assert asked["stripe_version"] == payments.ACCOUNTS_VERSION


def test_a_refused_payouts_set_up_says_so_in_one_line_and_logs_what_stripe_said(
    client, signup, stripe_mode, monkeypatch, caplog
):
    def refuse(*_, **__):
        raise stripe.InvalidRequestError(
            "You can only create new accounts if you've signed up for Connect", None
        )

    monkeypatch.setattr(stripe.StripeClient, "raw_request", refuse)
    r = client.post("/api/payouts/start", headers=signup().h)
    assert r.status_code == 502
    assert r.json()["error"]["message"] == "Stripe could not set up payouts just now."
    assert "You can only create new accounts" in caplog.text


def test_account_updated_webhook_sets_payouts_ready(client, db, signup, stripe_mode):
    aine = signup()
    client.post("/api/payouts/start", headers=aine.h)
    account = {
        "id": "acct_123",
        "object": "account",
        "charges_enabled": True,
        "payouts_enabled": True,
    }
    signed_post(
        client,
        {"id": "evt_2", "object": "event", "type": "account.updated", "data": {"object": account}},
    )
    assert client.get("/api/me", headers=aine.h).json()["payouts_ready"] is True


def test_a_checkout_finished_after_cancelling_is_released(client, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    client.post(f"/api/deals/{deal_id}/cancel", headers=candles.h)
    signed_post(client, completed_checkout(deal_id))
    assert stripe_mode["cancel"] == ("pi_123",)


def card_of(client, party):
    me = client.get("/api/me", headers=party.h).json()
    return me["card_brand"], me["card_last4"]


def add_card(client, party):
    client.post("/api/card/start", headers=party.h)
    return client.post("/api/card/finish", json={"session_id": "cs_setup"}, headers=party.h)


def test_a_simulated_card_is_saved_at_once_as_visa_4242(client, signup):
    aine = signup()
    assert card_of(client, aine) == (None, None)
    assert client.post("/api/card/start", headers=aine.h).json() == {"url": "/settings?card=added"}
    assert card_of(client, aine) == ("visa", "4242")


def test_removing_a_card_clears_it(client, signup):
    aine = signup()
    client.post("/api/card/start", headers=aine.h)
    assert client.delete("/api/card", headers=aine.h).json() == {
        "card_brand": None,
        "card_last4": None,
    }
    assert card_of(client, aine) == (None, None)


def test_finishing_a_card_does_not_exist_with_simulated_payments(client, signup):
    aine = signup()
    r = client.post("/api/card/finish", json={"session_id": "cs_setup"}, headers=aine.h)
    assert r.status_code == 404


def test_a_buyer_with_a_simulated_card_is_held_at_once(client, agreed):
    aine, candles, deal_id = agreed
    client.post("/api/card/start", headers=candles.h)
    body = approve_both(client, aine, candles, deal_id)
    assert "checkout_url" not in body
    assert body["deal"]["status"] == "paid" and body["deal"]["payment_ref"].startswith("sim_")


def test_adding_a_card_opens_a_setup_checkout_for_a_new_customer(client, db, signup, stripe_mode):
    aine = signup()
    r = client.post("/api/card/start", headers=aine.h)
    assert r.json() == {"url": "https://checkout.stripe.test/s"}
    assert stripe_mode["customer"]["email"] == aine.email
    sent = stripe_mode["checkout"]
    assert (sent["mode"], sent["currency"], sent["customer"]) == ("setup", "eur", "cus_123")
    assert sent["payment_method_types"] == ["card"]
    assert "{CHECKOUT_SESSION_ID}" in sent["success_url"]
    assert "line_items" not in sent
    assert db.get(Business, aine.id).stripe_customer_id == "cus_123"


def test_returning_from_the_setup_checkout_saves_the_card(client, db, signup, stripe_mode):
    aine = signup()
    assert add_card(client, aine).json() == {"card_brand": "mastercard", "card_last4": "4444"}
    assert stripe_mode["retrieve"] == ("cs_setup",)
    assert db.get(Business, aine.id).card_payment_method_id == "pm_card"


def test_a_setup_checkout_for_another_business_saves_no_card_for_you(
    client, signup, stripe_mode, monkeypatch
):
    aine = signup()
    client.post("/api/card/start", headers=aine.h)
    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        lambda *args, **kwargs: setup_session(customer="cus_other"),
    )
    r = client.post("/api/card/finish", json={"session_id": "cs_setup"}, headers=aine.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "card_not_saved"
    assert card_of(client, aine) == (None, None)


def test_an_unfinished_setup_checkout_saves_no_card(client, signup, stripe_mode, monkeypatch):
    aine = signup()
    client.post("/api/card/start", headers=aine.h)
    monkeypatch.setattr(
        stripe.checkout.Session, "retrieve", lambda *args, **kwargs: setup_session(status="open")
    )
    r = client.post("/api/card/finish", json={"session_id": "cs_setup"}, headers=aine.h)
    assert r.status_code == 409


def test_a_setup_checkout_webhook_saves_the_card(client, signup, stripe_mode):
    aine = signup()
    client.post("/api/card/start", headers=aine.h)
    session = {
        "id": "cs_setup",
        "object": "checkout.session",
        "mode": "setup",
        "customer": "cus_123",
        "setup_intent": "seti_1",
    }
    signed_post(
        client,
        {
            "id": "evt_3",
            "object": "event",
            "type": "checkout.session.completed",
            "data": {"object": session},
        },
    )
    assert card_of(client, aine) == ("mastercard", "4444")


def test_removing_a_stripe_card_detaches_it(client, signup, stripe_mode):
    aine = signup()
    add_card(client, aine)
    client.delete("/api/card", headers=aine.h)
    assert stripe_mode["detach"] == ("pm_card",)
    assert card_of(client, aine) == (None, None)


def test_a_buyer_with_a_saved_card_is_held_at_once_without_checkout(
    client, db, agreed, stripe_mode
):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    body = approve_both(client, aine, candles, deal_id)
    assert "checkout_url" not in body and stripe_mode["checkout"]["mode"] == "setup"
    assert (body["deal"]["status"], body["deal"]["payment_ref"]) == ("paid", "pi_card")
    sent = stripe_mode["hold"]
    assert (sent["amount"], sent["currency"], sent["capture_method"]) == (5400, "eur", "manual")
    assert (sent["customer"], sent["payment_method"]) == ("cus_123", "pm_card")
    assert sent["off_session"] is True and sent["confirm"] is True
    assert sent["metadata"] == {"deal_id": deal_id} and "transfer_data" not in sent
    assert db.get(Deal, deal_id).pass_code


def test_a_hold_on_a_saved_card_goes_to_a_seller_with_payouts(client, db, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    seller = db.get(Business, aine.id)
    seller.stripe_account_id, seller.payouts_ready = "acct_123", True
    db.commit()
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    assert stripe_mode["hold"]["transfer_data"] == {"destination": "acct_123"}


def test_handover_captures_a_hold_on_a_saved_card(client, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=aine.h)
    assert stripe_mode["capture"] == ("pi_card",)


def handed_over(client, aine, candles, deal_id):
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=aine.h)
    deal = client.get(f"/api/deals/{deal_id}", headers=aine.h).json()
    return [e["text"] for e in deal["events"] if e["kind"] == "handed_over"]


def test_the_record_names_the_seller_as_paid_only_when_payouts_are_set_up(
    client, db, agreed, stripe_mode
):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    assert handed_over(client, aine, candles, deal_id) == ["Handed over and scanned. €54.00 paid."]


def test_the_record_names_a_seller_with_payouts_as_paid(
    client, db, agreed, stripe_mode, monkeypatch
):
    aine, candles, deal_id = agreed
    seller = db.get(Business, aine.id)
    seller.stripe_account_id, seller.payouts_ready = "acct_123", True
    db.commit()
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    sent_on = NS(transfer_data=NS(destination="acct_123"))
    monkeypatch.setattr(stripe.PaymentIntent, "capture", lambda ref: sent_on)
    assert handed_over(client, aine, candles, deal_id) == [
        "Handed over and scanned. €54.00 paid to Áine's Café."
    ]


def test_payouts_set_up_after_the_hold_do_not_put_the_seller_on_the_record(
    client, db, agreed, stripe_mode
):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    seller = db.get(Business, aine.id)
    seller.stripe_account_id, seller.payouts_ready = "acct_123", True
    db.commit()
    assert handed_over(client, aine, candles, deal_id) == ["Handed over and scanned. €54.00 paid."]


def declined(*args, **kwargs):
    raise stripe.CardError("Your card was declined.", None, "card_declined")


def test_a_declined_card_keeps_the_approval_and_falls_back_to_checkout(
    client, agreed, stripe_mode, monkeypatch
):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    monkeypatch.setattr(stripe.PaymentIntent, "create", declined)
    body = approve_both(client, aine, candles, deal_id)
    assert body["checkout_url"] == "https://checkout.stripe.test/s"
    assert body["deal"]["status"] == "approved" and body["deal"]["buyer_approved_at"]
    assert body["deal"]["payment_ref"] is None


def test_a_buyer_can_approve_again_after_a_declined_card(client, agreed, stripe_mode, monkeypatch):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    monkeypatch.setattr(stripe.PaymentIntent, "create", declined)
    approve_both(client, aine, candles, deal_id)
    monkeypatch.setattr(
        stripe.PaymentIntent,
        "create",
        lambda **kwargs: {"id": "pi_again", "status": "requires_capture"},
    )
    body = client.post(f"/api/deals/{deal_id}/approve", headers=candles.h).json()
    assert (body["deal"]["status"], body["deal"]["payment_ref"]) == ("paid", "pi_again")


def test_a_card_that_asks_for_authentication_is_not_held(client, agreed, stripe_mode, monkeypatch):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    monkeypatch.setattr(
        stripe.PaymentIntent,
        "create",
        lambda **kwargs: {"id": "pi_auth", "status": "requires_action"},
    )
    body = approve_both(client, aine, candles, deal_id)
    assert body["deal"]["status"] == "approved" and "checkout_url" in body
    assert stripe_mode["cancel"] == ("pi_auth",)


def test_an_uncollected_hold_on_a_saved_card_is_released(client, db, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    deal = db.get(Deal, deal_id)
    deal.pickup_at = utcnow() - timedelta(hours=49)
    db.commit()
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "cancelled"
    assert stripe_mode["cancel"] == ("pi_card",)
    assert client.get(f"/api/deals/{deal_id}", headers=candles.h).json()["status"] == "cancelled"


def overdue_hold(client, db, agreed):
    aine, candles, deal_id = agreed
    add_card(client, candles)
    approve_both(client, aine, candles, deal_id)
    db.get(Deal, deal_id).pickup_at = utcnow() - timedelta(hours=49)
    db.commit()
    return aine, deal_id


def refused(*args, **kwargs):
    raise stripe.InvalidRequestError("This hold can no longer be cancelled.", None)


def away(*args, **kwargs):
    raise stripe.APIConnectionError("Stripe is away")


def test_home_opens_when_stripe_has_already_dropped_a_hold(
    client, db, agreed, signup, stripe_mode, monkeypatch
):
    aine, deal_id = overdue_hold(client, db, agreed)
    monkeypatch.setattr(stripe.PaymentIntent, "cancel", refused)
    monkeypatch.setattr(stripe.PaymentIntent, "retrieve", lambda ref: NS(status="canceled"))
    other = signup("Ringsend Upholstery", "Ringsend")
    assert client.get("/api/today", headers=other.h).status_code == 200
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "cancelled"


def test_home_opens_while_stripe_is_away_and_the_hold_is_released_later(
    client, db, agreed, signup, stripe_mode, monkeypatch
):
    aine, deal_id = overdue_hold(client, db, agreed)
    working = stripe.PaymentIntent.cancel
    monkeypatch.setattr(stripe.PaymentIntent, "cancel", away)
    other = signup("Ringsend Upholstery", "Ringsend")
    assert client.get("/api/today", headers=other.h).status_code == 200
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "paid"
    monkeypatch.setattr(stripe.PaymentIntent, "cancel", working)
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "cancelled"
    assert stripe_mode["cancel"] == ("pi_card",)


def test_a_payment_that_was_taken_is_not_taken_for_a_released_hold(stripe_mode, monkeypatch):
    monkeypatch.setattr(stripe.PaymentIntent, "cancel", refused)
    monkeypatch.setattr(stripe.PaymentIntent, "retrieve", lambda ref: NS(status="succeeded"))
    with pytest.raises(stripe.InvalidRequestError):
        payments.release("pi_card")


def test_a_checkout_hold_goes_to_a_seller_with_payouts(client, db, agreed, stripe_mode):
    aine, candles, deal_id = agreed
    seller = db.get(Business, aine.id)
    seller.stripe_account_id, seller.payouts_ready = "acct_123", True
    db.commit()
    approve_both(client, aine, candles, deal_id)
    sent = stripe_mode["checkout"]["payment_intent_data"]
    assert sent["transfer_data"] == {"destination": "acct_123"}


def test_a_deal_with_nothing_held_captures_nothing(stripe_mode):
    assert payments.capture(None) is False
    assert "capture" not in stripe_mode
