from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url, options_to_json_dict, parse_client_data_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.auth import current_business
from app.config import settings
from app.db import ApiError, get_db, get_or_404, require, utcnow
from app.models import Business, Deal, Passkey, PasskeyChallenge

router = APIRouter()
# Source: https://www.w3.org/TR/webauthn-3/#sctn-timeout-recommended-range
CEREMONY = timedelta(minutes=5)
# Source: https://www.w3.org/TR/webauthn-3/#enum-userVerificationRequirement
REQUIRED = UserVerificationRequirement.REQUIRED


# Source: https://www.w3.org/TR/webauthn-3/#rp-id
def rp_id() -> str:
    return urlparse(settings.public_url).hostname or "localhost"


def origin() -> str:
    url = urlparse(settings.public_url)
    return f"{url.scheme}://{url.netloc}"


def passkeys_of(db: Session, business: Business) -> list[Passkey]:
    query = select(Passkey).where(Passkey.business_id == business.id).order_by(Passkey.created_at)
    return list(db.scalars(query))


def passkey_out(passkey: Passkey) -> dict:
    return {"id": passkey.id, "label": passkey.label, "created_at": passkey.created_at.isoformat()}


def descriptors(passkeys: list[Passkey]) -> list[PublicKeyCredentialDescriptor]:
    return [PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id)) for p in passkeys]


def new_challenge(db: Session, business: Business, purpose: str, challenge: bytes,
                  deal: Deal | None = None) -> None:
    db.add(PasskeyChallenge(business_id=business.id, purpose=purpose, challenge=bytes_to_base64url(
        challenge), deal_id=deal.id if deal else None))
    db.commit()


def refused() -> ApiError:
    return ApiError(403, "passkey_refused", "That passkey did not match.")


def use_challenge(db: Session, business: Business, purpose: str, answer: dict,
                  deal: Deal | None = None) -> bytes:
    try:
        client_data = base64url_to_bytes(answer["response"]["clientDataJSON"])
        challenge = bytes_to_base64url(parse_client_data_json(client_data).challenge)
    except (KeyError, TypeError, ValueError, WebAuthnException) as exc:
        raise refused() from exc
    used = db.execute(
        update(PasskeyChallenge)
        .where(
            PasskeyChallenge.challenge == challenge,
            PasskeyChallenge.business_id == business.id,
            PasskeyChallenge.purpose == purpose,
            PasskeyChallenge.deal_id == (deal.id if deal else None),
            PasskeyChallenge.used_at.is_(None),
            PasskeyChallenge.created_at > utcnow() - CEREMONY,
        )
        .values(used_at=utcnow())
    )
    db.commit()
    if used.rowcount != 1:
        raise refused()
    return base64url_to_bytes(challenge)


def needs_passkey(db: Session, business: Business, deal: Deal) -> bool:
    if deal.price_cents == 0:
        return False
    if passkeys_of(db, business):
        return True
    require(settings.passkeys != "required", 409, "add_passkey",
            "Add a passkey in Settings to approve deals with a price.")
    return False


def check_answer(db: Session, business: Business, purpose: str, answer: dict,
                 deal: Deal | None = None) -> Passkey:
    expected = use_challenge(db, business, purpose, answer, deal)
    passkey = db.scalar(select(Passkey).where(
        Passkey.business_id == business.id, Passkey.credential_id == answer.get("id")))
    if passkey is None:
        raise refused()
    try:
        verified = verify_authentication_response(
            credential=answer, expected_challenge=expected, expected_rp_id=rp_id(),
            expected_origin=origin(), credential_public_key=passkey.public_key,
            # Source: https://www.w3.org/TR/webauthn-3/#sctn-sign-counter
            credential_current_sign_count=passkey.sign_count, require_user_verification=True,
        )
    except (WebAuthnException, ValueError) as exc:
        raise refused() from exc
    passkey.sign_count = verified.new_sign_count
    return passkey


# See also: https://www.w3.org/TR/webauthn-3/#sctn-verifying-assertion
def check_approval(db: Session, business: Business, deal: Deal, answer: dict | None) -> None:
    if not needs_passkey(db, business, deal):
        return
    require(answer is not None, 403, "passkey_needed", "Approve with your passkey.")
    check_answer(db, business, "approve", answer, deal)


def own_passkey(db: Session, business: Business, passkey_id: str) -> Passkey:
    passkey = get_or_404(db, Passkey, passkey_id, "That passkey")
    require(passkey.business_id == business.id, 404, "not_found", "That passkey was not found.")
    return passkey


@router.get("/passkeys")
def list_passkeys(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    return [passkey_out(p) for p in passkeys_of(db, business)]


@router.post("/passkeys/start")
def start_adding(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    options = generate_registration_options(
        rp_id=rp_id(),
        rp_name="GreenLoop",
        # Source: https://www.w3.org/TR/webauthn-3/#sctn-user-handle-privacy
        user_id=business.id.encode(),
        user_name=business.email,
        user_display_name=business.name,
        timeout=int(CEREMONY.total_seconds() * 1000),
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=REQUIRED,
        ),
        exclude_credentials=descriptors(passkeys_of(db, business)),
    )
    new_challenge(db, business, "add", options.challenge)
    return options_to_json_dict(options)


class NewPasskey(BaseModel):
    credential: dict
    label: str = Field("Passkey", min_length=1, max_length=60)


@router.post("/passkeys/finish", status_code=201)
def finish_adding(
    body: NewPasskey, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    expected = use_challenge(db, business, "add", body.credential)
    try:
        verified = verify_registration_response(
            credential=body.credential, expected_challenge=expected, expected_rp_id=rp_id(),
            expected_origin=origin(), require_user_verification=True,
        )
    except (WebAuthnException, ValueError) as exc:
        raise refused() from exc
    credential_id = bytes_to_base64url(verified.credential_id)
    taken = db.scalar(select(Passkey).where(Passkey.credential_id == credential_id))
    require(taken is None, 409, "passkey_taken", "That passkey is already added.")
    passkey = Passkey(business_id=business.id, credential_id=credential_id,
                      public_key=verified.credential_public_key, sign_count=verified.sign_count,
                      label=body.label.strip() or "Passkey")
    db.add(passkey)
    db.commit()
    return passkey_out(passkey)


@router.post("/passkeys/{passkey_id}/removal")
def removal_options(
    passkey_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    passkey = own_passkey(db, business, passkey_id)
    options = generate_authentication_options(
        rp_id=rp_id(),
        timeout=int(CEREMONY.total_seconds() * 1000),
        allow_credentials=descriptors([passkey]),
        user_verification=REQUIRED,
    )
    new_challenge(db, business, "remove", options.challenge)
    return options_to_json_dict(options)


class Removal(BaseModel):
    passkey: dict | None = None


@router.delete("/passkeys/{passkey_id}", status_code=204)
def remove_passkey(
    passkey_id: str, body: Removal | None = None,
    business: Business = Depends(current_business), db: Session = Depends(get_db),
):
    passkey = own_passkey(db, business, passkey_id)
    answer = body and body.passkey
    require(answer is not None, 403, "passkey_needed", "Remove with this passkey.")
    if check_answer(db, business, "remove", answer).id != passkey.id:
        raise refused()
    db.delete(passkey)
    db.commit()
    return Response(status_code=204)


@router.post("/deals/{deal_id}/passkey")
def approval_options(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    deal = get_or_404(db, Deal, deal_id, "That deal")
    require(business.id in (deal.seller_id, deal.buyer_id), 403, "not_yours",
            "That deal is not yours.")
    if not needs_passkey(db, business, deal):
        return {"needed": False}
    options = generate_authentication_options(
        rp_id=rp_id(),
        timeout=int(CEREMONY.total_seconds() * 1000),
        allow_credentials=descriptors(passkeys_of(db, business)),
        user_verification=REQUIRED,
    )
    new_challenge(db, business, "approve", options.challenge, deal)
    return {"needed": True, "options": options_to_json_dict(options)}
