import secrets

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_business
from app.config import settings
from app.db import ApiError, get_db
from app.models import Business, Deal

router = APIRouter()


def live() -> bool:
    return settings.payments_mode == "stripe"


def stripe_api():
    import stripe

    stripe.api_key = settings.stripe_secret_key
    return stripe


def start_hold(deal: Deal) -> str | None:
    if not live():
        deal.payment_ref = f"sim_{secrets.token_hex(8)}"
        return None
    # Source: https://docs.stripe.com/payments/place-a-hold-on-a-payment-method
    intent = {"capture_method": "manual", "metadata": {"deal_id": deal.id}}
    seller = deal.seller
    if seller.stripe_account_id and seller.payouts_ready:
        intent["transfer_data"] = {"destination": seller.stripe_account_id}
    product = {"name": deal.listing.title, "description": f"From {seller.name} on GreenLoop"}
    session = stripe_api().checkout.Session.create(
        mode="payment",
        line_items=[
            {
                "quantity": 1,
                "price_data": {
                    "currency": "eur",
                    "unit_amount": deal.price_cents,
                    "product_data": product,
                },
            }
        ],
        payment_intent_data=intent,
        metadata={"deal_id": deal.id},
        client_reference_id=deal.id,
        success_url=f"{settings.public_url}/deals/{deal.id}?paid=1",
        cancel_url=f"{settings.public_url}/deals/{deal.id}",
    )
    return session.url


# Source: https://docs.stripe.com/api/payment_intents/capture
def capture(payment_ref: str | None) -> bool:
    if not live():
        return True
    if not payment_ref:
        return False
    taken = stripe_api().PaymentIntent.capture(payment_ref)
    return bool(getattr(taken, "transfer_data", None))


# Source: https://docs.stripe.com/api/payment_intents/cancel
def release(payment_ref: str | None) -> None:
    if live() and payment_ref:
        stripe_api().PaymentIntent.cancel(payment_ref)


def read_webhook(payload: bytes, signature: str) -> dict:
    if not live():
        raise ApiError(404, "not_found", "Payments are simulated, so there is no webhook.")
    stripe = stripe_api()
    try:
        # Source: https://docs.stripe.com/webhooks#verify-official-libraries
        return stripe.Webhook.construct_event(payload, signature, settings.stripe_webhook_secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise ApiError(400, "bad_signature", "The webhook signature did not match.") from exc


def refused() -> ApiError:
    return ApiError(502, "stripe_refused", "Stripe could not set up payouts just now.")


@router.post("/payouts/start")
def start_payouts(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    if not live():
        business.payouts_ready = True
        db.commit()
        return {"url": "/settings?payouts=ready"}
    stripe = stripe_api()
    try:
        return {"url": payouts_link(db, business, stripe)}
    except stripe.StripeError as exc:
        raise refused() from exc


# Source: https://docs.stripe.com/api/v2/core/accounts/create
ACCOUNTS_VERSION = "2026-11-18.endive"


def new_account(business: Business, stripe) -> str:
    made = stripe.StripeClient(settings.stripe_secret_key).raw_request(
        "post",
        "/v2/core/accounts",
        stripe_version=ACCOUNTS_VERSION,
        display_name=business.name,
        identity={"country": "ie"},
        dashboard="express",
        defaults={
            "responsibilities": {"fees_collector": "application", "losses_collector": "application"}
        },
        configuration={
            "merchant": {"capabilities": {"card_payments": {"requested": True}}},
            "recipient": {
                "capabilities": {"stripe_balance": {"stripe_transfers": {"requested": True}}}
            },
        },
    )
    return made.data["id"]


def payouts_link(db: Session, business: Business, stripe) -> str:
    if not business.stripe_account_id:
        business.stripe_account_id = new_account(business, stripe)
        db.commit()
    # Source: https://docs.stripe.com/connect/accounts-v2/migrate-integration#use-v2-accounts-in-v1-endpoints
    link = stripe.AccountLink.create(
        account=business.stripe_account_id,
        refresh_url=f"{settings.public_url}/settings?payouts=retry",
        return_url=f"{settings.public_url}/settings?payouts=done",
        type="account_onboarding",
    )
    return link.url
