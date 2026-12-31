import logging
import secrets

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_business
from app.config import settings
from app.db import ApiError, get_db, require
from app.models import Business, Deal

router = APIRouter()
log = logging.getLogger("greenloop.payments")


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
    if not live() or not payment_ref:
        return
    stripe = stripe_api()
    try:
        stripe.PaymentIntent.cancel(payment_ref)
    except stripe.InvalidRequestError:
        if stripe.PaymentIntent.retrieve(payment_ref).status != "canceled":
            raise


def released(payment_ref: str | None) -> bool:
    try:
        release(payment_ref)
    except stripe_api().StripeError as exc:
        log.warning("Stripe did not release a hold: %s", type(exc).__name__)
        return False
    return True


def read_webhook(payload: bytes, signature: str) -> dict:
    if not live():
        raise ApiError(404, "not_found", "Payments are simulated, so there is no webhook.")
    stripe = stripe_api()
    try:
        # Source: https://docs.stripe.com/webhooks#verify-official-libraries
        return stripe.Webhook.construct_event(payload, signature, settings.stripe_webhook_secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise ApiError(400, "bad_signature", "The webhook signature did not match.") from exc


def refused(exc: Exception) -> ApiError:
    log.warning("Stripe refused a set-up: %s", exc)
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
        raise refused(exc) from exc


# Source: https://docs.stripe.com/api/v2/core/accounts/create
ACCOUNTS_VERSION = "2026-11-18.endive"


def new_account(business: Business, stripe) -> str:
    made = stripe.StripeClient(settings.stripe_secret_key).raw_request(
        "post",
        "/v2/core/accounts",
        stripe_version=ACCOUNTS_VERSION,
        display_name=business.name,
        contact_email=business.email,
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


# Source: https://docs.stripe.com/connect/accounts-v2/migrate-integration#use-v2-accounts-in-v1-endpoints
def onboarded(db: Session, business: Business, stripe) -> bool:
    account = stripe.Account.retrieve(business.stripe_account_id)
    business.payouts_ready = bool(account.get("charges_enabled") and account.get("payouts_enabled"))
    db.commit()
    return business.payouts_ready


def payouts_link(db: Session, business: Business, stripe) -> str:
    if not business.stripe_account_id:
        business.stripe_account_id = new_account(business, stripe)
        db.commit()
    elif onboarded(db, business, stripe):
        return "/settings?payouts=ready"
    # Source: https://docs.stripe.com/connect/accounts-v2/migrate-integration#use-v2-accounts-in-v1-endpoints
    link = stripe.AccountLink.create(
        account=business.stripe_account_id,
        refresh_url=f"{settings.public_url}/settings?payouts=retry",
        return_url=f"{settings.public_url}/settings?payouts=done",
        type="account_onboarding",
    )
    return link.url


SIMULATED_CARD = {
    "card_payment_method_id": "pm_sim_visa",
    "card_brand": "visa",
    "card_last4": "4242",
}
# Source: https://docs.stripe.com/testing#cards
STRIPE_TEST_CARD = "pm_card_visa"


def is_test_key() -> bool:
    return settings.stripe_secret_key.startswith("sk_test_")


def demo_card(business: Business) -> dict:
    if not live():
        return SIMULATED_CARD
    if not is_test_key():
        return {}
    stripe = stripe_api()
    try:
        # Source: https://docs.stripe.com/api/customers/create
        customer = stripe.Customer.create(
            email=business.email, name=business.name, metadata={"business_id": business.id}
        )
        # Source: https://docs.stripe.com/api/payment_methods/attach
        # Source: https://docs.stripe.com/api/setup_intents/create#create_setup_intent-customer
        # Source: https://docs.stripe.com/api/setup_intents/create#create_setup_intent-usage
        setup = stripe.SetupIntent.create(
            customer=customer.id,
            payment_method=STRIPE_TEST_CARD,
            confirm=True,
            usage="off_session",
            automatic_payment_methods={"enabled": True, "allow_redirects": "never"},
            expand=["payment_method"],
        )
    except stripe.StripeError as exc:
        log.warning("Stripe refused the demo card: %s", type(exc).__name__)
        return {}
    card = {"stripe_customer_id": customer.id}
    if setup["status"] == "succeeded":
        method = setup["payment_method"]
        card |= {
            "card_payment_method_id": method["id"],
            "card_brand": method["card"]["brand"],
            "card_last4": method["card"]["last4"],
        }
    return card


def card_out(business: Business) -> dict:
    return {"card_brand": business.card_brand, "card_last4": business.card_last4}


def hold_on_card(deal: Deal) -> str | None:
    buyer = deal.buyer
    if not buyer.card_payment_method_id:
        return None
    if not live():
        return f"sim_{secrets.token_hex(8)}"
    stripe = stripe_api()
    extra = {}
    seller = deal.seller
    if seller.stripe_account_id and seller.payouts_ready:
        extra["transfer_data"] = {"destination": seller.stripe_account_id}
    try:
        # Source: https://docs.stripe.com/payments/checkout/save-and-reuse?payment-ui=stripe-hosted#charge-the-payment-method-later
        # Source: https://docs.stripe.com/api/payment_intents/create#create_payment_intent-capture_method
        # Source: https://docs.stripe.com/api/payment_intents/create#create_payment_intent-automatic_payment_methods-allow_redirects
        # Source: https://docs.stripe.com/api/idempotent_requests
        intent = stripe.PaymentIntent.create(
            amount=deal.price_cents,
            currency="eur",
            customer=buyer.stripe_customer_id,
            payment_method=buyer.card_payment_method_id,
            off_session=True,
            confirm=True,
            capture_method="manual",
            automatic_payment_methods={"enabled": True, "allow_redirects": "never"},
            metadata={"deal_id": deal.id},
            idempotency_key=f"hold-{deal.id}-{buyer.card_payment_method_id}",
            **extra,
        )
    except stripe.StripeError:
        return None
    if intent["status"] != "requires_capture":
        release(intent["id"])
        return None
    return intent["id"]


def keep_card(db: Session, session_id: str) -> Business | None:
    # Source: https://docs.stripe.com/payments/checkout/save-and-reuse?payment-ui=stripe-hosted#retrieve-the-setupintent
    # Source: https://docs.stripe.com/expand#expanding-multiple-levels
    session = stripe_api().checkout.Session.retrieve(
        session_id, expand=["setup_intent.payment_method"]
    )
    if session["status"] != "complete":
        return None
    method = session["setup_intent"]["payment_method"]
    customer = select(Business).where(Business.stripe_customer_id == session["customer"])
    business = db.scalar(customer)
    if business is None or method["type"] != "card":
        return None
    business.card_payment_method_id = method["id"]
    business.card_brand = method["card"]["brand"]
    business.card_last4 = method["card"]["last4"]
    return business


@router.post("/card/start")
def start_card(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    if not live():
        for key, value in SIMULATED_CARD.items():
            setattr(business, key, value)
        db.commit()
        return {"url": "/settings?card=added"}
    stripe = stripe_api()
    if not business.stripe_customer_id:
        # Source: https://docs.stripe.com/api/customers/create
        customer = stripe.Customer.create(
            email=business.email, name=business.name, metadata={"business_id": business.id}
        )
        business.stripe_customer_id = customer.id
        db.commit()
    # Source: https://docs.stripe.com/payments/checkout/save-and-reuse?payment-ui=stripe-hosted#create-a-checkout-session
    # Source: https://docs.stripe.com/api/checkout/sessions/create?api-version=2024-12-18.acacia
    session = stripe.checkout.Session.create(
        mode="setup",
        payment_method_types=["card"],
        currency="eur",
        customer=business.stripe_customer_id,
        client_reference_id=business.id,
        metadata={"business_id": business.id},
        success_url=f"{settings.public_url}/settings?card_session={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{settings.public_url}/settings",
    )
    return {"url": session.url}


class CardSession(BaseModel):
    session_id: str = Field(min_length=1, max_length=255)


@router.post("/card/finish")
def finish_card(
    body: CardSession,
    business: Business = Depends(current_business),
    db: Session = Depends(get_db),
):
    require(live(), 404, "not_found", "Payments are simulated, so the card is saved at once.")
    saved = keep_card(db, body.session_id)
    require(
        saved is not None and saved.id == business.id,
        409,
        "card_not_saved",
        "That card was not saved.",
    )
    db.commit()
    return card_out(business)


def forget_card(business: Business) -> None:
    if live() and business.card_payment_method_id:
        # Source: https://docs.stripe.com/api/payment_methods/detach
        stripe_api().PaymentMethod.detach(business.card_payment_method_id)
    for key in SIMULATED_CARD:
        setattr(business, key, None)


@router.delete("/card")
def remove_card(business: Business = Depends(current_business), db: Session = Depends(get_db)):
    forget_card(business)
    db.commit()
    return card_out(business)
