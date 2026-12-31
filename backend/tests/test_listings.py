import time

import pytest

from app import ai, listings
from tests.conftest import JARS, JPEG, at_once


def draft_photo(client, party, name="shelf.jpg", data=JPEG, kind="image/jpeg"):
    return client.post("/api/listings/draft", files={"photo": (name, data, kind)}, headers=party.h)


def test_shelf_photo_gives_three_drafts_at_the_concept_prices(client, signup):
    drafts = draft_photo(client, signup()).json()["drafts"]
    summary = [(d["title"], d["quantity"], d["unit"], d["price_cents"]) for d in drafts]
    assert summary == [
        ("Keep cups", 12, "pieces", 500),
        ("Serving boards", 2, "pieces", 500),
        ("Glass jars", 1, "lot", 500),
    ]
    assert all(d["status"] == "draft" and d["source"] == "photo" for d in drafts)
    assert drafts[0]["ai_model"] == "simulated" and drafts[0]["prompt_version"] == "lean-3"


def test_an_uploaded_photo_is_kept_in_the_database_and_served(client, signup):
    url = draft_photo(client, signup()).json()["drafts"][0]["photo_url"]
    served = client.get(url)
    assert url.startswith("/api/photos/") and served.content == JPEG
    assert served.headers["content-type"] == "image/jpeg"
    assert "immutable" in served.headers["cache-control"]


def test_a_missing_photo_is_not_found(client):
    assert client.get("/api/photos/nothing-here").status_code == 404


def test_draft_price_is_the_middle_of_the_range_rounded_to_50_cents(client, signup, listing):
    item = listing(signup(), "4 chairs", publish=False)
    assert (item["suggested_low_cents"], item["suggested_high_cents"]) == (1000, 2500)
    assert item["price_cents"] == 1750


def test_cheap_items_become_one_lot(client, signup, listing):
    item = listing(signup(), "30 glass jars", publish=False)
    assert (item["quantity"], item["unit"], item["price_cents"]) == (1, "lot", 500)
    assert item["description"].startswith("About 30 glass jars. Clean glass jars")


def test_draft_needs_a_photo_or_text(client, signup):
    r = client.post("/api/listings/draft", data={"text": "  "}, headers=signup().h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "nothing_to_draft"


def test_draft_refuses_other_file_types(client, signup):
    r = draft_photo(client, signup(), "notes.pdf", b"%PDF-1.4", "application/pdf")
    assert r.json()["error"]["code"] == "bad_photo"


def test_draft_refuses_a_file_that_is_not_really_a_photo(client, signup):
    r = draft_photo(client, signup(), "shelf.png", b"<html>hi</html>", "image/png")
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_photo"


def test_draft_refuses_photos_over_8_mb(client, signup):
    r = draft_photo(client, signup(), data=JPEG + b"\x00" * (8 * 1024 * 1024))
    assert r.json()["error"]["code"] == "photo_too_large"


def test_drafting_needs_sign_in(client):
    assert client.post("/api/listings/draft", data={"text": "cups"}).status_code == 401


def test_browse_shows_only_others_live_listings_with_distance(client, signup, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    listing(aine)
    listing(aine, "4 chairs", publish=False)
    listing(candles, "3 kg candle wax")
    seen = client.get("/api/listings", headers=candles.h).json()
    assert [x["title"] for x in seen] == ["Keep cups"]
    assert seen[0]["seller"]["name"] == "Áine's Café" and 1 < seen[0]["distance_km"] < 2


def test_browse_filters_by_words(client, signup, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    listing(aine)
    listing(aine, "4 chairs")

    def get(query):
        return [x["title"] for x in client.get(f"/api/listings?{query}", headers=candles.h).json()]

    assert get("q=reusable") == ["Keep cups"]


def test_others_cannot_see_a_draft(client, signup, listing):
    item = listing(signup(), publish=False)
    other = signup("Ringsend Upholstery", "Ringsend")
    assert client.get(f"/api/listings/{item['id']}", headers=other.h).status_code == 404


def test_others_can_see_a_live_listing_with_its_seller(client, signup, listing):
    item = listing(signup())["listing"]
    other = signup("Ringsend Upholstery", "Ringsend")
    body = client.get(f"/api/listings/{item['id']}", headers=other.h).json()
    assert body["seller"]["area"] == "Stoneybatter"


def test_owner_can_change_a_draft_and_weight_follows_quantity(client, signup, listing):
    aine = signup()
    item = listing(aine, publish=False)
    body = {"title": "Blue keep cups", "quantity": 6, "price_cents": 450}
    changed = client.patch(f"/api/listings/{item['id']}", json=body, headers=aine.h).json()
    assert (changed["title"], changed["quantity"]) == ("Blue keep cups", 6)
    assert changed["weight_kg"] == 1.2


def test_only_the_owner_can_change_a_listing(client, signup, listing):
    item = listing(signup(), publish=False)
    other = signup("Ringsend Upholstery", "Ringsend")
    r = client.patch(f"/api/listings/{item['id']}", json={"title": "Mine"}, headers=other.h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_yours"


def test_change_refuses_an_unknown_category(client, signup, listing):
    aine = signup()
    item = listing(aine, publish=False)
    r = client.patch(f"/api/listings/{item['id']}", json={"category": "toys"}, headers=aine.h)
    assert r.status_code == 422


def test_a_withdrawn_listing_cannot_be_changed(client, signup, listing):
    aine = signup()
    item = listing(aine, publish=False)
    client.post(f"/api/listings/{item['id']}/withdraw", headers=aine.h)
    r = client.patch(f"/api/listings/{item['id']}", json={"title": "X"}, headers=aine.h)
    assert r.status_code == 409


def test_a_listing_with_an_open_deal_cannot_be_changed(client, signup, listing):
    aine, upholstery = signup(), signup("Ringsend Upholstery", "Ringsend")
    item = listing(aine, "10 hessian coffee sacks")["listing"]
    client.post(f"/api/listings/{item['id']}/reserve", json={"quantity": 4}, headers=upholstery.h)
    r = client.patch(f"/api/listings/{item['id']}", json={"quantity": 2}, headers=aine.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_editable"


def test_publish_makes_a_draft_live_once(client, signup, listing):
    aine = signup()
    published = listing(aine)["listing"]
    assert published["status"] == "live" and published["published_at"]
    r = client.post(f"/api/listings/{published['id']}/publish", headers=aine.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_draft"


def test_withdraw_takes_a_live_listing_down(client, signup, listing):
    aine = signup()
    item = listing(aine)["listing"]
    body = client.post(f"/api/listings/{item['id']}/withdraw", headers=aine.h).json()
    assert body["status"] == "withdrawn"


def test_public_page_needs_no_sign_in_and_hides_drafts(client, signup, listing):
    aine = signup()
    live = listing(aine)["listing"]
    draft = listing(aine, "4 chairs", publish=False)
    body = client.get(f"/api/public/listings/{live['id']}").json()
    assert body["seller"] == {"name": "Áine's Café", "area": "Stoneybatter", "face_url": None}
    assert "seller_id" not in body
    assert client.get(f"/api/public/listings/{draft['id']}").status_code == 404


def test_publishing_twice_at_once_runs_the_agents_once(
    client, file_db, signup, want, listing, monkeypatch
):
    aine = signup()
    want(
        signup("Liberties Candle Co", "The Liberties", monthly_budget_cents=6000),
        JARS,
    )
    url = f"/api/listings/{listing(aine, publish=False)['id']}/publish"
    agents = listings.after_publish
    monkeypatch.setattr(listings, "after_publish", lambda db, x: time.sleep(0.3) or agents(db, x))
    codes = at_once(*[lambda: client.post(url, headers=aine.h).status_code] * 2)
    assert sorted(codes) == [200, 409]


def test_a_listing_says_whether_it_came_from_words_or_a_photo(client, signup):
    from tests.conftest import JPEG

    aine = signup()
    [said] = client.post(
        "/api/listings/draft", data={"text": "12 keep cups"}, headers=aine.h
    ).json()["drafts"]
    photo = {"photo": ("cups.jpg", JPEG, "image/jpeg")}
    [seen] = client.post("/api/listings/draft", files=photo, headers=aine.h).json()["drafts"][:1]
    assert said["origin"] == {"kind": "words", "name": ""}
    assert seen["origin"] == {"kind": "photo", "name": ""}


def test_a_listing_from_words_takes_the_photo_of_the_last_one_with_the_same_title(client, signup):
    from tests.conftest import JPEG

    aine = signup()
    photo = {"photo": ("cups.jpg", JPEG, "image/jpeg")}
    data = {"text": "12 keep cups"}
    [seen] = client.post("/api/listings/draft", files=photo, data=data, headers=aine.h).json()[
        "drafts"
    ]
    [said] = client.post("/api/listings/draft", data=data, headers=aine.h).json()["drafts"]
    other = signup("Tern Roasters", "Phibsborough")
    [theirs] = client.post("/api/listings/draft", data=data, headers=other.h).json()["drafts"]
    assert said["photo_url"] == seen["photo_url"] and seen["photo_url"]
    assert theirs["photo_url"] is None


@pytest.fixture
def browse(client, signup, listing):
    near = signup("Finch and Marrow Deli", "Smithfield")
    far = signup("Ebbtide Brewing", "Ringsend")
    listing(near, "12 keep cups", price_cents=300)
    listing(far, "20 glass jars", price_cents=0)
    listing(far, "4 chairs", price_cents=1500)
    me = signup()

    def get(**params):
        found = client.get("/api/listings", params=params, headers=me.h).json()
        return [x["title"] for x in found]

    return get, near, far


def test_browse_sorts_by_nearest_price_or_newest(browse):
    get, *_ = browse
    assert get(sort="nearest")[0] == "Keep cups"
    assert get(sort="price") == ["Glass jars", "Keep cups", "Chairs"]
    assert get() == get(sort="newest") == ["Chairs", "Glass jars", "Keep cups"]


def test_browse_shows_free_only_or_within_a_distance(browse):
    get, *_ = browse
    assert get(free="true") == ["Glass jars"]
    assert get(within_km=2) == ["Keep cups"]


def test_collect_today_leaves_out_sellers_already_closed(browse, db):
    from app.models import Business

    get, near, _ = browse
    db.get(Business, near.id).closes_at = "00:00"
    db.commit()
    assert get(collect_today="true") == ["Chairs", "Glass jars"]


def test_a_seller_is_open_later_today_until_its_closing_time():
    from datetime import UTC, datetime
    from types import SimpleNamespace as NS

    from app.listings import open_later_today

    four, seven = datetime(2026, 12, 14, 16, tzinfo=UTC), datetime(2026, 12, 14, 19, tzinfo=UTC)
    assert open_later_today(NS(closes_at="18:00"), four)
    assert not open_later_today(NS(closes_at="18:00"), seven)
    assert open_later_today(NS(closes_at=None), seven)


def test_a_draft_says_why_its_price_was_set(client, signup, listing):
    aine = signup()
    assert listing(aine, "4 chairs", publish=False)["price_reason"] == ai.SIMILAR
    stated = listing(aine, "4 chairs at €12 each", publish=False)
    assert stated["price_reason"] == "The price you gave."
    assert listing(aine, "a zither", publish=False)["price_reason"] == ai.GUESS


def test_a_live_draft_keeps_the_brand_and_the_reasons(client, signup, monkeypatch):
    ball = ai.Item(
        title="Football",
        category="other",
        quantity=1,
        weight_kg=0.4,
        condition="New",
        brand="Adidas Al Rihla",
        condition_reason="Clean panels and no scuffs.",
    )
    monkeypatch.setattr(ai, "draft", lambda text, image, name="": ([ball], "gpt-4.1-mini"))
    why = "A match ball like this costs about €150 new."
    monkeypatch.setattr(ai, "priced", lambda item: (2000, 4000, why))
    [made] = draft_photo(client, signup(), "ball.jpg").json()["drafts"]
    assert (made["brand"], made["condition"]) == ("Adidas Al Rihla", "New")
    assert made["price_cents"] == 3000
    assert made["condition_reason"] == "Clean panels and no scuffs."
    assert made["price_reason"] == why


def test_the_owner_can_change_the_brand(client, signup, listing):
    aine = signup()
    item = listing(aine, "4 chairs", publish=False)
    changed = client.patch(f"/api/listings/{item['id']}", json={"brand": "Thonet"}, headers=aine.h)
    assert changed.json()["brand"] == "Thonet"


@pytest.mark.parametrize("kind, status", [(b"WEBP", 201), (b"WAVE", 422)])
def test_a_webp_photo_is_told_from_other_files_of_its_family(client, signup, kind, status):
    data = b"RIFF" + b"\x00" * 4 + kind + b"\x00" * 32
    assert draft_photo(client, signup(), "shelf.webp", data, "image/webp").status_code == status
