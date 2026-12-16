import base64
import hashlib
import hmac
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from app.auth import current_business
from app.config import settings
from app.db import SessionLocal, get_db, require
from app.models import Business, PushSubscription

router = APIRouter()
pool = ThreadPoolExecutor(max_workers=2)
CONTACT = "mailto:hello@greenloop.ie"
RECORD_SIZE = 4096
# Source: https://www.secg.org/sec2-v2.pdf
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
PUSH_HOSTS = (
    ".push.apple.com",
    "fcm.googleapis.com",
    ".push.services.mozilla.com",
    ".notify.windows.com",
)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def raw(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def sha(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def server_key() -> ec.EllipticCurvePrivateKey:
    seed = HKDF(hashes.SHA256(), 32, salt=None, info=b"greenloop web push")
    number = int.from_bytes(seed.derive(settings.jwt_secret.encode()))
    return ec.derive_private_key(number % (P256_ORDER - 1) + 1, ec.SECP256R1())


# Source: https://www.rfc-editor.org/rfc/rfc8292#section-2
def vapid(endpoint: str, now: float) -> str:
    key, parts = server_key(), urlsplit(endpoint)
    head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = {
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int(now) + 12 * 3600,
        "sub": CONTACT,
    }
    body = f"{head}.{b64(json.dumps(claims).encode())}"
    r, s = decode_dss_signature(key.sign(body.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={body}.{b64(r.to_bytes(32) + s.to_bytes(32))}, k={b64(raw(key.public_key()))}"


# Source: https://www.rfc-editor.org/rfc/rfc8291#section-3.4
def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes = b"", mine=None) -> bytes:
    theirs = unb64(p256dh)
    mine = mine or ec.generate_private_key(ec.SECP256R1())
    ours, salt = raw(mine.public_key()), salt or os.urandom(16)
    shared = mine.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)
    )
    ikm = sha(sha(unb64(auth), shared), b"WebPush: info\x00" + theirs + ours + b"\x01")
    prk = sha(salt, ikm)
    cek = sha(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = sha(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    sealed = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4) + bytes([len(ours)]) + ours + sealed


def send(endpoint: str, p256dh: str, auth: str, note: dict) -> int:
    # Source: https://www.rfc-editor.org/rfc/rfc8030#section-5
    headers = {
        "Authorization": vapid(endpoint, time.time()),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": "86400",
        "Urgency": "high",
    }
    body = encrypt(json.dumps(note).encode(), p256dh, auth)
    return httpx.post(endpoint, content=body, headers=headers, timeout=10).status_code


def later(db: Session, business_id: str, title: str, body: str, url: str) -> None:
    db.info.setdefault("push", []).append((business_id, {"title": title, "body": body, "url": url}))


def deliver(waiting: list[tuple[str, dict]]) -> None:
    with SessionLocal() as db:
        for business_id, note in waiting:
            mine = select(PushSubscription).where(PushSubscription.business_id == business_id)
            for sub in db.scalars(mine).all():
                try:
                    status = send(sub.endpoint, sub.p256dh, sub.auth, note)
                except httpx.HTTPError:
                    continue
                if status in (404, 410):
                    db.delete(sub)
        db.commit()


@event.listens_for(Session, "after_commit")
def sent_after_commit(session: Session) -> None:
    if waiting := session.info.pop("push", None):
        pool.submit(deliver, waiting)


@event.listens_for(Session, "after_rollback")
def dropped_after_rollback(session: Session) -> None:
    session.info.pop("push", None)


class Keys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=100)
    auth: str = Field(min_length=16, max_length=30)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: Keys


class Ending(BaseModel):
    endpoint: str = Field(max_length=2048)


def known_service(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host.endswith(end) for end in PUSH_HOSTS)


@router.get("/push/key")
def key():
    return {"key": b64(raw(server_key().public_key()))}


@router.post("/push/subscriptions", status_code=201)
def subscribe(
    body: Subscription,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    require(
        known_service(body.endpoint),
        422,
        "unknown_push_service",
        "That browser's push service is not one GreenLoop sends to.",
    )
    db.execute(delete(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    db.add(
        PushSubscription(business_id=business.id, endpoint=body.endpoint, **body.keys.model_dump())
    )
    db.commit()
    return {"status": "on"}


@router.post("/push/subscriptions/removal")
def unsubscribe(
    body: Ending,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    mine = (PushSubscription.endpoint == body.endpoint, PushSubscription.business_id == business.id)
    db.execute(delete(PushSubscription).where(*mine))
    db.commit()
    return {"status": "off"}


@router.post("/push/test")
def test(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    later(
        db,
        business.id,
        "Notifications are on",
        "GreenLoop will tell you here when something needs you.",
        "/home",
    )
    db.commit()
    return {"status": "sent"}
