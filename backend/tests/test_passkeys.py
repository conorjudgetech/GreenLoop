import hashlib
import json
import secrets
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import bytes_to_base64url, encode_cbor

from app.config import settings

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


def refused(r):
    return r.status_code == 403 and r.json()["error"]["code"] == "passkey_refused"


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
