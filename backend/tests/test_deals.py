from app.models import (
    Deal,
    Listing,
)


def act(client, party, deal_id, action, **body):
    return client.post(f"/api/deals/{deal_id}/{action}", json=body or None, headers=party.h)


def detail(client, party, deal_id):
    return client.get(f"/api/deals/{deal_id}", headers=party.h).json()


def approve_both(client, aine, candles, deal_id):
    act(client, aine, deal_id, "approve")
    return act(client, candles, deal_id, "approve").json()


def pass_code(client, candles, deal_id):
    return client.get(f"/api/deals/{deal_id}/pass", headers=candles.h).json()["code"]


def test_each_side_sees_the_deal_in_its_own_role(client, agreed):
    aine, candles, deal_id = agreed
    mine, theirs = detail(client, aine, deal_id), detail(client, candles, deal_id)
    assert (mine["role"], mine["other"]["name"], mine["needs_you"]) == (
        "seller",
        "Liberties Candle Co",
        True,
    )
    assert (theirs["role"], theirs["listing"]["title"]) == ("buyer", "Keep cups")


def test_a_deal_comes_with_its_steps_and_never_the_pass_code(client, agreed):
    aine, _, deal_id = agreed
    body = detail(client, aine, deal_id)
    assert body["next"] == "approve" and len(body["events"]) == 6
    assert "pass_code" not in body


def test_only_the_two_sides_can_see_a_deal(client, agreed, signup):
    other = signup("Ringsend Upholstery", "Ringsend")
    response = client.get(f"/api/deals/{agreed[2]}", headers=other.h)
    assert response.status_code == 403 and response.json()["error"]["code"] == "not_yours"


def test_a_deal_is_approved_once_both_sides_have_approved(client, agreed):
    aine, candles, deal_id = agreed
    first = act(client, aine, deal_id, "approve").json()["deal"]
    assert (first["status"], first["next"]) == ("agreed", "wait")
    assert detail(client, candles, deal_id)["next"] == "approve"
    second = act(client, candles, deal_id, "approve").json()["deal"]
    assert second["status"] == "paid"
    approvals = [e for e in detail(client, aine, deal_id)["events"] if e["kind"] == "approved"]
    assert [e["text"] for e in approvals] == [
        "Approved by Áine's Café.",
        "Approved by Liberties Candle Co.",
    ]


def test_approving_twice_changes_nothing(client, agreed):
    aine, _, deal_id = agreed
    act(client, aine, deal_id, "approve")
    assert act(client, aine, deal_id, "approve").json()["deal"]["status"] == "agreed"
    events = detail(client, aine, deal_id)["events"]
    assert [e["kind"] for e in events].count("approved") == 1


def test_the_buyer_approving_last_holds_the_card(client, agreed):
    aine, candles, deal_id = agreed
    act(client, aine, deal_id, "approve")
    body = act(client, candles, deal_id, "approve").json()["deal"]
    assert body["status"] == "paid" and body["payment_ref"].startswith("sim_")
    assert detail(client, aine, deal_id)["next"] == "scan"
    assert detail(client, candles, deal_id)["next"] == "show_pass"


def test_when_the_seller_approves_last_the_buyer_pays_next(client, agreed):
    aine, candles, deal_id = agreed
    act(client, candles, deal_id, "approve")
    assert act(client, aine, deal_id, "approve").json()["deal"]["status"] == "approved"
    card = detail(client, candles, deal_id)
    assert (card["next"], card["needs_you"]) == ("pay", True)
    assert act(client, candles, deal_id, "approve").json()["deal"]["status"] == "paid"


def test_the_pass_is_for_the_buyer_once_the_deal_is_ready(client, agreed):
    aine, candles, deal_id = agreed
    url = f"/api/deals/{deal_id}/pass"
    assert client.get(url, headers=candles.h).status_code == 409
    approve_both(client, aine, candles, deal_id)
    assert client.get(url, headers=aine.h).status_code == 403
    body = client.get(url, headers=candles.h).json()
    assert len(body["code"]) == 4 and body["code"].isdigit()
    assert body["scan_url"] == f"/scan/{deal_id}?code={body['code']}"


def test_scanning_the_right_code_completes_the_deal(client, session, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    body = act(client, aine, deal_id, "scan", code=pass_code(client, candles, deal_id)).json()
    assert body["status"] == "completed" and body["completed_at"]
    deal = session.get(Deal, deal_id)
    assert session.get(Listing, deal.listing_id).status == "closed"
    seen = detail(client, candles, deal_id)
    assert (seen["status"], seen["events"][-1]["kind"]) == ("completed", "handed_over")
    assert seen["events"][-1]["text"] == "Handed over and scanned. €54.00 paid to Áine's Café."


def test_a_wrong_code_is_refused(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    code = "0000" if pass_code(client, candles, deal_id) != "0000" else "1111"
    response = act(client, aine, deal_id, "scan", code=code)
    assert response.status_code == 422 and response.json()["error"]["code"] == "wrong_code"


def test_scanning_stops_after_five_wrong_codes(client, agreed):
    aine, candles, deal_id = agreed
    approve_both(client, aine, candles, deal_id)
    right = pass_code(client, candles, deal_id)
    wrong = "0000" if right != "0000" else "1111"
    for _ in range(5):
        act(client, aine, deal_id, "scan", code=wrong)
    assert act(client, aine, deal_id, "scan", code=right).status_code == 429


def test_only_the_seller_scans_and_only_once_the_deal_is_ready(client, agreed):
    aine, candles, deal_id = agreed
    assert act(client, aine, deal_id, "scan", code="1234").status_code == 409
    approve_both(client, aine, candles, deal_id)
    code = pass_code(client, candles, deal_id)
    assert act(client, candles, deal_id, "scan", code=code).status_code == 403


def test_a_finished_handover_makes_the_two_businesses_partners(client, agreed, listing):
    aine, candles, deal_id = agreed
    assert detail(client, candles, deal_id)["other"]["partner"] is False
    approve_both(client, aine, candles, deal_id)
    act(client, aine, deal_id, "scan", code=pass_code(client, candles, deal_id))
    other = detail(client, candles, deal_id)["other"]
    assert (other["handovers"], other["partner"]) == (1, True)
    chairs = listing(aine, "4 chairs")["listing"]
    seller = client.get(f"/api/listings/{chairs['id']}", headers=candles.h).json()["seller"]
    assert (seller["handovers"], seller["partner"]) == (1, True)
