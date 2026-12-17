import hashlib
import json
import secrets
import struct
import time
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select, update
from webauthn.helpers import bytes_to_base64url, encode_cbor

from app import deals
from app.config import Settings, settings
from app.db import utcnow
from app.models import Deal, Passkey, PasskeyChallenge
from tests.conftest import at_once

ORIGIN = "http://localhost:5301"


class Authenticator:
    def __init__(self, counts=True):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = secrets.token_bytes(32)
        self.counts = counts
        self.sign_count = 0

    # Source: https://www.w3.org/TR/webauthn-3/#sctn-encoded-credPubKey-examples
    def cose_key(self) -> bytes:
        point = self.key.public_key().public_numbers()
        return encode_cbor(
            {1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32, "big"), -3: point.y.to_bytes(32, "big")}
        )

    # Source: https://www.w3.org/TR/webauthn-3/#sctn-authenticator-data
    def auth_data(self, flags: int, rp_id: str, attested: bytes = b"") -> bytes:
        rp_id_hash = hashlib.sha256(rp_id.encode()).digest()
        return rp_id_hash + bytes([flags]) + struct.pack(">I", self.sign_count) + attested

    def client_data(self, kind: str, challenge: str, origin: str) -> bytes:
        body = {"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}
        return json.dumps(body).encode()

    def answer(self, response: dict) -> dict:
        credential_id = bytes_to_base64url(self.credential_id)
        return {
            "id": credential_id,
            "rawId": credential_id,
            "type": "public-key",
            "response": response,
            "clientExtensionResults": {},
        }

    def create(self, options: dict, origin=ORIGIN) -> dict:
        # Source: https://www.w3.org/TR/webauthn-3/#sctn-attested-credential-data
        attested = (
            bytes(16)
            + struct.pack(">H", len(self.credential_id))
            + self.credential_id
            + self.cose_key()
        )
        auth_data = self.auth_data(0x45, options["rp"]["id"], attested)
        # Source: https://www.w3.org/TR/webauthn-3/#sctn-none-attestation
        attestation = encode_cbor({"fmt": "none", "attStmt": {}, "authData": auth_data})
        client_data = self.client_data("webauthn.create", options["challenge"], origin)
        return self.answer(
            {
                "clientDataJSON": bytes_to_base64url(client_data),
                "attestationObject": bytes_to_base64url(attestation),
                "transports": ["internal"],
            }
        )

    def get(self, options: dict, origin=ORIGIN) -> dict:
        if self.counts:
            self.sign_count += 1
        auth_data = self.auth_data(0x05, options["rpId"])
        client_data = self.client_data("webauthn.get", options["challenge"], origin)
        # Source: https://www.w3.org/TR/webauthn-3/#sctn-op-get-assertion
        signed = auth_data + hashlib.sha256(client_data).digest()
        signature = self.key.sign(signed, ec.ECDSA(hashes.SHA256()))
        return self.answer(
            {
                "clientDataJSON": bytes_to_base64url(client_data),
                "authenticatorData": bytes_to_base64url(auth_data),
                "signature": bytes_to_base64url(signature),
            }
        )


def add_passkey(client, party, device=None, label="iPhone"):
    device = device or Authenticator()
    options = client.post("/api/passkeys/start", headers=party.h).json()
    body = {"credential": device.create(options), "label": label}
    r = client.post("/api/passkeys/finish", json=body, headers=party.h)
    assert r.status_code == 201, r.text
    return device


def ask(client, party, deal_id):
    return client.post(f"/api/deals/{deal_id}/passkey", headers=party.h)


def approve(client, party, deal_id, answer=None):
    body = {"passkey": answer} if answer else None
    return client.post(f"/api/deals/{deal_id}/approve", json=body, headers=party.h)


def only_passkey(client, party):
    [passkey] = client.get("/api/passkeys", headers=party.h).json()
    return passkey["id"]


def removal(client, party, passkey_id):
    return client.post(f"/api/passkeys/{passkey_id}/removal", headers=party.h).json()


def remove(client, party, passkey_id, answer=None):
    body = {"passkey": answer} if answer else None
    return client.request("DELETE", f"/api/passkeys/{passkey_id}", json=body, headers=party.h)


def refused(r):
    return r.status_code == 403 and r.json()["error"]["code"] == "passkey_refused"


def still_waiting(client, party, deal_id):
    deal = client.get(f"/api/deals/{deal_id}", headers=party.h).json()
    return deal["status"] == "agreed" and deal["next"] == "approve"


@pytest.fixture
def signed(client, agreed):
    aine, candles, deal_id = agreed
    device = add_passkey(client, aine)
    return aine, candles, deal_id, device


def test_adding_a_passkey_lists_it_by_its_label(client, signup):
    aine = signup()
    add_passkey(client, aine, label="iPad")
    [passkey] = client.get("/api/passkeys", headers=aine.h).json()
    assert passkey["label"] == "iPad" and set(passkey) == {"id", "label", "created_at"}


def test_adding_the_same_passkey_twice_is_refused(client, signup):
    aine = signup()
    device = add_passkey(client, aine)
    options = client.post("/api/passkeys/start", headers=aine.h).json()
    assert options["excludeCredentials"][0]["id"] == bytes_to_base64url(device.credential_id)
    r = client.post(
        "/api/passkeys/finish", json={"credential": device.create(options)}, headers=aine.h
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "passkey_taken"


def test_a_passkey_made_on_another_site_cannot_be_added(client, signup):
    aine = signup()
    options = client.post("/api/passkeys/start", headers=aine.h).json()
    answer = Authenticator().create(options, origin="https://greenloop.example.net")
    assert refused(client.post("/api/passkeys/finish", json={"credential": answer}, headers=aine.h))
    assert client.get("/api/passkeys", headers=aine.h).json() == []


def test_the_options_ask_for_the_owner_on_their_own_device(client, signup):
    aine = signup()
    options = client.post("/api/passkeys/start", headers=aine.h).json()
    assert options["rp"]["id"] == "localhost"
    assert options["authenticatorSelection"]["authenticatorAttachment"] == "platform"
    assert options["authenticatorSelection"]["userVerification"] == "required"
    assert options["user"]["name"] == aine.email


def test_the_relying_party_is_the_host_in_the_public_url(client, signup, monkeypatch):
    monkeypatch.setattr(settings, "public_url", "https://greenloop.ie")
    aine = signup()
    assert client.post("/api/passkeys/start", headers=aine.h).json()["rp"]["id"] == "greenloop.ie"


def test_a_passkey_is_removed_only_by_its_own_business(client, signup):
    aine, other = signup(), signup("Ringsend Upholstery", "Ringsend")
    device = add_passkey(client, aine)
    passkey_id = only_passkey(client, aine)
    assert client.post(f"/api/passkeys/{passkey_id}/removal", headers=other.h).status_code == 404
    answer = device.get(removal(client, aine, passkey_id))
    assert remove(client, other, passkey_id, answer).status_code == 404
    assert remove(client, aine, passkey_id, answer).status_code == 204
    assert client.get("/api/passkeys", headers=aine.h).json() == []


def test_a_signed_session_alone_cannot_remove_a_passkey(client, signup):
    aine = signup()
    add_passkey(client, aine)
    passkey_id = only_passkey(client, aine)
    r = remove(client, aine, passkey_id)
    assert r.status_code == 403 and r.json()["error"]["code"] == "passkey_needed"
    assert only_passkey(client, aine) == passkey_id


def test_the_removal_options_name_only_that_passkey(client, signup):
    aine = signup()
    add_passkey(client, aine, label="iPad")
    device = add_passkey(client, aine)
    passkey_id = client.get("/api/passkeys", headers=aine.h).json()[-1]["id"]
    options = removal(client, aine, passkey_id)
    assert [c["id"] for c in options["allowCredentials"]] == [
        bytes_to_base64url(device.credential_id)
    ]
    assert options["userVerification"] == "required"


def test_another_passkey_of_the_same_business_cannot_remove_this_one(client, signup):
    aine = signup()
    add_passkey(client, aine, label="iPad")
    phone = add_passkey(client, aine)
    ipad_id = client.get("/api/passkeys", headers=aine.h).json()[0]["id"]
    assert refused(remove(client, aine, ipad_id, phone.get(removal(client, aine, ipad_id))))
    assert len(client.get("/api/passkeys", headers=aine.h).json()) == 2


def test_a_challenge_made_for_approving_cannot_remove_a_passkey(client, signed):
    aine, _, deal_id, device = signed
    passkey_id = only_passkey(client, aine)
    answer = device.get(ask(client, aine, deal_id).json()["options"])
    assert refused(remove(client, aine, passkey_id, answer))
    assert only_passkey(client, aine) == passkey_id


def test_a_challenge_made_for_removing_cannot_approve(client, signed):
    aine, _, deal_id, device = signed
    answer = device.get(removal(client, aine, only_passkey(client, aine)))
    assert refused(approve(client, aine, deal_id, answer))
    assert still_waiting(client, aine, deal_id)


def test_a_removal_challenge_used_twice_is_refused(client, signup):
    aine = signup()
    device = add_passkey(client, aine, Authenticator(counts=False))
    answer = device.get(removal(client, aine, only_passkey(client, aine)))
    assert remove(client, aine, only_passkey(client, aine), answer).status_code == 204
    add_passkey(client, aine, device)
    assert refused(remove(client, aine, only_passkey(client, aine), answer))
    assert len(client.get("/api/passkeys", headers=aine.h).json()) == 1


def test_a_garbled_removal_is_refused(client, signup):
    aine = signup()
    add_passkey(client, aine)
    passkey_id = only_passkey(client, aine)
    assert refused(remove(client, aine, passkey_id, {"id": "x", "response": {}}))
    assert only_passkey(client, aine) == passkey_id


def test_an_expired_removal_challenge_is_refused(client, db, signup):
    aine = signup()
    device = add_passkey(client, aine)
    passkey_id = only_passkey(client, aine)
    options = removal(client, aine, passkey_id)
    db.execute(update(PasskeyChallenge).values(created_at=utcnow() - timedelta(minutes=6)))
    db.commit()
    assert refused(remove(client, aine, passkey_id, device.get(options)))
    assert only_passkey(client, aine) == passkey_id


def test_another_business_removal_challenge_is_refused(client, signup):
    aine, other = signup(), signup("Ringsend Upholstery", "Ringsend")
    device = add_passkey(client, aine)
    add_passkey(client, other)
    passkey_id = only_passkey(client, aine)
    options = removal(client, other, only_passkey(client, other))
    assert refused(remove(client, aine, passkey_id, device.get(options)))
    assert only_passkey(client, aine) == passkey_id


def test_a_removal_signed_on_another_site_is_refused(client, signup):
    aine = signup()
    device = add_passkey(client, aine)
    passkey_id = only_passkey(client, aine)
    answer = device.get(removal(client, aine, passkey_id), "https://greenloop.example")
    assert refused(remove(client, aine, passkey_id, answer))
    assert only_passkey(client, aine) == passkey_id


def test_both_owners_approving_with_passkeys_at_the_same_moment_still_holds_the_money(
    client, file_db, agreed, monkeypatch
):
    aine, candles, deal_id = agreed
    client.post("/api/card/start", headers=candles.h)
    parties = [(party, add_passkey(client, party)) for party in (aine, candles)]
    answers = [
        (party, device.get(ask(client, party, deal_id).json()["options"]))
        for party, device in parties
    ]
    approve_as = deals.approve_as
    monkeypatch.setattr(deals, "approve_as", lambda *args: time.sleep(0.3) or approve_as(*args))
    done = at_once(
        *[
            lambda party=party, answer=answer: approve(client, party, deal_id, answer)
            for party, answer in answers
        ]
    )
    assert [r.status_code for r in done] == [200, 200]
    assert client.get(f"/api/deals/{deal_id}", headers=aine.h).json()["status"] == "paid"


def test_a_priced_deal_needs_no_passkey_when_the_business_has_none(client, agreed):
    aine, _, deal_id = agreed
    assert ask(client, aine, deal_id).json() == {"needed": False}
    assert approve(client, aine, deal_id).json()["deal"]["seller_approved_at"]


def test_a_free_deal_never_needs_a_passkey(client, signup, listing, monkeypatch):
    monkeypatch.setattr(settings, "passkeys", "required")
    seller, buyer = signup(), signup("Ringsend Upholstery", "Ringsend")
    add_passkey(client, seller)
    item = listing(seller, "10 kg coffee grounds")["listing"]
    deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=buyer.h).json()
    assert ask(client, seller, deal["id"]).json() == {"needed": False}
    assert approve(client, seller, deal["id"]).json()["deal"]["status"] == "approved"


def test_when_passkeys_are_required_the_owner_is_sent_to_add_one(client, agreed, monkeypatch):
    monkeypatch.setattr(settings, "passkeys", "required")
    aine, _, deal_id = agreed
    for r in (ask(client, aine, deal_id), approve(client, aine, deal_id)):
        assert r.status_code == 409 and r.json()["error"]["code"] == "add_passkey"
    assert still_waiting(client, aine, deal_id)


def test_a_business_with_a_passkey_cannot_approve_a_priced_deal_with_the_button_alone(
    client, signed
):
    aine, _, deal_id, _ = signed
    r = approve(client, aine, deal_id)
    assert r.status_code == 403 and r.json()["error"]["code"] == "passkey_needed"
    assert still_waiting(client, aine, deal_id)


def reserve(client, party, listing_id):
    return client.post(f"/api/listings/{listing_id}/reserve", json={}, headers=party.h)


def test_reserving_at_a_price_waits_for_the_passkey_of_a_buyer_who_has_one(client, signup, listing):
    aine = signup()
    kitchen = signup("Smithfield Community Kitchen", "Smithfield")
    device = add_passkey(client, kitchen)
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    deal = reserve(client, kitchen, item["id"]).json()
    assert deal["price_cents"] > 0 and deal["buyer_approved_at"] is None
    assert deal["next"] == "approve"
    seen = client.get(f"/api/deals/{deal['id']}", headers=kitchen.h).json()
    assert seen["events"][-1]["kind"] == "reserved"
    r = approve(client, kitchen, deal["id"])
    assert r.status_code == 403 and r.json()["error"]["code"] == "passkey_needed"
    options = ask(client, kitchen, deal["id"]).json()["options"]
    assert approve(client, kitchen, deal["id"], device.get(options)).status_code == 200
    seen = client.get(f"/api/deals/{deal['id']}", headers=kitchen.h).json()
    assert seen["buyer_approved_at"] and seen["next"] == "wait"


def test_a_sellers_rule_holds_nothing_until_the_buyer_approves_with_the_passkey(
    client, db, signup, listing
):
    aine = signup(auto_approve_sales=True)
    kitchen = signup("Smithfield Community Kitchen", "Smithfield")
    device = add_passkey(client, kitchen)
    client.post("/api/card/start", headers=kitchen.h)
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    made = reserve(client, kitchen, item["id"]).json()
    deal = db.get(Deal, made["id"])
    assert deal.seller_approved_at and deal.buyer_approved_at is None
    assert (deal.status, deal.payment_ref) == ("agreed", None)
    options = ask(client, kitchen, deal.id).json()["options"]
    assert approve(client, kitchen, deal.id, device.get(options)).status_code == 200
    db.refresh(deal)
    assert deal.status == "paid" and deal.payment_ref


def test_when_passkeys_are_required_nothing_with_a_price_is_reserved_without_one(
    client, db, signup, listing, monkeypatch
):
    aine = signup()
    kitchen = signup("Smithfield Community Kitchen", "Smithfield")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    monkeypatch.setattr(settings, "passkeys", "required")
    r = reserve(client, kitchen, item["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "add_passkey"
    assert db.scalar(select(func.count()).select_from(Deal)) == 0


def test_a_buyer_with_a_passkey_reserves_something_free_at_once(client, signup, listing):
    aine = signup()
    kitchen = signup("Smithfield Community Kitchen", "Smithfield")
    add_passkey(client, kitchen)
    item = listing(aine, "2 kg of spent coffee grounds, free")["listing"]
    deal = reserve(client, kitchen, item["id"]).json()
    assert deal["price_cents"] == 0 and deal["buyer_approved_at"]


def test_the_signed_answer_approves_the_deal_and_keeps_the_sign_count(client, db, signed):
    aine, _, deal_id, device = signed
    options = ask(client, aine, deal_id).json()["options"]
    assert options["userVerification"] == "required" and options["rpId"] == "localhost"
    r = approve(client, aine, deal_id, device.get(options))
    assert r.status_code == 200 and r.json()["deal"]["next"] == "wait"
    assert db.scalar(select(Passkey.sign_count)) == 1


def test_a_passkey_that_never_counts_still_works(client, agreed):
    aine, _, deal_id = agreed
    device = add_passkey(client, aine, Authenticator(counts=False))
    options = ask(client, aine, deal_id).json()["options"]
    assert approve(client, aine, deal_id, device.get(options)).status_code == 200


def test_the_buyer_pays_with_its_passkey_and_the_card_is_held(client, agreed):
    aine, candles, deal_id = agreed
    approve(client, aine, deal_id)
    device = add_passkey(client, candles)
    answer = device.get(ask(client, candles, deal_id).json()["options"])
    body = approve(client, candles, deal_id, answer).json()
    assert body["deal"]["status"] == "paid" and "checkout_url" not in body


def test_a_wrong_challenge_is_refused(client, signed):
    aine, _, deal_id, device = signed
    options = ask(client, aine, deal_id).json()["options"]
    options["challenge"] = bytes_to_base64url(secrets.token_bytes(64))
    assert refused(approve(client, aine, deal_id, device.get(options)))
    assert still_waiting(client, aine, deal_id)


def test_a_challenge_used_twice_is_refused(client, signup, listing):
    seller = signup()
    device = add_passkey(client, seller, Authenticator(counts=False))
    item = listing(seller, "10 hessian coffee sacks")["listing"]
    buyers = [signup(name, "Ringsend") for name in ("Ringsend Upholstery", "Ringsend Bikes")]
    first, second = (
        client.post(
            f"/api/listings/{item['id']}/reserve", json={"quantity": 1}, headers=b.h
        ).json()["id"]
        for b in buyers
    )
    answer = device.get(ask(client, seller, first).json()["options"])
    assert approve(client, seller, first, answer).status_code == 200
    ask(client, seller, second)
    assert refused(approve(client, seller, second, answer))
    assert refused(approve(client, seller, first, answer))
    assert still_waiting(client, seller, second)


def test_an_expired_challenge_is_refused(client, db, signed):
    aine, _, deal_id, device = signed
    options = ask(client, aine, deal_id).json()["options"]
    db.execute(update(PasskeyChallenge).values(created_at=utcnow() - timedelta(minutes=6)))
    db.commit()
    assert refused(approve(client, aine, deal_id, device.get(options)))
    assert still_waiting(client, aine, deal_id)


def test_a_challenge_for_another_deal_is_refused(client, signed, signup, listing):
    aine, _, deal_id, device = signed
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    buyer = signup("Ringsend Upholstery", "Ringsend")
    other = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=buyer.h).json()
    answer = device.get(ask(client, aine, other["id"]).json()["options"])
    assert refused(approve(client, aine, deal_id, answer))
    assert still_waiting(client, aine, deal_id)


def test_a_challenge_made_for_adding_a_passkey_cannot_approve(client, signed):
    aine, _, deal_id, device = signed
    options = client.post("/api/passkeys/start", headers=aine.h).json()
    assert refused(approve(client, aine, deal_id, device.get({**options, "rpId": "localhost"})))
    assert still_waiting(client, aine, deal_id)


def test_another_business_passkey_is_refused(client, signed):
    aine, candles, deal_id, _ = signed
    theirs = add_passkey(client, candles)
    answer = theirs.get(ask(client, aine, deal_id).json()["options"])
    assert refused(approve(client, aine, deal_id, answer))
    assert still_waiting(client, aine, deal_id)


def test_another_business_challenge_is_refused(client, signed):
    aine, candles, deal_id, device = signed
    add_passkey(client, candles)
    answer = device.get(ask(client, candles, deal_id).json()["options"])
    assert refused(approve(client, aine, deal_id, answer))
    assert still_waiting(client, aine, deal_id)


def test_a_wrong_origin_is_refused(client, signed):
    aine, _, deal_id, device = signed
    options = ask(client, aine, deal_id).json()["options"]
    assert refused(approve(client, aine, deal_id, device.get(options, "https://greenloop.example")))
    assert still_waiting(client, aine, deal_id)


def test_a_sign_count_that_went_backwards_is_refused(client, db, signed):
    aine, _, deal_id, device = signed
    db.execute(update(Passkey).values(sign_count=5))
    db.commit()
    options = ask(client, aine, deal_id).json()["options"]
    assert refused(approve(client, aine, deal_id, device.get(options)))
    assert still_waiting(client, aine, deal_id)


def test_a_garbled_answer_is_refused(client, signed):
    aine, _, deal_id, _ = signed
    assert refused(approve(client, aine, deal_id, {"id": "x", "response": {}}))


def test_only_the_parties_can_ask_for_a_deal_passkey(client, agreed, signup):
    other = signup("Ringsend Upholstery", "Ringsend")
    assert ask(client, other, agreed[2]).status_code == 403


def test_deleting_the_account_removes_its_passkeys(client, db, signed):
    aine = signed[0]
    assert client.delete("/api/me", headers=aine.h).status_code == 204
    assert db.scalar(select(Passkey)) is None and db.scalar(select(Deal.status)) == "cancelled"


def test_an_unknown_passkeys_setting_is_refused():
    assert Settings({"PASSKEYS": "sometimes"}).problems() == [
        "PASSKEYS must be optional or required."
    ]
