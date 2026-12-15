import pytest

from tests.conftest import JPEG


def test_a_few_words_become_draft_listings(client, signup):
    aine = signup()
    text = "12 keep cups and 5 kg coffee grounds"
    response = client.post("/api/listings/draft", data={"text": text}, headers=aine.h)

    assert response.status_code == 201
    drafts = response.json()["drafts"]
    assert [(d["title"], d["quantity"], d["status"], d["source"]) for d in drafts] == [
        ("Keep cups", 12, "draft", "text"),
        ("Spent coffee grounds", 5, "draft", "text"),
    ]
    assert drafts[0]["seller"] == {"id": aine.id, "name": "Áine's Café", "area": "Stoneybatter"}
    assert drafts[0]["ai_model"] == "simulated"


def test_drafting_needs_sign_in(client):
    assert client.post("/api/listings/draft", data={"text": "cups"}).status_code == 401


def test_draft_needs_a_photo_or_text(client, signup):
    response = client.post("/api/listings/draft", data={"text": "  "}, headers=signup().h)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "nothing_to_draft"


def test_words_with_nothing_to_list_are_refused(client, signup):
    response = client.post("/api/listings/draft", data={"text": "..."}, headers=signup().h)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "nothing_spotted"


def test_draft_price_is_the_middle_of_the_range_rounded_to_50_cents(client, signup):
    response = client.post("/api/listings/draft", data={"text": "4 chairs"}, headers=signup().h)
    item = response.json()["drafts"][0]
    assert (item["suggested_low_cents"], item["suggested_high_cents"]) == (1000, 2500)
    assert item["price_cents"] == 1750


def test_cheap_items_become_one_lot(client, signup):
    response = client.post(
        "/api/listings/draft", data={"text": "30 glass jars"}, headers=signup().h
    )
    item = response.json()["drafts"][0]
    assert (item["quantity"], item["unit"], item["price_cents"]) == (1, "lot", 500)
    assert item["description"].startswith("About 30 glass jars. Clean glass jars")


def test_a_lot_keeps_the_unit_in_its_description(client, signup):
    response = client.post(
        "/api/listings/draft", data={"text": "3 bags of jars"}, headers=signup().h
    )
    assert response.json()["drafts"][0]["description"].startswith("About 3 bags glass jars.")


def draft(client, party, text):
    return client.post("/api/listings/draft", data={"text": text}, headers=party.h).json()["drafts"]


def test_a_price_in_the_owners_words_is_the_listing_price(client, signup):
    [item] = draft(client, signup(), "6 broken pallets, €3.20 each")
    assert (item["title"], item["quantity"], item["price_cents"]) == ("Broken pallets", 6, 320)


@pytest.mark.parametrize(
    "text", ["8 chairs, free", "8 chairs for free", "8 chairs, free to collect"]
)
def test_the_word_free_makes_the_listing_free_and_is_not_an_item(client, signup, text):
    [item] = draft(client, signup(), text)
    assert (item["title"], item["quantity"], item["price_cents"]) == ("Chairs", 8, 0)


@pytest.mark.parametrize(
    ("text", "count", "price"),
    [
        ("6 broken pallets for €18", 1, 300),
        ("6 broken pallets, 2 chairs, €5 each", 2, 300),
        ("20 free-range eggs", 1, 200),
        ("8 chairs free of marks", 1, 1750),
        ("10 chairs, €50 for the lot", 1, 1750),
    ],
)
def test_words_that_do_not_plainly_price_each_one_leave_the_suggested_price(
    client, signup, text, count, price
):
    made = draft(client, signup(), text)
    assert (len(made), made[0]["price_cents"]) == (count, price)


def draft_photo(client, party, name="shelf.jpg", data=JPEG, kind="image/jpeg"):
    files = {"photo": (name, data, kind)}
    return client.post("/api/listings/draft", files=files, headers=party.h)


def test_shelf_photo_gives_three_drafts_at_the_concept_prices(client, signup):
    drafts = draft_photo(client, signup()).json()["drafts"]
    assert [(d["title"], d["quantity"], d["unit"], d["price_cents"]) for d in drafts] == [
        ("Keep cups", 12, "pieces", 500),
        ("Serving boards", 2, "pieces", 500),
        ("Glass jars", 1, "lot", 500),
    ]
    assert all(d["status"] == "draft" and d["source"] == "photo" for d in drafts)


def test_an_uploaded_photo_is_kept_in_the_database_and_served(client, signup):
    url = draft_photo(client, signup()).json()["drafts"][0]["photo_url"]
    served = client.get(url)
    assert url.startswith("/api/photos/") and served.content == JPEG
    assert served.headers["content-type"] == "image/jpeg"
    assert "immutable" in served.headers["cache-control"]


def test_a_missing_photo_is_not_found(client):
    assert client.get("/api/photos/nothing-here").status_code == 404


def test_draft_refuses_other_file_types(client, signup):
    response = draft_photo(client, signup(), "notes.pdf", b"%PDF-1.4", "application/pdf")
    assert response.json()["error"]["code"] == "bad_photo"


def test_draft_refuses_a_file_that_is_not_really_a_photo(client, signup):
    response = draft_photo(client, signup(), "shelf.png", b"<html>hi</html>", "image/png")
    assert response.status_code == 422 and response.json()["error"]["code"] == "bad_photo"


def test_draft_refuses_a_webp_whose_header_is_wrong(client, signup):
    response = draft_photo(client, signup(), "shelf.webp", b"RIFF0000WAVE", "image/webp")
    assert response.json()["error"]["code"] == "bad_photo"


def test_draft_refuses_photos_over_8_mb(client, signup):
    response = draft_photo(client, signup(), data=JPEG + b"\x00" * (8 * 1024 * 1024))
    assert response.json()["error"]["code"] == "photo_too_large"


def test_owner_can_change_a_draft_and_weight_follows_quantity(client, signup):
    aine = signup()
    [item] = draft(client, aine, "12 keep cups")
    body = {"title": "Blue keep cups", "quantity": 6, "price_cents": 450}
    changed = client.patch(f"/api/listings/{item['id']}", json=body, headers=aine.h).json()
    assert (changed["title"], changed["quantity"], changed["price_cents"]) == (
        "Blue keep cups",
        6,
        450,
    )
    assert changed["weight_kg"] == 1.2


def test_only_the_owner_can_change_a_listing(client, signup):
    [item] = draft(client, signup(), "12 keep cups")
    other = signup("Ringsend Upholstery", "Ringsend")
    response = client.patch(f"/api/listings/{item['id']}", json={"title": "Mine"}, headers=other.h)
    assert response.status_code == 403 and response.json()["error"]["code"] == "not_yours"


def test_change_refuses_an_unknown_category(client, signup):
    aine = signup()
    [item] = draft(client, aine, "12 keep cups")
    response = client.patch(
        f"/api/listings/{item['id']}", json={"category": "toys"}, headers=aine.h
    )
    assert response.status_code == 422


def test_changing_a_missing_listing_is_not_found(client, signup):
    response = client.patch("/api/listings/nope", json={"title": "X"}, headers=signup().h)
    assert response.status_code == 404


def test_publish_makes_a_draft_live_once(client, signup, listing):
    aine = signup()
    published = listing(aine)["listing"]
    assert published["status"] == "live" and published["published_at"]
    response = client.post(f"/api/listings/{published['id']}/publish", headers=aine.h)
    assert response.status_code == 409 and response.json()["error"]["code"] == "not_draft"


def test_withdraw_takes_a_live_listing_down(client, signup, listing):
    aine = signup()
    item = listing(aine)["listing"]
    body = client.post(f"/api/listings/{item['id']}/withdraw", headers=aine.h).json()
    assert body["status"] == "withdrawn"


def test_a_withdrawn_listing_cannot_be_changed_or_withdrawn_again(client, signup, listing):
    aine = signup()
    item = listing(aine, publish=False)
    url = f"/api/listings/{item['id']}"
    client.post(f"{url}/withdraw", headers=aine.h)
    assert client.patch(url, json={"title": "X"}, headers=aine.h).status_code == 409
    assert client.post(f"{url}/withdraw", headers=aine.h).status_code == 409


def test_browse_shows_only_others_live_listings_with_distance(client, signup, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    listing(aine)
    listing(aine, "4 chairs", publish=False)
    listing(candles, "3 kg candle wax")
    seen = client.get("/api/listings", headers=candles.h).json()
    assert [x["title"] for x in seen] == ["Keep cups"]
    assert seen[0]["seller"]["name"] == "Áine's Café" and 1 < seen[0]["distance_km"] < 2


def test_browse_filters_by_words_and_category(client, signup, listing):
    aine, candles = signup(), signup("Liberties Candle Co", "The Liberties")
    listing(aine)
    listing(aine, "4 chairs")

    def get(query):
        return [x["title"] for x in client.get(f"/api/listings?{query}", headers=candles.h).json()]

    assert get("q=reusable") == ["Keep cups"]
    assert get("category=furniture_equipment") == ["Chairs"]


def test_others_cannot_see_a_draft(client, signup, listing):
    item = listing(signup(), publish=False)
    other = signup("Ringsend Upholstery", "Ringsend")
    assert client.get(f"/api/listings/{item['id']}", headers=other.h).status_code == 404


def test_others_can_see_a_live_listing_with_its_seller(client, signup, listing):
    item = listing(signup())["listing"]
    other = signup("Ringsend Upholstery", "Ringsend")
    body = client.get(f"/api/listings/{item['id']}", headers=other.h).json()
    assert body["seller"]["area"] == "Stoneybatter"


def test_public_page_needs_no_sign_in_and_hides_drafts(client, signup, listing):
    aine = signup()
    live = listing(aine)["listing"]
    draft = listing(aine, "4 chairs", publish=False)
    body = client.get(f"/api/public/listings/{live['id']}").json()
    assert body["seller"] == {"name": "Áine's Café", "area": "Stoneybatter"}
    assert "seller_id" not in body
    assert client.get(f"/api/public/listings/{draft['id']}").status_code == 404
