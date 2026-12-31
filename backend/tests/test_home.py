import pytest

from app import home
from app.models import Deal, Want, km_between


def today(client, party):
    return client.get("/api/today", headers=party.h).json()


def complete(client, aine, candles, deal_id):
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    client.post(f"/api/deals/{deal_id}/approve", headers=candles.h)
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    client.post(f"/api/deals/{deal_id}/scan", json={"code": code}, headers=aine.h)


def test_today_puts_the_agreed_deal_in_needs_you_for_both(client, agreed):
    aine, candles, deal_id = agreed
    for party in (aine, candles):
        [card] = today(client, party)["needs_you"]
        assert card["id"] == deal_id and card["next"] == "approve"


def test_today_shows_square_suggestions(client, signup):
    aine = signup()
    url = client.post("/api/connections/square/start", headers=aine.h).json()["url"]
    client.get(url, follow_redirects=False)
    client.post("/api/connections/square/sync", headers=aine.h)
    items = [s["item"] for s in today(client, aine)["suggestions"]]
    assert items == ["Croissants"]


def test_impact_starts_empty(client, signup):
    body = client.get("/api/impact", headers=signup().h).json()
    assert (body["completed"], body["kg_diverted"], body["by_month"]) == (0, 0, [])
    assert "EPA" in body["factor_source"]


def test_impact_counts_a_completed_sale_for_the_seller(client, agreed):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    body = client.get("/api/impact", headers=aine.h).json()
    assert (body["completed"], body["kg_diverted"], body["euro_reclaimed_cents"]) == (1, 2.4, 5400)
    assert body["kg_co2e_avoided"] == pytest.approx(2.4 * 0.75 * 1000 / 907.18474, abs=0.01)
    assert body["by_month"][0]["euro_cents"] == 5400 and body["donated_count"] == 0


def test_impact_counts_kg_but_not_euro_for_the_buyer(client, agreed):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    body = client.get("/api/impact", headers=candles.h).json()
    assert (body["kg_diverted"], body["euro_reclaimed_cents"]) == (2.4, 0)


def test_impact_counts_donations_and_leaves_pending_factors_at_zero(client, signup, listing):
    aine = signup()
    kitchen = signup("Smithfield Community Kitchen", "Smithfield", kind="charity")
    item = listing(aine, "10 hessian coffee sacks", price_cents=0)["listing"]
    deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=kitchen.h).json()
    client.post(f"/api/deals/{deal['id']}/approve", headers=aine.h)
    code = client.get(f"/api/deals/{deal['id']}/pass", headers=kitchen.h).json()["code"]
    client.post(f"/api/deals/{deal['id']}/scan", json={"code": code}, headers=aine.h)
    body = client.get("/api/impact", headers=aine.h).json()
    assert (body["donated_count"], body["kg_diverted"], body["kg_co2e_avoided"]) == (1, 5, 0)


def test_activity_lists_each_exchange_with_its_role_item_and_partner(client, agreed):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    sold = client.get("/api/impact", headers=aine.h).json()
    bought = client.get("/api/impact", headers=candles.h).json()
    [row] = sold["history"]
    assert (
        row["id"],
        row["item"],
        row["quantity"],
        row["unit"],
        row["partner"],
        row["role"],
        row["price_cents"],
        row["kg"],
    ) == (deal_id, "Keep cups", 12, "pieces", "Liberties Candle Co", "sold", 5400, 2.4)
    assert bought["history"][0]["role"] == "bought"
    assert sold["by_item"] == [{"item": "Keep cups", "kg": 2.4, "photo_url": None}]
    [partner] = sold["partners"]
    assert (partner["name"], partner["kind"], partner["face_url"], partner["count"]) == (
        "Liberties Candle Co",
        "business",
        None,
        1,
    )


def test_activity_counts_only_the_period_asked_for(client, agreed, db):
    from datetime import timedelta

    from app.db import utcnow
    from app.models import Deal

    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    db.get(Deal, deal_id).completed_at = utcnow() - timedelta(days=400)
    db.commit()
    for period, count in (("month", 0), ("year", 0), ("all", 1)):
        body = client.get("/api/impact", params={"period": period}, headers=aine.h).json()
        assert (body["period"], body["completed"]) == (period, count)


def test_bags_collected_by_the_public_are_one_sale_a_bag(client, signup):
    from datetime import timedelta

    from app.db import utcnow

    cafe = signup()
    start = utcnow() + timedelta(minutes=5)
    bag = client.post(
        "/api/bags",
        json={
            "title": "Bread",
            "price_cents": 200,
            "worth_cents": 600,
            "quantity": 4,
            "collect_from": start.isoformat(),
            "collect_to": (start + timedelta(hours=1)).isoformat(),
        },
        headers=cafe.h,
    ).json()
    for n in range(2):
        placed = client.post(
            f"/api/public/bags/{bag['id']}/orders", json={"email": f"p{n}@example.ie"}
        ).json()["order"]
        client.post(f"/api/bags/{bag['id']}/collect", json={"code": placed["code"]}, headers=cafe.h)
    body = client.get("/api/impact", headers=cafe.h).json()
    [row] = body["history"]
    assert (row["partner"], row["role"], row["quantity"], row["price_cents"], row["kg"]) == (
        "The public",
        "sold",
        2,
        400,
        0.4,
    )
    assert body["partners"][0]["kind"] == "public" and body["euro_reclaimed_cents"] == 400


def test_today_puts_a_deal_waiting_on_the_other_side_in_progress(client, agreed):
    aine, _, deal_id = agreed
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    [row] = today(client, aine)["in_progress"]
    assert row["deal_id"] == deal_id and row["step"] == 3
    assert row["waiting"] == "Waiting for Liberties Candle Co" and row["selling"]


def test_today_moves_a_paid_deal_from_progress_to_collections(client, agreed):
    aine, candles, deal_id = agreed
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    client.post(f"/api/deals/{deal_id}/approve", headers=candles.h)
    body = today(client, aine)
    assert body["in_progress"] == []
    assert body["collections"][0]["hand_over"][0]["deal_id"] == deal_id


def test_today_lists_your_own_listings_and_requests(client, signup, listing):
    aine = signup()
    item = listing(aine, "4 chairs")["listing"]
    wanted = {"text": "pallets", "category": "packaging_containers", "max_price_cents": 300}
    want = client.post("/api/wants", json=wanted, headers=aine.h).json()
    body = today(client, aine)
    [row] = body["listings"]
    assert (row["listing_id"], row["step"], row["status"]) == (item["id"], 1, "Listed")
    [asked] = body["requests"]
    assert (asked["want_id"], asked["text"], asked["max_price_cents"]) == (
        want["id"],
        "pallets",
        300,
    )


def test_a_request_says_it_is_matched_while_a_deal_for_it_is_open(client, db, agreed):
    _, candles, deal_id = agreed
    want = db.get(Deal, deal_id).want_id
    db.get(Want, want).met_at = None
    db.commit()
    assert [row["matched"] for row in today(client, candles)["requests"]] == [True]
    client.post(f"/api/deals/{deal_id}/cancel", headers=candles.h)
    assert [row["matched"] for row in today(client, candles)["requests"]] == [False]


def test_today_says_whether_a_new_account_has_listed_or_asked_yet(client, signup, listing):
    aine = signup()
    start = today(client, aine)["start"]
    assert start == {"show": True, "listed": False, "asked": False}
    listing(aine, "4 chairs")
    assert today(client, aine)["start"]["listed"]


def test_a_deal_both_approved_waits_for_payment_while_no_card_is_held(
    client, agreed, db, monkeypatch
):
    aine, _, deal_id = agreed
    deal = db.get(Deal, deal_id)
    deal.status = "approved"
    db.commit()
    [row] = today(client, aine)["in_progress"]
    assert (row["step"], row["waiting"]) == (4, "Waiting for payment")


def test_a_free_deal_with_no_collection_time_says_it_is_to_agree(client, agreed, db):
    aine, _, deal_id = agreed
    deal = db.get(Deal, deal_id)
    deal.status, deal.price_cents, deal.pickup_at = "approved", 0, None
    db.commit()
    [row] = today(client, aine)["in_progress"]
    assert (row["step"], row["waiting"]) == (4, "Collection to agree")


def test_a_listing_with_part_of_it_in_a_deal_is_matched_and_still_live(client, signup, listing):
    aine, garden = signup(), signup("Phibsborough Garden", "Phibsborough")
    item = listing(aine, "12 chairs")["listing"]
    body = {"quantity": 5}
    r = client.post(f"/api/listings/{item['id']}/reserve", json=body, headers=garden.h)
    assert r.status_code == 201, r.text
    [row] = today(client, aine)["listings"]
    assert (row["step"], row["status"]) == (2, "Matched")


def test_an_exchange_handed_over_today_stays_on_the_map_as_done(client, agreed):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    for party, way in ((aine, "gives"), (candles, "gets")):
        [link] = client.get("/api/loop", headers=party.h).json()["links"]
        assert (link["done"], link["open"], link["handovers"]) == ([way], [], 1)


def test_a_round_goes_to_the_nearest_stop_each_time_and_back(client):
    start = (53.35, -6.30)
    stops = [
        {"title": t, "lat": 53.35, "lon": -6.30 + east}
        for t, east in (("far", 0.06), ("near", 0.01), ("middle", 0.03))
    ]
    ordered, km = home.round_of(start, stops)
    assert [stop["title"] for stop in ordered] == ["near", "middle", "far"]
    assert km == pytest.approx(2 * km_between(start, (53.35, -6.24)), abs=0.1)
    assert home.round_of(start, []) == ([], 0.0)


def test_a_round_adds_up_the_weight_of_its_stops(client, signup, listing):
    candles = signup("Liberties Candle Co", "The Liberties")
    for seller, text in (
        (signup(), "12 keep cups"),
        (signup("Kiln Lane", "Smithfield"), "10 hessian coffee sacks"),
    ):
        item = listing(seller, text, price_cents=0)["listing"]
        deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=candles.h).json()
        client.post(f"/api/deals/{deal['id']}/approve", headers=seller.h)
    [day] = today(client, candles)["collections"]
    assert sorted(stop["weight_kg"] for stop in day["collect"]) == [2.4, 5]
    assert day["kg"] == 7.4 and day["km"] > 0
