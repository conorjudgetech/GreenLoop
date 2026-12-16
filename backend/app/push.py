import base64
import hashlib
import hmac
import json
import os
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings

CONTACT = "mailto:hello@greenloop.ie"
RECORD_SIZE = 4096
# Source: https://www.secg.org/sec2-v2.pdf
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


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
