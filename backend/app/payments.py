import secrets

from app.config import settings
from app.db import ApiError
from app.models import Deal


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
