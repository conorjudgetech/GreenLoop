import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app import deals, listings
from app.ai import DUBLIN
from app.db import utcnow
from app.models import Deal, Listing, Want
from tests.conftest import at_once


def act(client, party, deal_id, action, **body):
    return client.post(f"/api/deals/{deal_id}/{action}", json=body or None, headers=party.h)


def detail(client, party, deal_id):
    return client.get(f"/api/deals/{deal_id}", headers=party.h).json()


def approve_both(client, aine, candles, deal_id):
    act(client, aine, deal_id, "approve")
    return act(client, candles, deal_id, "approve").json()


def pass_code(client, candles, deal_id):
    return client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]


def test_an_amount_reads_as_a_person_would_say_it():
    def said(quantity, unit, title, listed=None):
        return deals.amount(quantity, Listing(unit=unit, title=title, quantity=listed or quantity))

    assert said(8, "pieces", "Serving boards") == "8 serving boards"
    assert said(1, "pieces", "Broken pallets") == "broken pallets"
    assert said(1, "pieces", "Serving boards", listed=8) == "1 serving boards"
    assert said(1, "pieces", "Oak table") == "1 oak table"
    assert said(2, "kg", "Spent coffee grounds") == "2 kg spent coffee grounds"
    assert said(3, "bags", "Sawdust") == "3 bags of sawdust"
    assert said(1, "bags", "Sawdust") == "1 bag of sawdust"
    assert said(1, "lot", "Glass jars") == "glass jars (one lot)"
    assert said(3, "pieces", "A4 paper pads") == "3 A4 paper pads"
    assert said(2, "boxes", "USB cables") == "2 boxes of USB cables"


def test_each_party_sees_the_deal_in_its_own_role_with_the_other_party(client, agreed):
    aine, candles, deal_id = agreed
    mine, theirs = detail(client, aine, deal_id), detail(client, candles, deal_id)
    assert (mine["role"], mine["other"]["name"], mine["needs_you"]) == (
        "seller",
        "Liberties Candle Co",
        True,
    )
    assert (theirs["role"], theirs["listing"]["title"]) == ("buyer", "Keep cups")


def test_deal_detail_has_events_and_never_the_pass_code(client, agreed):
    aine, _, deal_id = agreed
    body = detail(client, aine, deal_id)
    assert body["next"] == "approve" and len(body["events"]) == 6
    assert "pass_code" not in body


def test_only_the_parties_can_see_a_deal(client, agreed, signup):
    other = signup("Ringsend Upholstery", "Ringsend")
    r = client.get(f"/api/deals/{agreed[2]}", headers=other.h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_yours"


def test_seller_then_buyer_approval_holds_the_card_and_issues_a_pass(client, agreed):
    aine, candles, deal_id = agreed
    first = act(client, aine, deal_id, "approve").json()["deal"]
    assert (first["status"], first["next"]) == ("agreed", "wait")
    body = act(client, candles, deal_id, "approve").json()
    assert body["deal"]["status"] == "paid" and "checkout_url" not in body
    assert body["deal"]["payment_ref"].startswith("sim_")
    assert detail(client, aine, deal_id)["next"] == "scan"
    assert detail(client, candles, deal_id)["next"] == "show_pass"


def test_when_the_seller_approves_last_the_buyer_pays_next(client, agreed):
    aine, candles, deal_id = agreed
    act(client, candles, deal_id, "approve")
    body = act(client, aine, deal_id, "approve").json()["deal"]
    assert body["status"] == "approved"
    card = detail(client, candles, deal_id)
    assert (card["next"], card["needs_you"]) == ("pay", True)
    assert act(client, candles, deal_id, "approve").json()["deal"]["status"] == "paid"


def test_approving_twice_changes_nothing(client, db, agreed):
    aine, _, deal_id = agreed
    act(client, aine, deal_id, "approve")
    assert act(client, aine, deal_id, "approve").json()["deal"]["status"] == "agreed"


def test_a_closed_deal_cannot_be_approved(client, agreed):
    aine, candles, deal_id = agreed
    act(client, aine, deal_id, "cancel")
    r = act(client, candles, deal_id, "approve")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_waiting"


def test_the_pass_is_for_the_buyer_once_ready(client, agreed):
    aine, candles, deal_id = agreed
    assert client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).status_code == 409
    approve_both(client, aine, candles, deal_id)
    assert client.get(f"/api/deals/{deal_id}/pass", headers=aine.h).status_code == 403
    body = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()
    assert len(body["code"]) == 4 and body["code"].isdigit()
    assert body["scan_url"] == f"/scan/{deal_id}?code={body['code']}"


def test_scanning_the_right_code_completes_the_deal(client, db, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = pass_code(client, candles, deal_id)
    body = act(client, aine, deal_id, "scan", code=code).json()
    assert body["status"] == "completed" and body["completed_at"]
    deal = db.get(Deal, deal_id)
    assert db.get(Listing, deal.listing_id).status == "closed"
    seen = detail(client, candles, deal_id)
    assert (seen["status"], seen["events"][-1]["kind"]) == ("completed", "handed_over")


def test_a_wrong_code_is_refused(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = "0000" if pass_code(client, candles, deal_id) != "0000" else "1111"
    r = act(client, aine, deal_id, "scan", code=code)
    assert r.status_code == 422 and r.json()["error"]["code"] == "wrong_code"


def test_scanning_stops_after_five_wrong_codes(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    right = pass_code(client, candles, deal_id)
    wrong = "0000" if right != "0000" else "1111"
    for _ in range(5):
        act(client, aine, deal_id, "scan", code=wrong)
    assert act(client, aine, deal_id, "scan", code=right).status_code == 429


def test_only_the_seller_scans(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = pass_code(client, candles, deal_id)
    assert act(client, candles, deal_id, "scan", code=code).status_code == 403


def test_scanning_before_payment_is_refused(client, agreed):
    aine, _, deal_id = agreed
    assert act(client, aine, deal_id, "scan", code="1234").status_code == 409


def test_cancel_reopens_the_listing_and_the_other_side_sees_who_cancelled(client, db, agreed):
    aine, candles, deal_id = agreed
    body = act(client, candles, deal_id, "cancel").json()
    assert body["status"] == "cancelled"
    deal = db.get(Deal, deal_id)
    assert db.get(Listing, deal.listing_id).status == "live"
    seen = detail(client, aine, deal_id)
    assert seen["status"] == "cancelled"
    assert seen["events"][-1]["text"] == "Cancelled by Liberties Candle Co."


def test_a_completed_deal_cannot_be_cancelled(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    act(client, aine, deal_id, "scan", code=pass_code(client, candles, deal_id))
    assert act(client, aine, deal_id, "cancel").status_code == 409


def test_an_unapproved_deal_expires_after_48_hours(client, db, agreed):
    aine, _, deal_id = agreed
    deal = db.get(Deal, deal_id)
    deal.created_at = utcnow() - timedelta(hours=49)
    db.commit()
    body = detail(client, aine, deal_id)
    assert body["status"] == "expired" and body["events"][-1]["kind"] == "expired"
    assert client.get(f"/api/listings/{deal.listing_id}", headers=aine.h).json()["status"] == "live"


def test_a_deal_inside_48_hours_does_not_expire(client, agreed):
    aine, _, deal_id = agreed
    assert detail(client, aine, deal_id)["status"] == "agreed"


def held_deal(client, db, agreed, hours_past):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    deal = db.get(Deal, deal_id)
    deal.pickup_at = utcnow() - timedelta(hours=hours_past)
    db.commit()
    return deal


def test_a_held_deal_not_collected_48_hours_after_collection_is_released(client, db, agreed):
    aine, candles, deal_id = agreed
    deal = held_deal(client, db, agreed, 49)
    body = detail(client, aine, deal_id)
    assert body["status"] == "cancelled" and body["events"][-1]["kind"] == "cancelled"
    assert client.get(f"/api/listings/{deal.listing_id}", headers=aine.h).json()["status"] == "live"
    assert detail(client, candles, deal_id)["status"] == "cancelled"


def test_a_released_hold_opens_the_request_again(client, db, agreed):
    aine, candles, deal_id = agreed
    deal = held_deal(client, db, agreed, 49)
    want = db.scalar(select(Want).where(Want.business_id == candles.id))
    deal.want_id, want.met_at = want.id, utcnow()
    db.commit()
    assert client.get("/api/wants", headers=candles.h).json() == []
    detail(client, aine, deal_id)
    assert [w["id"] for w in client.get("/api/wants", headers=candles.h).json()] == [want.id]


def test_a_held_deal_inside_48_hours_of_collection_stays_held(client, db, agreed):
    aine, _, deal_id = agreed
    held_deal(client, db, agreed, 47)
    assert detail(client, aine, deal_id)["status"] == "paid"


def test_a_held_deal_with_no_collection_time_counts_from_when_it_was_made(client, db, agreed):
    aine, _, deal_id = agreed
    deal = held_deal(client, db, agreed, 0)
    deal.pickup_at, deal.created_at = None, utcnow() - timedelta(hours=49)
    db.commit()
    assert detail(client, aine, deal_id)["status"] == "cancelled"


def test_an_approved_deal_that_is_never_paid_expires_and_frees_the_listing(
    client, db, signup, listing
):
    aine, upholstery = signup(auto_approve_sales=True), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    made = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=upholstery.h).json()
    deal = db.get(Deal, made["id"])
    assert deal.status == "approved" and deal.price_cents > 0 and deal.payment_ref is None
    deal.created_at = utcnow() - timedelta(hours=49)
    db.commit()
    body = detail(client, aine, deal.id)
    assert body["status"] == "expired"
    assert body["events"][-1]["text"] == "Expired: not paid within 48 hours."
    assert client.get(f"/api/listings/{item['id']}", headers=aine.h).json()["status"] == "live"


def test_a_free_deal_not_collected_48_hours_after_collection_is_cancelled(
    client, db, signup, listing
):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks", price_cents=0)["listing"]
    made = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=upholstery.h).json()
    act(client, aine, made["id"], "approve")
    deal = db.get(Deal, made["id"])
    db.refresh(deal)
    assert deal.status == "approved" and deal.price_cents == 0
    deal.pickup_at = utcnow() - timedelta(hours=47)
    db.commit()
    assert detail(client, aine, deal.id)["status"] == "approved"
    deal.pickup_at = utcnow() - timedelta(hours=49)
    db.commit()
    body = detail(client, aine, deal.id)
    assert body["status"] == "cancelled"
    assert client.get(f"/api/listings/{item['id']}", headers=aine.h).json()["status"] == "live"


def test_reserving_takes_the_listing_at_its_price(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    r = client.post(
        f"/api/listings/{item['id']}/reserve", json={"quantity": 4}, headers=upholstery.h
    )
    deal = r.json()
    assert r.status_code == 201
    assert (deal["mode"], deal["status"], deal["price_cents"]) == ("manual", "agreed", 600)
    assert deal["buyer_approved_at"] and deal["next"] == "wait"
    assert detail(client, aine, deal["id"])["next"] == "approve"


def test_reserving_books_the_buyers_next_collection(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    client.patch("/api/me", json={"collect_days": "1", "collect_at": "10:30"}, headers=upholstery.h)
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    url = f"/api/listings/{item['id']}/reserve"
    deal = client.post(url, json={"quantity": 2}, headers=upholstery.h).json()
    pickup = datetime.fromisoformat(deal["pickup_at"]).astimezone(DUBLIN)
    assert (pickup.weekday(), f"{pickup:%H:%M}") == (1, "10:30")


def test_a_seller_rule_approves_a_reservation_at_the_listed_price(client, signup, listing):
    aine, upholstery = signup(auto_approve_sales=True), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    url = f"/api/listings/{item['id']}/reserve"
    deal = client.post(url, json={"quantity": 4}, headers=upholstery.h).json()
    assert deal["status"] == "approved" and deal["seller_approved_at"]
    assert detail(client, upholstery, deal["id"])["next"] == "pay"


def test_reserving_everything_marks_the_listing_agreed(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=upholstery.h)
    assert client.get(f"/api/listings/{item['id']}", headers=aine.h).json()["status"] == "agreed"


def test_reserve_refuses_own_listing_and_too_many(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    url = f"/api/listings/{item['id']}/reserve"
    assert client.post(url, json={}, headers=aine.h).json()["error"]["code"] == "own_listing"
    r = client.post(url, json={"quantity": 11}, headers=upholstery.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_enough"


def test_reserve_refuses_a_price_or_a_quantity_the_buyer_did_not_see(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    seen = {"price_cents": item["price_cents"], "listed": item["quantity"]}
    url = f"/api/listings/{item['id']}"
    for change in ({"price_cents": seen["price_cents"] + 9000}, {"quantity": 1000}):
        assert client.patch(url, json=change, headers=aine.h).is_success
        r = client.post(f"{url}/reserve", json=seen, headers=upholstery.h)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "changed")
        back = {"price_cents": seen["price_cents"], "quantity": seen["listed"]}
        assert client.patch(url, json=back, headers=aine.h).is_success
    made = client.post(f"{url}/reserve", json=seen, headers=upholstery.h)
    assert made.status_code == 201 and made.json()["quantity"] == 10


def test_reserve_refuses_a_listing_that_is_not_live(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, publish=False)
    r = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=upholstery.h)
    assert r.json()["error"]["code"] == "not_live"


def test_a_free_deal_goes_straight_to_the_pass(client, signup, listing):
    aine, farms = signup(), signup("Dublin Urban Farms", "Phibsborough")
    item = listing(aine, "10 kg coffee grounds")["listing"]
    deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=farms.h).json()
    body = act(client, aine, deal["id"], "approve").json()["deal"]
    assert (body["status"], body["next"]) == ("approved", "scan")
    assert len(pass_code(client, farms, deal["id"])) == 4


def test_a_charity_reservation_can_be_approved_by_the_seller_rule(client, signup, listing):
    aine = signup(auto_approve_donations=True)
    kitchen = signup("Smithfield Community Kitchen", "Smithfield", kind="charity")
    item = listing(aine, "8 croissants", price_cents=0)["listing"]
    deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=kitchen.h).json()
    assert detail(client, kitchen, deal["id"])["next"] == "show_pass"


def test_a_partial_handover_reduces_the_listing(client, db, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    url = f"/api/listings/{item['id']}/reserve"
    deal = client.post(url, json={"quantity": 4}, headers=upholstery.h).json()
    approve_both(client, aine, upholstery, deal["id"])
    act(client, aine, deal["id"], "scan", code=pass_code(client, upholstery, deal["id"]))
    left = client.get(f"/api/listings/{item['id']}", headers=aine.h).json()
    assert (left["status"], left["quantity"], left["weight_kg"]) == ("live", 6, 3.0)


def test_withdrawing_is_refused_while_a_deal_is_open(client, agreed, db):
    aine, _, deal_id = agreed
    listing_id = db.get(Deal, deal_id).listing_id
    assert client.post(f"/api/listings/{listing_id}/withdraw", headers=aine.h).status_code == 409


def test_deleting_an_account_cancels_its_open_deals(client, db, agreed):
    aine, candles, deal_id = agreed
    client.delete("/api/me", headers=candles.h)
    assert detail(client, aine, deal_id)["status"] == "cancelled"


def test_two_buyers_at_once_cannot_both_reserve_everything(
    client, file_db, signup, listing, monkeypatch
):
    aine = signup()
    buyers = [signup("Ringsend Upholstery", "Ringsend"), signup("Candle Co", "The Liberties")]
    url = f"/api/listings/{listing(aine, '10 hessian coffee sacks')['listing']['id']}/reserve"
    count = deals.available
    monkeypatch.setattr(deals, "available", lambda db, item: time.sleep(0.3) or count(db, item))
    codes = at_once(
        *[lambda b=b: client.post(url, json={}, headers=b.h).status_code for b in buyers]
    )
    assert sorted(codes) == [201, 409]


@pytest.fixture
def slow_count(monkeypatch):
    count = deals.available

    def slow(db, item):
        time.sleep(0.3)
        return count(db, item)

    monkeypatch.setattr(deals, "available", slow)
    monkeypatch.setattr(listings, "available", slow)


def test_a_change_and_a_reservation_at_the_same_moment_never_promise_too_much(
    client, file_db, signup, listing, slow_count
):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    url = f"/api/listings/{listing(aine, '10 hessian coffee sacks')['listing']['id']}"
    reserved, _ = at_once(
        lambda: client.post(f"{url}/reserve", json={}, headers=upholstery.h),
        lambda: client.patch(url, json={"quantity": 4}, headers=aine.h),
    )
    promised = reserved.json()["quantity"]
    assert 0 < promised <= client.get(url, headers=aine.h).json()["quantity"]


def test_a_withdrawal_and_a_reservation_at_the_same_moment_do_not_both_happen(
    client, file_db, signup, listing, slow_count
):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    url = f"/api/listings/{listing(aine, '10 hessian coffee sacks')['listing']['id']}"
    answers = at_once(
        lambda: client.post(f"{url}/reserve", json={}, headers=upholstery.h),
        lambda: client.post(f"{url}/withdraw", headers=aine.h),
    )
    assert sorted(r.is_success for r in answers) == [False, True]


def test_both_owners_approving_at_the_same_moment_still_holds_the_money(client, file_db, agreed):
    aine, candles, deal_id = agreed
    client.post("/api/card/start", headers=candles.h)
    done = at_once(
        lambda: client.post(f"/api/deals/{deal_id}/approve", headers=aine.h),
        lambda: client.post(f"/api/deals/{deal_id}/approve", headers=candles.h),
    )
    assert [r.status_code for r in done] == [200, 200]
    deal = client.get(f"/api/deals/{deal_id}", headers=aine.h).json()
    approvals = [e for e in deal["events"] if e["kind"] == "approved"]
    assert (deal["status"], len(approvals)) == ("paid", 2)


def test_the_money_is_held_when_the_seller_approves_last_and_the_buyer_has_a_card(client, agreed):
    aine, candles, deal_id = agreed
    client.post("/api/card/start", headers=candles.h)
    assert act(client, candles, deal_id, "approve").json()["deal"]["status"] == "agreed"
    assert act(client, aine, deal_id, "approve").json()["deal"]["status"] == "paid"
    assert pass_code(client, candles, deal_id)


def test_a_buyer_with_no_card_pays_after_the_seller_approves_last(client, agreed):
    aine, candles, deal_id = agreed
    act(client, candles, deal_id, "approve")
    assert act(client, aine, deal_id, "approve").json()["deal"]["status"] == "approved"
    assert act(client, candles, deal_id, "approve").json()["deal"]["status"] == "paid"


def test_two_scans_at_the_same_moment_complete_the_handover_once(client, file_db, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = pass_code(client, candles, deal_id)
    codes = at_once(*[lambda: act(client, aine, deal_id, "scan", code=code).status_code] * 2)
    assert sorted(codes) == [200, 409]
    handed = [e for e in detail(client, aine, deal_id)["events"] if e["kind"] == "handed_over"]
    assert len(handed) == 1


def test_a_cancel_and_a_scan_at_the_same_moment_do_not_both_happen(client, file_db, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = pass_code(client, candles, deal_id)
    codes = at_once(
        lambda: act(client, aine, deal_id, "scan", code=code).status_code,
        lambda: act(client, candles, deal_id, "cancel").status_code,
    )
    assert sorted(codes) == [200, 409]
    assert detail(client, aine, deal_id)["status"] in ("completed", "cancelled")


def test_a_deal_approved_while_the_expiry_check_runs_is_not_expired(
    client, file_db, agreed, monkeypatch
):
    aine, candles, deal_id = agreed
    client.post("/api/card/start", headers=candles.h)
    act(client, aine, deal_id, "approve")
    clock = {"ahead": timedelta(0)}
    monkeypatch.setattr(deals, "utcnow", lambda: utcnow() + clock["ahead"])
    approve_as = deals.approve_as

    def approve_slowly(*args):
        clock["ahead"] = timedelta(hours=49)
        time.sleep(0.5)
        return approve_as(*args)

    monkeypatch.setattr(deals, "approve_as", approve_slowly)
    at_once(
        lambda: act(client, candles, deal_id, "approve"),
        lambda: time.sleep(0.2) or detail(client, aine, deal_id),
    )
    clock["ahead"] = timedelta(0)
    assert detail(client, aine, deal_id)["status"] == "paid"


def test_the_pass_has_a_number_the_item_and_who_it_is_from_and_for(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    card = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()
    assert card["number"].startswith(f"GL-{card['code']}-") and len(card["number"]) == 12
    assert (card["item"], card["from"], card["to"]) == (
        "12 keep cups",
        "Áine's Café",
        "Liberties Candle Co",
    )
    assert (
        card["number"]
        == client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["number"]
    )


def test_a_deal_is_collected_unless_the_buyer_chooses_delivery(client, agreed):
    aine, candles, deal_id = agreed
    assert detail(client, candles, deal_id)["handover"] == "collect"
    r = act(client, candles, deal_id, "handover", handover="delivery")
    assert r.status_code == 200 and r.json()["handover"] == "delivery"
    assert detail(client, aine, deal_id)["handover"] == "delivery"


def test_only_the_buyer_chooses_the_handover_and_only_while_the_deal_is_open(client, agreed):
    aine, candles, deal_id = agreed
    assert act(client, aine, deal_id, "handover", handover="delivery").status_code == 403
    assert act(client, candles, deal_id, "handover", handover="post").status_code == 422
    act(client, aine, deal_id, "cancel")
    assert act(client, candles, deal_id, "handover", handover="delivery").status_code == 409
