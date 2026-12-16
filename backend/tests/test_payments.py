import hashlib
import hmac
import json
import time

SECRET = "whsec_test_secret"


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


def handed_over(client, aine, candles, deal_id):
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=aine.h)
    deal = client.get(f"/api/deals/{deal_id}", headers=aine.h).json()
    return [e["text"] for e in deal["events"] if e["kind"] == "handed_over"]
