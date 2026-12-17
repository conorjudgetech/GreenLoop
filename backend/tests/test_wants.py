from app import agents, ai
from app.config import settings
from app.models import Listing
from app.wants import find_matches
from tests.conftest import at_once

JARS = "glass jars or cups for candle making, 200 to 300 ml"


def matches_for(db, listing_id):
    return find_matches(db, db.get(Listing, listing_id))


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
    r = client.delete(f"/api/wants/{item['id']}", headers=signup().h)
    assert r.status_code == 403


def test_deleting_a_missing_want_is_not_found(client, signup):
    assert client.delete("/api/wants/nope", headers=signup().h).status_code == 404


def test_match_needs_same_category_and_fitting_words(db, signup, want, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    farms = signup("Dublin Urban Farms", "Phibsborough")
    want(candles, JARS)
    want(farms, "spent coffee grounds for mushroom growing", "horticulture_organic", 0)
    found = matches_for(db, listing(aine, publish=False)["id"])
    assert [m.business.name for m in found] == ["Liberties Candle Co"]
    assert found[0].reason.startswith("Wants glass jars")


def test_a_live_model_is_also_asked_about_a_want_in_another_category_that_shares_a_word(
    db, signup, want, listing, monkeypatch
):
    farm, workshop = (
        signup("Poolbeg Urban Farm", "Ringsend"),
        signup("Liberties Furniture Workshop", "The Liberties"),
    )
    cafe = signup("Sorrel Coffee", "Portobello")
    pallets = want(workshop, "broken pallets or other dry timber", "raw_materials", 300)
    want(cafe, "hessian sacks for a display", "raw_materials", 100)
    made = listing(farm, "6 broken pallets", publish=False, category="packaging_containers")
    assert matches_for(db, made["id"]) == []
    asked = []

    def ask(prompt, schema, *args, **kwargs):
        asked.append(prompt)
        return ai.Fits(fits=[ai.Fit(want_id=pallets["id"], score=0.9, reason="Wants pallets")]), "m"

    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(ai, "ask", ask)
    [found] = matches_for(db, made["id"])
    assert found.business.name == "Liberties Furniture Workshop"
    assert "broken pallets or other dry timber" in asked[0] and "hessian" not in asked[0]


def test_match_ignores_businesses_beyond_the_seller_distance(db, signup, want, listing):
    aine = signup(max_distance_km=1)
    want(signup("Liberties Candle Co", "The Liberties"), JARS)
    assert matches_for(db, listing(aine, publish=False)["id"]) == []


def test_match_ignores_own_wants_and_deleted_businesses(client, db, signup, want, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    want(aine, JARS)
    want(candles, JARS)
    client.delete("/api/me", headers=candles.h)
    assert matches_for(db, listing(aine, publish=False)["id"]) == []


def test_the_best_fit_comes_first_whoever_asks(client, db, signup, want, listing):
    aine = signup()
    want(signup("Bakery Bistro", "Smithfield"), "bread and rolls, bread for staff", "food_beverage")
    want(signup("Smithfield Kitchen", "Smithfield", kind="charity"), "pies", "food_beverage", 0)
    want(signup("Phibsborough Kitchen", "Phibsborough", kind="charity"), "bread", "food_beverage")
    found = matches_for(db, listing(aine, "6 sourdough loaves", publish=False)["id"])
    assert [m.business.name for m in found] == ["Bakery Bistro", "Phibsborough Kitchen"]


def test_match_keeps_the_top_three_one_per_business(db, signup, want, listing):
    aine = signup()
    for i, area in enumerate(["Smithfield", "The Liberties", "Temple Bar", "Phibsborough"]):
        buyer = signup(f"Buyer {i}", area)
        want(buyer, "cups")
        want(buyer, "keep cups")
    found = matches_for(db, listing(aine, publish=False)["id"])
    assert len(found) == 3 and len({m.business.id for m in found}) == 3


BOARDS = {"text": "serving boards for the café", "category": "furniture_equipment"}


def test_a_new_want_is_matched_with_what_is_already_listed(client, signup, listing):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=10000)
    body = {**BOARDS, "max_price_cents": 900}
    made = client.post("/api/wants", json=body, headers=aine.h).json()
    deal = client.get(f"/api/deals/{made['deal_id']}", headers=aine.h).json()
    assert (deal["price_cents"], deal["status"]) == (7200, "agreed")


def test_a_new_want_under_the_seller_floor_starts_no_talks(client, signup, listing):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=10000)
    body = {**BOARDS, "max_price_cents": 500}
    assert "deal_id" not in client.post("/api/wants", json=body, headers=aine.h).json()


def test_a_counted_request_is_met_once_and_then_closed(client, signup, listing):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=20000)
    body = {**BOARDS, "quantity": 8, "max_price_cents": 900}
    assert "deal_id" in client.post("/api/wants", json=body, headers=aine.h).json()
    assert client.get("/api/wants", headers=aine.h).json() == []
    assert listing(workshop, "8 serving boards (seconds)")["deals"] == []


def test_a_request_is_open_again_when_its_deal_is_declined(client, signup, listing):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=20000)
    body = {**BOARDS, "quantity": 8, "max_price_cents": 900}
    deal_id = client.post("/api/wants", json=body, headers=aine.h).json()["deal_id"]
    assert client.post(f"/api/deals/{deal_id}/cancel", headers=aine.h).is_success
    [want] = client.get("/api/wants", headers=aine.h).json()
    assert (want["text"], want["quantity"], want["met_at"]) == (BOARDS["text"], 8, None)


def test_a_request_with_no_count_stays_open_after_a_match(client, signup, listing):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=20000)
    made = client.post("/api/wants", json={**BOARDS, "max_price_cents": 900}, headers=aine.h).json()
    assert "deal_id" in made
    assert [w["id"] for w in client.get("/api/wants", headers=aine.h).json()] == [made["id"]]


def test_two_requests_at_the_same_moment_do_not_both_get_the_one_lot(
    client, file_db, signup, listing
):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)")
    buyers = [
        signup(name, "Smithfield", monthly_budget_cents=10000)
        for name in ("Finch and Marrow Deli", "Smithfield Community Kitchen")
    ]
    body = {**BOARDS, "max_price_cents": 900}
    made = at_once(
        *[lambda b=b: client.post("/api/wants", json=body, headers=b.h).json() for b in buyers]
    )
    assert len([want for want in made if want.get("deal_id")]) == 1


def test_a_new_request_locks_every_listing_it_may_take_in_one_order_before_any_talk(
    client, signup, listing, monkeypatch
):
    for name in ("Liberties Furniture Workshop", "Ringsend Upholstery"):
        listing(signup(name, "The Liberties"), "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=10000)
    steps = []
    lock, talk = agents.lock_listing, agents.run_talk
    monkeypatch.setattr(
        agents,
        "lock_listing",
        lambda db, listing_id: steps.append(listing_id) or lock(db, listing_id),
    )
    monkeypatch.setattr(agents, "run_talk", lambda *args: steps.append("talk") or talk(*args))
    monkeypatch.setattr(ai, "agent_move", lambda view: ai.Move(action="walk_away"))
    client.post("/api/wants", json={**BOARDS, "max_price_cents": 900}, headers=aine.h)
    assert steps[2:] == ["talk", "talk"] and steps[:2] == sorted(steps[:2])
