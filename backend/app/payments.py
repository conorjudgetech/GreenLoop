import secrets

from app.models import Deal


def start_hold(deal: Deal) -> None:
    deal.payment_ref = f"sim_{secrets.token_hex(8)}"
