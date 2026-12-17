from app.db import utcnow
from app.models import Want
from tests.conftest import PASSWORD
from tests.test_home import complete


def page(client, party, business_id):
    return client.get(f"/api/businesses/{business_id}", headers=party.h)


def test_a_business_page_shows_its_kind_area_month_joined_and_live_listings(
    client, signup, listing
):
    aine = signup()
    viewer = signup("Liberties Candle Co", "The Liberties")
    cups = listing(aine)["listing"]
    listing(aine, "4 chairs", publish=False)
    body = page(client, viewer, aine.id).json()
    assert (body["name"], body["kind"], body["area"]) == ("Áine's Café", "business", "Stoneybatter")
    assert body["member_since"][:7] == utcnow().strftime("%Y-%m")
    assert [(x["id"], x["title"], x["quantity"]) for x in body["listings"]] == [
        (cups["id"], "Keep cups", 12)
    ]


def test_handovers_count_every_completed_deal_and_those_with_you(client, agreed, signup):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    stranger = signup("Cross Guns Hardware", "Phibsborough")
    seen_by_partner = page(client, candles, aine.id).json()
    seen_by_stranger = page(client, stranger, aine.id).json()
    assert (seen_by_partner["handovers"], seen_by_partner["with_you"]) == (1, 1)
    assert (seen_by_stranger["handovers"], seen_by_stranger["with_you"]) == (1, 0)


def test_open_requests_are_counted_and_met_ones_are_not(client, demo, want, db):
    aine, candles = demo
    met = want(candles, "broken pallets", category="raw_materials")
    db.get(Want, met["id"]).met_at = utcnow()
    db.commit()
    assert page(client, aine, candles.id).json()["requests"] == 1


def test_an_individual_shows_only_a_first_name_and_area(client, signup):
    body = {
        "email": "sean@test.example",
        "password": PASSWORD,
        "name": "Seán Murphy",
        "kind": "individual",
        "address": "4 Manor Street, Stoneybatter",
    }
    sean = client.post("/api/auth/register", json=body).json()["business"]
    shown = page(client, signup(), sean["id"])
    assert (shown.json()["name"], shown.json()["area"]) == ("Seán", "Stoneybatter")
    assert "Manor" not in shown.text and "Murphy" not in shown.text


def test_a_page_never_gives_an_email_phone_or_address(client, signup):
    aine = signup()
    mine = {"phone": "+353 1 555 0101", "address": "12 Manor Street, Stoneybatter"}
    assert client.patch("/api/me", json=mine, headers=aine.h).is_success
    shown = page(client, signup("Liberties Candle Co", "The Liberties"), aine.id)
    assert not {"email", "phone", "address", "lat", "lon"} & set(shown.json())
    for private in (aine.email, "555 0101", "Manor"):
        assert private not in shown.text


def test_a_business_page_needs_sign_in_and_a_business_still_here(client, signup):
    aine, gone = signup(), signup("Cross Guns Hardware", "Phibsborough")
    assert client.get(f"/api/businesses/{aine.id}").status_code == 401
    assert page(client, aine, "nobody").status_code == 404
    client.delete("/api/me", headers=gone.h)
    assert page(client, aine, gone.id).status_code == 404


def test_home_and_activity_rows_carry_the_other_party_for_its_page(client, agreed):
    aine, candles, deal_id = agreed
    client.post(f"/api/deals/{deal_id}/approve", headers=aine.h)
    [moving] = client.get("/api/today", headers=aine.h).json()["in_progress"]
    assert moving["other_id"] == candles.id
    client.post(f"/api/deals/{deal_id}/approve", headers=candles.h)
    [day] = client.get("/api/today", headers=candles.h).json()["collections"]
    assert day["collect"][0]["other_id"] == aine.id
    complete(client, aine, candles, deal_id)
    body = client.get("/api/impact", headers=aine.h).json()
    assert body["history"][0]["partner_id"] == candles.id
    assert body["partners"][0]["id"] == candles.id
