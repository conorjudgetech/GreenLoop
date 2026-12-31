import pytest

from app import ai, say
from app.db import ApiError
from app.deals import available
from app.models import Listing
from app.say import WHAT

BOARDS = "My serving boards are worn out. Find me eight, up to €9 each."


def test_a_sentence_that_asks_becomes_a_request_with_fields(client, signup):
    aine = signup()
    said = client.post("/api/say", json={"text": BOARDS}, headers=aine.h).json()
    assert said == {
        "kind": "request",
        "request": {
            "text": "Serving boards",
            "category": "furniture_equipment",
            "quantity": 8,
            "max_price_cents": 900,
        },
        "draft": {
            "text": BOARDS,
            "item": "Serving boards",
            "category": "furniture_equipment",
            "quantity": 8,
            "limit_cents": 900,
            "suggested": False,
        },
    }
    assert client.get("/api/wants", headers=aine.h).json() == []


def test_a_sentence_that_offers_becomes_a_draft_listing(client, signup):
    grower = signup("Drumcondra Mushroom Co", "Drumcondra")
    said = client.post("/api/say", json={"text": "40 kg spent compost"}, headers=grower.h).json()
    [draft] = said["drafts"]
    assert said["kind"] == "listing"
    found = (draft["title"], draft["quantity"], draft["unit"], draft["condition"], draft["status"])
    assert found == ("Spent mushroom compost", 40, "kg", "By-product", "draft")


def test_a_price_in_the_owners_words_is_the_listing_price(client, signup):
    said = client.post(
        "/api/say", json={"text": "6 broken pallets, €3.20 each"}, headers=signup().h
    )
    [draft] = said.json()["drafts"]
    assert (draft["title"], draft["quantity"], draft["price_cents"]) == ("Broken pallets", 6, 320)


@pytest.mark.parametrize(
    "text, quantity", [("three chairs", 3), ("Fifteen chairs", 15), ("more chairs", 8)]
)
def test_a_number_in_words_is_kept_and_no_number_takes_the_last_one(client, signup, text, quantity):
    aine = signup()
    for words in ("8 chairs", text):
        said = client.post("/api/say", json={"text": words}, headers=aine.h).json()
    [draft] = said["drafts"]
    assert (draft["title"], draft["quantity"]) == ("Chairs", quantity)


@pytest.mark.parametrize(
    "text, unit, kept",
    [
        ("The spent compost is bagged, about forty kilos. Offer it for free", "bags", (40, "kg")),
        ("The spent compost is bagged, about 40 kg. Offer it for free", "bags", (40, "kg")),
        ("Two bags of spent compost, 40 kg", "bags", (1, "bags")),
        ("An espresso machine, 40 kg", "pieces", (1, "pieces")),
    ],
)
def test_a_weight_in_the_owners_words_is_the_quantity(
    client, signup, monkeypatch, text, unit, kept
):
    item = ai.Item(title="Surplus", category="other", quantity=1, unit=unit, weight_kg=40)
    monkeypatch.setattr(ai, "draft", lambda text, image: ([item], "gpt-4.1-mini"))
    [draft] = client.post("/api/say", json={"text": text}, headers=signup().h).json()["drafts"]
    assert (draft["quantity"], draft["unit"], draft["weight_kg"]) == (*kept, 40)


@pytest.mark.parametrize(
    "text", ["8 chairs, free", "8 chairs for free", "8 chairs, free to collect"]
)
def test_the_word_free_makes_the_listing_free_and_is_not_an_item(client, signup, text):
    said = client.post("/api/say", json={"text": text}, headers=signup().h)
    [draft] = said.json()["drafts"]
    assert (draft["title"], draft["quantity"], draft["price_cents"]) == ("Chairs", 8, 0)


@pytest.mark.parametrize(
    ("text", "drafts", "price"),
    [
        ("6 keep cups for €18", 1, 500),
        ("6 keep cups, 2 chairs, €5 each", 2, 500),
        ("20 free-range eggs", 1, 200),
        ("8 chairs free of marks", 1, 1750),
        ("10 chairs, €50 for the lot", 1, 1750),
    ],
)
def test_words_that_do_not_plainly_price_each_one_leave_the_suggested_price(
    client, signup, text, drafts, price
):
    made = client.post("/api/say", json={"text": text}, headers=signup().h).json()["drafts"]
    assert (len(made), made[0]["price_cents"]) == (drafts, price)


def test_a_sentence_needs_a_signed_in_owner_and_some_words(client, signup):
    assert client.post("/api/say", json={"text": BOARDS}).status_code == 401
    assert client.post("/api/say", json={"text": "hi"}, headers=signup().h).status_code == 422


def test_a_request_reads_the_price_the_count_and_the_item():
    wanted = ai.simulated_want("Looking for a coffee machine, 150 euro at most")
    assert (wanted.text, wanted.quantity, wanted.max_price_cents) == ("Coffee machine", 1, 15000)
    wanted = ai.simulated_want("We need glass jars for jam")
    assert (wanted.text, wanted.category, wanted.quantity) == (
        "Glass jars",
        "packaging_containers",
        None,
    )
    assert wanted.max_price_cents == 0


def test_the_condition_is_read_from_the_words():
    found = [
        ai.condition_of(text)
        for text in (
            "8 serving boards (seconds)",
            "40 kg spent compost",
            "12 unopened boxes",
            "6 chairs",
        )
    ]
    assert found == ["Imperfect", "By-product", "New", "Good"]
    [boards] = ai.simulated_draft("", "8 serving boards (seconds)")
    assert (boards.title, boards.condition) == ("Serving boards", "Imperfect")


def test_a_request_for_six_takes_six_and_leaves_the_rest_listed(client, db, signup, listing):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    boards = listing(workshop, "8 serving boards (seconds)")
    aine = signup(monthly_budget_cents=10000)
    body = {
        "text": "Serving boards",
        "category": "furniture_equipment",
        "quantity": 6,
        "max_price_cents": 900,
    }
    made = client.post("/api/wants", json=body, headers=aine.h).json()
    deal = client.get(f"/api/deals/{made['deal_id']}", headers=aine.h).json()
    assert (deal["quantity"], deal["price_cents"], deal["status"]) == (6, 5400, "agreed")
    assert deal["listing"]["condition"] == "Imperfect"
    left = db.get(Listing, boards["listing"]["id"])
    assert (left.status, available(db, left)) == ("live", 2)


def test_a_request_with_no_price_gets_the_middle_price_of_the_same_thing_nearby(
    client, signup, listing
):
    workshop = signup("Liberties Furniture Workshop", "The Liberties")
    listing(workshop, "8 serving boards (seconds)", price_cents=1000)
    listing(workshop, "4 serving boards (seconds)", price_cents=1200)
    listing(workshop, "2 serving boards (seconds)", price_cents=800)
    aine = signup()
    draft = client.post(
        "/api/say", json={"text": "Need new serving boards"}, headers=aine.h
    ).json()["draft"]
    assert (draft["item"], draft["quantity"], draft["limit_cents"], draft["suggested"]) == (
        "Serving boards",
        None,
        1000,
        True,
    )


def test_a_request_with_no_price_and_nothing_nearby_gets_the_usual_price(client, signup):
    draft = client.post(
        "/api/say", json={"text": "Need new serving boards"}, headers=signup().h
    ).json()["draft"]
    assert (draft["limit_cents"], draft["suggested"]) == (600, True)


def test_a_request_for_something_free_suggests_no_limit(client, signup):
    draft = client.post(
        "/api/say", json={"text": "Need spent coffee grounds, free"}, headers=signup().h
    ).json()["draft"]
    assert (draft["limit_cents"], draft["suggested"]) == (0, False)


@pytest.mark.parametrize(
    "text", ["What is waiting on me?", "What needs me?", "Does anything need my approval?"]
)
def test_a_question_is_answered_from_the_account_and_nothing_is_saved(
    client, signup, listing, text
):
    aine = signup()
    listing(aine, "4 chairs")
    said = client.post("/api/say", json={"text": text}, headers=aine.h).json()
    assert said["kind"] == "reply" and said["text"].startswith("Needs you: 0.")
    assert "Your listings: 1." in said["text"]
    assert client.get("/api/wants", headers=aine.h).json() == []


def test_words_that_name_nothing_get_a_question_back_not_a_request(client, signup, monkeypatch):
    aine = signup()
    monkeypatch.setattr(ai, "said", lambda text: "request")
    monkeypatch.setattr(
        ai, "want_from", lambda text: (ai.Wanted(text="unspecified item", category="other"), "m")
    )
    said = client.post(
        "/api/say", json={"text": "I'd like to book an order"}, headers=aine.h
    ).json()
    assert said == {"kind": "reply", "text": WHAT}
    assert client.get("/api/wants", headers=aine.h).json() == []


def test_anything_else_gets_one_line_on_what_the_agent_does(client, signup, monkeypatch):
    aine = signup()
    monkeypatch.setattr(ai, "said", lambda text: "other")
    said = client.post(
        "/api/say", json={"text": "What's the sustainability news today?"}, headers=aine.h
    ).json()
    assert said["kind"] == "reply" and said["text"].startswith(
        "I can list what you have, find what you need"
    )


def test_a_live_answer_sees_only_the_accounts_own_facts(client, signup, listing, monkeypatch):
    aine = signup()
    listing(aine, "4 chairs")
    seen = {}

    def ask(prompt, schema, image=None, order=""):
        seen["prompt"] = prompt
        return ai.Reply(text="You have one listing up."), "m"

    monkeypatch.setattr(ai, "live", lambda: True)
    monkeypatch.setattr(ai, "said", lambda text: "question")
    monkeypatch.setattr(ai, "ask", ask)
    said = client.post("/api/say", json={"text": "How many listings?"}, headers=aine.h).json()
    assert said == {"kind": "reply", "text": "You have one listing up."}
    assert '"listings": ["Chairs (listed)"]' in seen["prompt"]


def test_a_fault_that_is_not_about_the_words_is_passed_on(client, signup, monkeypatch):
    def away(*args, **kwargs):
        raise ApiError(503, "away", "Not now.")

    monkeypatch.setattr(say, "read_words", away)
    r = client.post("/api/say", json={"text": "12 keep cups"}, headers=signup().h)
    assert r.status_code == 503 and r.json()["error"]["message"] == "Not now."
