import json
import time

import httpx
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from app import push

# Source: https://www.rfc-editor.org/rfc/rfc8291#section-5
SERVER_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
PHONE_PUBLIC = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
)
SALT = "DGv6ra1nlYgDCS1FRnbzlw"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
SEALED = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
    "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
    "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
)
APPLE = "https://web.push.apple.com/QGuQyavXutnMH4nY8wKTGYwSLaKtgUj8Zq"
SEND = push.send
PHONE = {"endpoint": APPLE, "keys": {"p256dh": PHONE_PUBLIC, "auth": AUTH}}


def test_a_message_is_sealed_exactly_as_the_standard_example():
    mine = ec.derive_private_key(int.from_bytes(push.unb64(SERVER_PRIVATE)), ec.SECP256R1())
    plain = b"When I grow up, I want to be a watermelon"
    sealed = push.encrypt(plain, PHONE_PUBLIC, AUTH, salt=push.unb64(SALT), mine=mine)
    assert push.b64(sealed) == SEALED


def test_the_push_service_can_check_who_sent_the_message():
    now = time.time()
    header = push.vapid(APPLE, now)
    token, key = header.removeprefix("vapid t=").split(", k=")
    head, claims, signature = token.split(".")
    found = json.loads(push.unb64(claims))
    assert found["aud"] == "https://web.push.apple.com" and found["sub"].startswith("mailto:")
    assert now + 11 * 3600 < found["exp"] <= now + 12 * 3600
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64(key))
    rs = push.unb64(signature)
    der = encode_dss_signature(int.from_bytes(rs[:32]), int.from_bytes(rs[32:]))
    public.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    with pytest.raises(InvalidSignature):
        public.verify(der, f"{head}.{claims}x".encode(), ec.ECDSA(hashes.SHA256()))


def test_the_server_key_stays_the_same_between_starts(client):
    assert client.get("/api/push/key").json() == {
        "key": push.b64(push.raw(push.server_key().public_key()))
    }
    assert push.server_key().private_numbers() == push.server_key().private_numbers()


def test_only_known_push_services_are_sent_to(client, signup):
    cafe = signup()
    for endpoint in (
        "https://example.com/push",
        "http://web.push.apple.com/x",
        "https://169.254.169.254/x",
    ):
        body = PHONE | {"endpoint": endpoint}
        assert client.post("/api/push/subscriptions", json=body, headers=cafe.h).status_code == 422


def test_a_phone_that_turns_notifications_on_gets_a_test_and_none_once_off(client, signup, pushes):
    cafe = signup()
    assert client.post("/api/push/subscriptions", json=PHONE, headers=cafe.h).status_code == 201
    client.post("/api/push/test", headers=cafe.h)
    assert [(endpoint, note["title"]) for endpoint, note in pushes] == [
        (APPLE, "Notifications are on")
    ]
    client.post("/api/push/subscriptions/removal", json={"endpoint": APPLE}, headers=cafe.h)
    client.post("/api/push/test", headers=cafe.h)
    assert len(pushes) == 1


def test_an_owner_is_told_when_its_agent_agrees_a_deal_that_needs_its_approval(
    client, demo, listing, pushes
):
    aine, candles = demo
    assert client.post("/api/push/subscriptions", json=PHONE, headers=aine.h).status_code == 201
    deal = listing(aine)["deals"][0]
    [(_, note)] = pushes
    assert note["title"] == "Approve a deal" and note["url"] == f"/deals/{deal['id']}"
    assert "with Liberties Candle Co" in note["body"]


def test_a_seller_is_told_when_a_reservation_needs_its_approval(client, signup, listing, pushes):
    aine = signup()
    kitchen = signup("Smithfield Community Kitchen", "Smithfield")
    assert client.post("/api/push/subscriptions", json=PHONE, headers=aine.h).status_code == 201
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=kitchen.h).json()
    [(_, note)] = pushes
    assert note["title"] == "Approve a deal" and note["url"] == f"/deals/{deal['id']}"
    assert note["body"].startswith("Smithfield Community Kitchen reserved 10 hessian coffee sacks")


def test_a_cafe_is_told_when_a_bag_is_ordered(client, signup, pushes):
    cafe = signup()
    assert client.post("/api/push/subscriptions", json=PHONE, headers=cafe.h).status_code == 201
    from app.bags import bag_times

    start, end = bag_times()
    body = {
        "title": "Evening bag",
        "price_cents": 400,
        "worth_cents": 1200,
        "quantity": 3,
        "collect_from": start.isoformat(),
        "collect_to": end.isoformat(),
    }
    bag = client.post("/api/bags", json=body, headers=cafe.h).json()
    order = client.post(
        f"/api/public/bags/{bag['id']}/orders", json={"email": "someone@example.ie"}
    ).json()["order"]
    [(_, note)] = pushes
    assert note["title"] == "Evening bag ordered" and note["url"] == f"/bag/{bag['id']}"
    assert note["body"].startswith("To collect ") and order["code"] not in note["body"]


def test_a_gone_phone_is_forgotten(client, signup, monkeypatch, db):
    cafe = signup()
    client.post("/api/push/subscriptions", json=PHONE, headers=cafe.h)
    monkeypatch.setattr(push, "send", lambda *args: 410)
    client.post("/api/push/test", headers=cafe.h)
    assert db.query(push.PushSubscription).count() == 0


def test_a_notification_goes_out_sealed_and_signed(monkeypatch):
    sent = {}

    def post(url, content, headers, timeout):
        sent.update(url=url, content=content, headers=headers)
        return httpx.Response(201)

    monkeypatch.setattr(push.httpx, "post", post)
    assert SEND(APPLE, PHONE_PUBLIC, AUTH, {"title": "Approve a deal"}) == 201
    assert sent["url"] == APPLE and b"Approve" not in sent["content"]
    assert sent["headers"]["Content-Encoding"] == "aes128gcm"
    assert sent["headers"]["Authorization"].startswith("vapid t=")


def test_a_push_service_that_is_away_does_not_stop_the_next_phone(client, signup, monkeypatch, db):
    cafe, told = signup(), []
    google = "https://fcm.googleapis.com/fcm/send/abc"
    for endpoint in (APPLE, google):
        body = {**PHONE, "endpoint": endpoint}
        assert client.post("/api/push/subscriptions", json=body, headers=cafe.h).is_success

    def send(endpoint, *rest):
        if endpoint == APPLE:
            raise httpx.ConnectError("away")
        told.append(endpoint)
        return 201

    monkeypatch.setattr(push, "send", send)
    client.post("/api/push/test", headers=cafe.h)
    assert told == [google] and db.query(push.PushSubscription).count() == 2
