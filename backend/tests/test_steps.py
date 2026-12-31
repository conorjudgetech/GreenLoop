import json

import pytest
from sqlalchemy import delete

from app.models import DealEvent, Listing
from app.steps import origin_words
from tests.test_deals import act, approve_both, detail


def keys_and_states(deal):
    return [(step["key"], step["state"]) for step in deal["steps"]]


def test_an_agreed_deal_has_five_steps_with_approval_current(client, agreed):
    aine, _, deal_id = agreed
    deal = detail(client, aine, deal_id)
    assert keys_and_states(deal) == [
        ("listed", "done"),
        ("matched", "done"),
        ("agreed", "done"),
        ("approved", "current"),
        ("done", "waiting"),
    ]
    assert all(step["at"] for step in deal["steps"][:3])
    assert deal["steps"][3]["needs_you"] is True and deal["needs_you"] is True


def test_the_steps_are_worded_for_the_seller_and_for_the_buyer(client, agreed):
    aine, candles, deal_id = agreed
    seller, buyer = detail(client, aine, deal_id), detail(client, candles, deal_id)
    assert seller["steps"][0]["text"] == "From your words, 12 keep cups"
    assert seller["steps"][1]["text"].startswith("Liberties Candle Co asked for ")
    assert buyer["steps"][0]["text"].startswith("Áine's Café, 12 keep cups at ")
    assert buyer["steps"][1]["text"] == "Your request, up to €5 each"
    assert buyer["steps"][1]["detail"][1] == "Up to €5 each, within 5 km"
    assert seller["steps"][2]["text"] == buyer["steps"][2]["text"] == "€4.50 each"


def test_offers_count_every_move_and_the_blocked_one(client, agreed):
    aine, candles, deal_id = agreed
    offers = detail(client, candles, deal_id)["offers"]
    assert (offers["count"], offers["blocked"]) == (4, 1)
    assert [(m["who"], m["action"], m["amount"]) for m in offers["moves"]] == [
        ("Your agent", "Offer", "€4 each"),
        ("Agent for Áine's Café", "Accept", "€4 each"),
        ("Agent for Áine's Café", "Counter", "€4.50 each"),
        ("Your agent", "Accept", "€4.50 each"),
    ]
    assert offers["moves"][1]["result"] == "Blocked by the rules of Áine's Café"
    assert offers["moves"][3]["result"] == "Agreed"


def test_nothing_the_buyer_receives_shows_the_seller_floor(client, agreed):
    aine, candles, deal_id = agreed
    seen = json.dumps(detail(client, candles, deal_id), ensure_ascii=False)
    assert "floor of" not in seen and "€4.50 each is" not in seen
    export = json.dumps(client.get("/api/me/export", headers=candles.h).json(), ensure_ascii=False)
    assert "floor of" not in export


def test_the_seller_sees_why_its_own_rule_blocked_a_move(client, agreed):
    aine, _, deal_id = agreed
    blocked = [e for e in detail(client, aine, deal_id)["events"] if e["kind"] == "blocked"]
    assert "under Áine's Café's floor of €4.50 each" in blocked[0]["text"]


def test_a_move_blocked_by_the_buyer_budget_is_explained_only_to_the_buyer(
    client, signup, want, listing, db
):
    from sqlalchemy import select

    from app.models import Deal

    seller = signup(floor_percent=50)
    buyer = signup("Liberties Candle Co", "The Liberties", monthly_budget_cents=4500)
    want(buyer, "keep cups for candles", max_price_cents=500)
    listing(seller)
    [deal] = db.scalars(select(Deal))

    def blocked(party):
        return [
            e["text"] for e in detail(client, party, deal.id)["events"] if e["kind"] == "blocked"
        ]

    assert blocked(seller) == ["Blocked by the rules of Liberties Candle Co."]
    assert "budget" in blocked(buyer)[0]


def test_the_other_side_approving_shows_on_the_approval_step(client, agreed):
    aine, candles, deal_id = agreed
    act(client, aine, deal_id, "approve")
    assert detail(client, candles, deal_id)["steps"][3]["text"] == "Áine's Café approved"
    assert detail(client, aine, deal_id)["steps"][3]["text"] == "Waiting for Liberties Candle Co"


def test_after_both_approve_the_handover_is_current_and_then_done(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    deal = detail(client, candles, deal_id)
    assert deal["steps"][3] | {"at": None} == {
        "key": "approved",
        "state": "done",
        "at": None,
        "text": "€54 held",
        "detail": [],
        "needs_you": False,
    }
    assert deal["steps"][4]["state"] == "current" and " at " in deal["steps"][4]["text"]
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    act(client, aine, deal_id, "scan", code=code)
    assert keys_and_states(detail(client, aine, deal_id))[-1] == ("done", "done")


def test_a_cancelled_deal_says_so_on_the_step_where_it_stopped(client, agreed):
    aine, _, deal_id = agreed
    act(client, aine, deal_id, "cancel")
    deal = detail(client, aine, deal_id)
    assert deal["steps"][3]["state"] == "waiting" and deal["steps"][3]["text"] == "Cancelled"
    assert deal["steps"][4]["text"] == ""


def test_the_buyer_sees_its_own_rules_checked(client, agreed):
    _, candles, deal_id = agreed
    checks = detail(client, candles, deal_id)["checks"]
    assert [(c["name"], c["rule"], c["value"], c["passed"]) for c in checks] == [
        ("Your limit", "Up to €5 each", "€4.50", True),
        ("Your budget", "€60 a month", "€54", True),
        ("Your distance", "Up to 5 km", f"{checks[2]['value']}", True),
        ("Rules of Áine's Café", "", "Passed", True),
    ]


def test_the_buyer_reads_where_the_seller_listing_came_from(client, agreed):
    _, candles, deal_id = agreed
    deal = detail(client, candles, deal_id)
    assert deal["steps"][0]["detail"][0] == "Listed by Áine's Café from words"
    assert deal["listing"]["origin"] == {"kind": "words", "name": ""}


def test_the_buyer_gets_its_own_limit_and_never_the_seller_floor(client, agreed):
    _, candles, deal_id = agreed
    deal = detail(client, candles, deal_id)
    assert deal["limit_cents"] == 500 and "floor_cents" not in deal


def test_the_seller_gets_its_own_floor_and_never_the_buyer_limit(client, agreed):
    aine, _, deal_id = agreed
    deal = detail(client, aine, deal_id)
    assert deal["floor_cents"] == 450 and "limit_cents" not in deal


def test_a_free_deal_both_have_approved_says_who_and_not_the_step_name_again(
    client, signup, listing
):
    aine = signup(auto_approve_free=True)
    kitchen = signup("Smithfield Community Kitchen", "Smithfield")
    item = listing(aine, "2 kg of spent coffee grounds, free")["listing"]
    r = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=kitchen.h)
    approved = detail(client, kitchen, r.json()["id"])["steps"][3]
    assert (approved["state"], approved["text"]) == ("done", "Both owners")


def test_a_handed_over_deal_with_no_recorded_acceptance_still_shows_its_price(client, db, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]
    act(client, aine, deal_id, "scan", code=code)
    db.execute(delete(DealEvent).where(DealEvent.kind == "accepted"))
    db.commit()
    assert detail(client, aine, deal_id)["steps"][2]["text"] == "€4.50 each"


def test_a_request_is_quoted_in_lower_case_inside_a_sentence(client, signup, want, listing):
    aine = signup()
    candles = signup("Liberties Candle Co", "The Liberties", monthly_budget_cents=6000)
    want(candles, "Glass jars or cups for candle making, 200 to 300 ml")
    deal_id = listing(aine)["deals"][0]["id"]
    text = detail(client, aine, deal_id)["steps"][1]["text"]
    assert (
        text == "Liberties Candle Co asked for glass jars or cups for candle making, 200 to 300 ml"
    )


@pytest.mark.parametrize(
    "source, own, words",
    [
        ("square", True, "from your till"),
        ("square", False, "from the till"),
        ("manual", True, "by hand"),
    ],
)
def test_the_first_step_says_when_a_listing_came_from_the_till_or_by_hand(source, own, words):
    assert origin_words(Listing(source=source, origin_name=""), own) == words
