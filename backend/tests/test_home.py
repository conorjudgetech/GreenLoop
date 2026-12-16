import pytest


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
