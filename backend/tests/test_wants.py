from app.models import Listing
from app.wants import find_matches

JARS = "glass jars or cups for candle making, 200 to 300 ml"


def matches_for(session, listing_id):
    return find_matches(session, session.get(Listing, listing_id))


def test_add_and_list_own_wants(client, signup, want):
    candles = signup("Liberties Candle Co", "The Liberties")
    want(candles, JARS)
    want(signup("Someone Else", "Smithfield"), "chairs", "furniture_equipment")
    wants = client.get("/api/wants", headers=candles.h).json()
    assert [(w["text"], w["max_price_cents"]) for w in wants] == [(JARS, 500)]


def test_add_want_checks_its_fields(client, signup):
    candles = signup("Liberties Candle Co", "The Liberties")
    bad = {"text": "jars", "category": "toys", "max_price_cents": 0}
    assert client.post("/api/wants", json=bad, headers=candles.h).status_code == 422
    bad = {"text": "jars", "category": "other", "max_price_cents": -1}
    assert client.post("/api/wants", json=bad, headers=candles.h).status_code == 422


def test_delete_own_want(client, signup, want):
    candles = signup("Liberties Candle Co", "The Liberties")
    item = want(candles, JARS)
    assert client.delete(f"/api/wants/{item['id']}", headers=candles.h).status_code == 204
    assert client.get("/api/wants", headers=candles.h).json() == []


def test_cannot_delete_another_business_want(client, signup, want):
    item = want(signup("Liberties Candle Co", "The Liberties"), JARS)
    response = client.delete(f"/api/wants/{item['id']}", headers=signup().h)
    assert response.status_code == 403


def test_deleting_a_missing_want_is_not_found(client, signup):
    assert client.delete("/api/wants/nope", headers=signup().h).status_code == 404


def test_match_needs_same_category_and_fitting_words(session, signup, want, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    farms = signup("Dublin Urban Farms", "Phibsborough")
    want(candles, JARS)
    want(farms, "spent coffee grounds for mushroom growing", "horticulture_organic", 0)
    found = matches_for(session, listing(aine, publish=False)["id"])
    assert [m.business.name for m in found] == ["Liberties Candle Co"]
    assert found[0].reason.startswith("Wants glass jars")


def test_match_ignores_businesses_beyond_the_seller_distance(session, signup, want, listing):
    aine = signup(max_distance_km=1)
    want(signup("Liberties Candle Co", "The Liberties"), JARS)
    assert matches_for(session, listing(aine, publish=False)["id"]) == []


def test_match_ignores_own_wants(session, signup, want, listing):
    aine = signup()
    want(aine, JARS)
    assert matches_for(session, listing(aine, publish=False)["id"]) == []


def test_charities_come_first_for_food_when_the_rule_says_so(session, signup, want, listing):
    aine = signup()
    want(signup("Bakery Bistro", "Smithfield"), "bread and rolls for staff", "food_beverage", 100)
    kitchen = signup("Smithfield Community Kitchen", "Smithfield", kind="charity")
    want(kitchen, "surplus bread", "food_beverage", 0)
    found = matches_for(session, listing(aine, "6 sourdough loaves", publish=False)["id"])
    assert [m.business.kind for m in found] == ["charity", "business"]


def test_without_the_rule_the_best_fit_comes_first(session, signup, want, listing):
    aine = signup(charities_first_for_food=False)
    want(signup("Bakery Bistro", "Smithfield"), "bread and rolls, bread for staff", "food_beverage")
    want(signup("Smithfield Kitchen", "Smithfield", kind="charity"), "pies", "food_beverage", 0)
    want(signup("Phibsborough Kitchen", "Phibsborough", kind="charity"), "bread", "food_beverage")
    found = matches_for(session, listing(aine, "6 sourdough loaves", publish=False)["id"])
    assert [m.business.name for m in found] == ["Bakery Bistro", "Phibsborough Kitchen"]


def test_match_keeps_the_top_three_one_per_business(session, signup, want, listing):
    aine = signup()
    for i, area in enumerate(["Smithfield", "The Liberties", "Temple Bar", "Phibsborough"]):
        buyer = signup(f"Buyer {i}", area)
        want(buyer, "cups")
        want(buyer, "keep cups")
    found = matches_for(session, listing(aine, publish=False)["id"])
    assert len(found) == 3 and len({m.business.id for m in found}) == 3
