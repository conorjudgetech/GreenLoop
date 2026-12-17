from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import euro
from app.auth import current_business
from app.config import settings
from app.db import get_db, new_id, require, utcnow
from app.deals import add_event, hand_over, lock_deal, party_deal, ready_for_handover
from app.models import OPEN_DEAL, Business, CourierBooking, Deal, apart_km

router = APIRouter()
# Source: https://developers.gophr.com/reference/post-jobs-job_id-progress-2
STEPS = (
    "COURIER_PROPOSED",
    "ACCEPTED_BY_COURIER",
    "AT_PICKUP",
    "EN_ROUTE",
    "AT_DELIVERY",
    "TAKING_SIGNATURE",
    "DELIVERED",
)
WORDS = {
    "COURIER_PROPOSED": "booked",
    "ACCEPTED_BY_COURIER": "booked",
    "AT_PICKUP": "booked",
    "EN_ROUTE": "collected",
    "AT_DELIVERY": "collected",
    "TAKING_SIGNATURE": "collected",
    "DELIVERED": "delivered",
    "CANCELED": "cancelled",
}
BOX_CM = 40
BASE_CENTS = 700
CENTS_PER_KM = 150
BIKE_KMH = 15
READY_IN = timedelta(minutes=30)


def testing() -> bool:
    return not settings.gophr_api_key or settings.gophr_api_key.startswith("sand-")


class StandIn:
    def quote(self, deal: Deal) -> dict:
        km = apart_km(deal.seller, deal.buyer)
        pickup = max(utcnow() + READY_IN, deal.pickup_at or utcnow())
        delivery = pickup + timedelta(minutes=max(10, round(km / BIKE_KMH * 60)))
        cents = round((BASE_CENTS + CENTS_PER_KM * km) / 50) * 50
        return {
            "price_gross": {"amount": cents / 100, "currency": "EUR"},
            "pickup_eta": pickup.isoformat(),
            "delivery_eta": delivery.isoformat(),
        }

    def book(self, deal: Deal) -> dict:
        delivery = {"delivery_id": new_id(), "status": STEPS[1], "public_tracker_url": None}
        return {**self.quote(deal), "job_id": new_id(), "deliveries": [delivery]}

    def progress(self, booking: CourierBooking) -> dict:
        at = STEPS.index(booking.status) if booking.status in STEPS else 0
        return {"delivery_id": booking.delivery_id, "status": STEPS[min(at + 1, len(STEPS) - 1)]}

    def cancel(self, booking: CourierBooking) -> dict:
        return {"cancelation_cost": {"amount": 0, "currency": "EUR"}}

    def check(self, booking: CourierBooking) -> dict:
        return {"delivery_id": booking.delivery_id, "status": booking.status}


def courier() -> StandIn:
    return StandIn()


def cents_of(price: dict) -> int:
    return round(float(price.get("amount") or 0) * 100)


def time_of(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def money(cents: int, currency: str) -> str:
    return euro(cents) if currency == "EUR" else f"{cents / 100:.2f} {currency}"


def quote_out(data: dict) -> dict:
    price = data.get("price_gross") or {}
    return {
        "price_cents": cents_of(price),
        "currency": price.get("currency", "EUR"),
        "pickup_eta": data.get("pickup_eta"),
        "delivery_eta": data.get("delivery_eta"),
    }


def booking_out(booking: CourierBooking) -> dict:
    return {
        "status": WORDS.get(booking.status, "booked"),
        "price_cents": booking.price_cents,
        "currency": booking.currency,
        "pickup_eta": booking.pickup_eta.isoformat() if booking.pickup_eta else None,
        "delivery_eta": booking.delivery_eta.isoformat() if booking.delivery_eta else None,
        "tracker_url": booking.tracker_url,
        "test": testing(),
    }


def booking_of(db: Session, deal: Deal) -> CourierBooking | None:
    query = select(CourierBooking).where(
        CourierBooking.deal_id == deal.id, CourierBooking.status != "CANCELED"
    )
    return db.scalar(query.order_by(CourierBooking.created_at.desc()).limit(1))


def buyer_deal(db: Session, deal_id: str, business: Business) -> Deal:
    deal = party_deal(db, deal_id, business)
    require(business.id == deal.buyer_id, 403, "buyer_only", "Only the buyer books the courier.")
    require(deal.status in OPEN_DEAL, 409, "not_open", "This deal is already closed.")
    return deal


def move_to(db: Session, deal: Deal, booking: CourierBooking, status: str) -> None:
    before = WORDS.get(booking.status)
    booking.status = status
    after = WORDS.get(status)
    if after == before or after not in ("collected", "delivered"):
        return
    if after == "delivered" and ready_for_handover(deal):
        hand_over(db, deal, "system", "Delivered by Gophr.")
    else:
        add_event(db, deal, "system", "courier", f"{after.capitalize()} by Gophr.")


@router.get("/deals/{deal_id}/courier/quote")
def quote(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    return quote_out(courier().quote(buyer_deal(db, deal_id, business)))


@router.post("/deals/{deal_id}/courier", status_code=201)
def book(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    deal = buyer_deal(db, deal_id, business)
    lock_deal(db, deal)
    require(deal.handover == "delivery", 409, "not_delivery", "Choose Delivery first.")
    require(ready_for_handover(deal), 409, "not_ready", "A courier can come once it is paid.")
    require(booking_of(db, deal) is None, 409, "booked", "A courier is already booked.")
    if settings.gophr_api_key:
        require(bool(business.phone), 409, "no_phone", "Add your phone number in Settings.")
        require(bool(deal.seller.phone), 409, "no_phone", f"{deal.seller.name} has no phone yet.")
    service = courier()
    quoted, job = service.quote(deal), service.book(deal)
    delivery = job["deliveries"][0]
    price = job.get("price_gross") or quoted.get("price_gross") or {}
    booking = CourierBooking(
        deal_id=deal.id,
        job_id=job["job_id"],
        delivery_id=delivery["delivery_id"],
        status=delivery.get("status") or STEPS[0],
        price_cents=cents_of(price),
        currency=price.get("currency", "EUR"),
        pickup_eta=time_of(job.get("pickup_eta") or quoted.get("pickup_eta")),
        delivery_eta=time_of(job.get("delivery_eta") or quoted.get("delivery_eta")),
        tracker_url=delivery.get("public_tracker_url"),
    )
    db.add(booking)
    paid = money(booking.price_cents, booking.currency)
    add_event(db, deal, "buyer", "courier", f"Booked with Gophr for {paid}.")
    db.commit()
    return booking_out(booking)


@router.get("/deals/{deal_id}/courier")
def get_booking(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    deal = party_deal(db, deal_id, business)
    booking = booking_of(db, deal)
    if booking is None:
        return None
    status = booking.status if booking.status == "DELIVERED" else courier().check(booking)["status"]
    if status != booking.status:
        lock_deal(db, deal)
        db.refresh(booking)
        move_to(db, deal, booking, status)
        db.commit()
    return booking_out(booking)


@router.post("/deals/{deal_id}/courier/progress")
def progress(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    require(testing(), 404, "not_found", "Not Found")
    deal = party_deal(db, deal_id, business)
    require(
        business.id == deal.buyer_id, 403, "buyer_only", "Only the buyer moves a delivery along."
    )
    lock_deal(db, deal)
    booking = booking_of(db, deal)
    require(booking is not None, 409, "not_booked", "No courier is booked.")
    require(booking.status != "DELIVERED", 409, "delivered", "This is already delivered.")
    service, word = courier(), WORDS.get(booking.status)
    for _ in STEPS:
        move_to(db, deal, booking, service.progress(booking)["status"])
        if WORDS.get(booking.status) != word:
            break
    db.commit()
    return booking_out(booking)


@router.post("/deals/{deal_id}/courier/cancel")
def cancel(
    deal_id: str, business: Business = Depends(current_business), db: Session = Depends(get_db)
):
    deal = buyer_deal(db, deal_id, business)
    lock_deal(db, deal)
    booking = booking_of(db, deal)
    require(booking is not None, 409, "not_booked", "No courier is booked.")
    require(WORDS.get(booking.status) == "booked", 409, "collected", "The courier has it already.")
    courier().cancel(booking)
    booking.status = "CANCELED"
    add_event(db, deal, "buyer", "courier", "Gophr cancelled.")
    db.commit()
    return booking_out(booking)
