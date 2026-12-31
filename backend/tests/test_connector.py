import hashlib
import logging

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from app.config import settings
from app.connector import HideKeys, deal_line
from app.main import app
from app.models import Business, Connection, Deal, Listing, Want

COMPOST = "40 kg of spent mushroom compost, free"
HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}


@pytest.fixture
def client():
    with TestClient(app, base_url=settings.public_url) as test_client:
        yield test_client


def link_for(client, party) -> str:
    r = client.post("/api/connections/assistant", headers=party.h)
    assert r.status_code == 201, r.text
    return r.json()["url"].removeprefix(settings.public_url)


def rpc(client, path, method, params=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post(path, json=body, headers=HEADERS)


def tool(client, path, name, **arguments) -> str:
    r = rpc(client, path, "tools/call", {"name": name, "arguments": arguments})
    assert r.status_code == 200, r.text
    [content] = r.json()["result"]["content"]
    return content["text"]


@pytest.fixture
def grower(signup):
    return signup("Drumcondra Mushroom Co", "Drumcondra")


@pytest.fixture
def garden(signup, want):
    party = signup("Phibsborough Garden", "Phibsborough")
    want(party, "compost for the raised beds", category="horticulture_organic", max_price_cents=0)
    return party


def test_both_tools_are_listed_with_their_titles_and_hints(client, grower):
    r = rpc(client, link_for(client, grower), "tools/list")
    tools = {t["name"]: t for t in r.json()["result"]["tools"]}
    assert {name: t["title"] for name, t in tools.items()} == {
        "tell_greenloop": "Tell GreenLoop",
        "today": "Today",
    }
    assert tools["today"]["annotations"] == {"readOnlyHint": True}
    assert tools["tell_greenloop"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": False,
    }
    assert all(t["description"] for t in tools.values())


def test_a_wrong_missing_or_turned_off_key_gets_404_with_no_detail(client, grower):
    path = link_for(client, grower)
    assert rpc(client, path, "tools/list").status_code == 200
    for wrong in ("/api/mcp/not-a-key", "/api/mcp/", path + "x", path + "/more"):
        r = rpc(client, wrong, "tools/list")
        assert (r.status_code, r.content) == (404, b"")
    assert client.delete("/api/connections/assistant", headers=grower.h).status_code == 204
    r = rpc(client, path, "tools/list")
    assert (r.status_code, r.content) == (404, b"")


def test_the_key_is_stored_hashed_and_the_link_comes_back_once(client, grower, db):
    url = client.post("/api/connections/assistant", headers=grower.h).json()["url"]
    key = url.rsplit("/", 1)[1]
    assert url == f"{settings.public_url}/api/mcp/{key}" and len(key) >= 43
    [stored] = db.scalars(select(Connection).where(Connection.provider == "assistant"))
    assert stored.access_token == hashlib.sha256(key.encode()).hexdigest()
    shown = client.get("/api/connections", headers=grower.h).json()
    assert [(c["provider"], c["status"]) for c in shown] == [("assistant", "connected")]
    assert key not in str(shown) and stored.access_token not in str(shown)


def test_a_new_link_replaces_the_old_one(client, grower):
    old = link_for(client, grower)
    new = link_for(client, grower)
    assert rpc(client, old, "tools/list").status_code == 404
    assert rpc(client, new, "tools/list").status_code == 200
    assert len(client.get("/api/connections", headers=grower.h).json()) == 1


def test_the_link_needs_a_signed_in_owner(client):
    assert client.post("/api/connections/assistant").status_code == 401
    assert client.delete("/api/connections/assistant").status_code == 401


def test_telling_what_the_business_has_lists_it_and_offers_it_to_a_matching_request(
    client, grower, garden, db
):
    said = tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    assert said == (
        "Listed: 40 kg spent mushroom compost for free.\n"
        "Agreed: 40 kg spent mushroom compost to Phibsborough Garden for free. "
        "Approval waits in GreenLoop under Needs you."
    )
    [listing] = db.scalars(select(Listing))
    assert (listing.seller_id, listing.source, listing.price_cents) == (grower.id, "assistant", 0)
    assert listing.status in ("live", "agreed")
    [deal] = db.scalars(select(Deal))
    assert (deal.buyer_id, deal.status) == (garden.id, "agreed")
    history = client.get(f"/api/deals/{deal.id}", headers=grower.h).json()["events"]
    assert "Drafted from an assistant's words by simulated AI." in [e["text"] for e in history]


def test_telling_what_the_business_has_with_nobody_asking_leaves_it_listed(client, grower, db):
    said = tool(client, link_for(client, grower), "tell_greenloop", words="6 broken pallets")
    assert said == "Listed: 6 broken pallets for free.\nNo match yet."
    [listing] = db.scalars(select(Listing))
    assert (listing.status, listing.source) == ("live", "assistant")


def test_telling_what_the_business_needs_makes_a_request(client, grower, db):
    words = "My serving boards are worn out. Find me eight, up to €9 each."
    said = tool(client, link_for(client, grower), "tell_greenloop", words=words)
    assert said == "Asked for: Serving boards (8), up to €9.00 each.\nNo match yet."
    [want] = db.scalars(select(Want))
    assert (want.business_id, want.text, want.quantity, want.max_price_cents) == (
        grower.id,
        "Serving boards",
        8,
        900,
    )


def test_a_request_with_no_limit_says_only_free_offers_can_be_agreed(client, grower):
    said = tool(client, link_for(client, grower), "tell_greenloop", words="We need compost")
    assert said.splitlines()[1] == (
        "No limit was given, so only free offers can be agreed until one is set."
    )


def test_a_request_is_agreed_with_what_is_already_listed(client, signup, listing):
    grower = signup("Drumcondra Mushroom Co", "Drumcondra")
    garden = signup("Phibsborough Garden", "Phibsborough")
    listing(grower, text=COMPOST)
    said = tool(client, link_for(client, garden), "tell_greenloop", words="We need compost")
    assert said.splitlines()[-1] == (
        "Agreed: 40 kg spent mushroom compost from Drumcondra Mushroom Co for free. "
        "Approval waits in GreenLoop under Needs you."
    )


def test_a_failure_comes_back_as_the_plain_sentence(client, grower):
    r = rpc(
        client,
        link_for(client, grower),
        "tools/call",
        {"name": "tell_greenloop", "arguments": {"words": ", ,"}},
    )
    result = r.json()["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"].endswith("Nothing to list was found. Try a few words.")


def test_words_longer_than_the_app_allows_are_turned_away_and_nothing_is_listed(client, grower, db):
    r = rpc(
        client,
        link_for(client, grower),
        "tools/call",
        {"name": "tell_greenloop", "arguments": {"words": "compost " * 300}},
    )
    result = r.json()["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"].endswith("Say it in a few words, up to 2,000 characters.")
    assert db.scalars(select(Listing)).all() == []


def test_today_lists_what_needs_the_owner(client, grower, garden):
    path = link_for(client, garden)
    assert tool(client, path, "today") == "Nothing needs you.\nNothing booked for collection."
    tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    assert tool(client, path, "today") == (
        "Needs you:\n"
        "Approve: 40 kg spent mushroom compost from Drumcondra Mushroom Co for free.\n"
        "Listed: Drumcondra Mushroom Co, 40 kg spent mushroom compost free. "
        "Matched: Your request, free only. Agreed: Free. Approved: needs you.\n"
        "Nothing booked for collection."
    )


def test_today_lists_what_is_booked_for_collection(client, grower, garden, db):
    tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    [deal] = db.scalars(select(Deal))
    for party in (grower, garden):
        r = client.post(f"/api/deals/{deal.id}/approve", headers=party.h)
        assert r.status_code == 200, r.text
    said = tool(client, link_for(client, garden), "today").splitlines()
    assert said[:2] == ["Nothing needs you.", "Booked for collection:"]
    assert said[2].startswith("Collect 40 kg spent mushroom compost from Drumcondra Mushroom Co, ")


def test_one_business_key_never_reaches_another_business_data(client, signup, grower, garden, db):
    bakery = signup("Temple Bar Bakery", "Temple Bar")
    grower_path, bakery_path = link_for(client, grower), link_for(client, bakery)
    tool(client, grower_path, "tell_greenloop", words=COMPOST)
    tool(client, bakery_path, "tell_greenloop", words="6 broken pallets")
    tool(client, bakery_path, "tell_greenloop", words="We need serving boards")
    sellers = {listing.title: listing.seller_id for listing in db.scalars(select(Listing))}
    assert sellers == {"Spent mushroom compost": grower.id, "Broken pallets": bakery.id}
    assert sorted(w.business_id for w in db.scalars(select(Want))) == sorted([garden.id, bakery.id])
    assert tool(client, grower_path, "today").splitlines()[1] == (
        "Approve: 40 kg spent mushroom compost to Phibsborough Garden for free."
    )
    assert tool(client, bakery_path, "today") == (
        "Nothing needs you.\nNothing booked for collection."
    )


def test_a_request_to_another_host_is_refused(client, grower):
    path = link_for(client, grower)
    r = client.post(
        path,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={**HEADERS, "Host": "elsewhere.example"},
    )
    assert r.status_code == 421


def test_the_sdk_client_lists_and_calls_the_tools_through_the_link(client, grower):
    path = link_for(client, grower)

    async def use() -> tuple[list[str], str]:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url=settings.public_url) as http:
            async with Client(
                streamable_http_client(settings.public_url + path, http_client=http)
            ) as mcp:
                tools = await mcp.list_tools()
                result = await mcp.call_tool("today", {})
                return [t.title for t in tools.tools], result.content[0].text

    titles, said = anyio.run(use)
    assert titles == ["Tell GreenLoop", "Today"]
    assert said == "Nothing needs you.\nNothing booked for collection."


def test_today_gives_the_steps_of_what_needs_the_owner(client, grower, garden):
    path = link_for(client, grower)
    tool(client, path, "tell_greenloop", words=COMPOST)
    said = tool(client, path, "today").splitlines()
    assert said[2].startswith("Listed: By an assistant over MCP, 40 kg spent mushroom compost.")
    assert said[2].endswith("Agreed: Free. Approved: needs you.")


def test_a_listing_from_an_assistant_carries_the_name_its_client_reports(client, grower, db):
    from mcp.types import Implementation

    path = link_for(client, grower)

    async def use() -> None:
        transport = httpx2.ASGITransport(app=app)
        info = Implementation(name="field-notes", title="Field Notes", version="1.0")
        async with httpx2.AsyncClient(transport=transport, base_url=settings.public_url) as http:
            async with Client(
                streamable_http_client(settings.public_url + path, http_client=http),
                client_info=info,
            ) as mcp:
                await mcp.call_tool("tell_greenloop", {"words": COMPOST})

    anyio.run(use)
    [listing] = db.scalars(select(Listing))
    r = client.get(f"/api/listings/{listing.id}", headers=grower.h)
    assert r.json()["origin"] == {"kind": "assistant", "name": "Field Notes"}


def test_a_listing_from_a_client_that_gives_no_name_has_an_empty_name(client, grower, db):
    tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    [listing] = db.scalars(select(Listing))
    r = client.get(f"/api/listings/{listing.id}", headers=grower.h)
    assert r.json()["origin"] == {"kind": "assistant", "name": ""}


def test_a_deal_on_what_an_assistant_listed_waits_for_the_owner_whatever_the_rules(
    client, signup, garden, db
):
    grower = signup("Drumcondra Mushroom Co", "Drumcondra", auto_approve_free=True)
    tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    [deal] = db.scalars(select(Deal))
    assert deal.status == "agreed" and deal.seller_approved_at is None


def test_no_rule_approves_a_reservation_of_what_an_assistant_listed(client, signup, db):
    rules = {"auto_approve_free": True, "auto_approve_sales": True}
    grower = signup("Drumcondra Mushroom Co", "Drumcondra", **rules)
    farm = signup("Ringsend Urban Farm", "Ringsend")
    tool(client, link_for(client, grower), "tell_greenloop", words="6 broken pallets")
    [listing] = db.scalars(select(Listing))
    r = client.post(f"/api/listings/{listing.id}/reserve", json={}, headers=farm.h)
    assert r.status_code == 201 and r.json()["seller_approved_at"] is None


def test_asking_the_assistant_to_find_a_buyer_lists_it(client, grower, db):
    words = "40 kg of spent compost is full. Try to find a buyer for it."
    said = tool(client, link_for(client, grower), "tell_greenloop", words=words)
    assert said.startswith("Listed: 40 kg spent mushroom compost")
    assert db.scalars(select(Want)).all() == []


def test_words_with_no_amount_take_the_amount_the_seller_last_listed(client, grower, garden, db):
    path = link_for(client, grower)
    tool(client, path, "tell_greenloop", words=COMPOST)
    tool(client, path, "tell_greenloop", words="Spent compost is full. Find a buyer for it.")
    latest = db.scalars(select(Listing).order_by(Listing.created_at.desc())).first()
    assert (latest.title, latest.quantity, latest.unit) == ("Spent mushroom compost", 40, "kg")


def test_an_item_with_a_price_is_listed_at_so_much_each(client, grower):
    said = tool(client, link_for(client, grower), "tell_greenloop", words="12 keep cups, €3 each")
    assert said == "Listed: 12 keep cups for €3.00 each.\nNo match yet."


def test_an_offer_that_came_to_nothing_is_said_to_both(client, grower, garden, db):
    rules = client.get("/api/rules", headers=garden.h).json()
    client.put("/api/rules", json={**rules, "max_distance_km": 1}, headers=garden.h)
    said = tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    assert said.splitlines()[1] == "Offered to Phibsborough Garden. No deal this time."
    [deal] = db.scalars(select(Deal))
    buyer = db.get(Business, garden.id)
    assert deal_line(deal, buyer) == "Asked Drumcondra Mushroom Co. No deal this time."


def test_a_deal_that_waits_for_payment_says_so(client, grower, garden, db):
    tool(client, link_for(client, grower), "tell_greenloop", words=COMPOST)
    [deal] = db.scalars(select(Deal))
    deal.status, deal.price_cents = "approved", 500
    said = deal_line(deal, db.get(Business, garden.id))
    assert said.endswith("for €5.00. Payment waits in GreenLoop under Needs you.")


def test_today_tells_the_seller_what_to_hand_over(client, grower, garden, db):
    path = link_for(client, grower)
    tool(client, path, "tell_greenloop", words=COMPOST)
    [deal] = db.scalars(select(Deal))
    for party in (grower, garden):
        client.post(f"/api/deals/{deal.id}/approve", headers=party.h)
    said = tool(client, path, "today").splitlines()
    assert said[2].startswith("Hand over 40 kg spent mushroom compost to Phibsborough Garden, ")


@pytest.mark.parametrize(
    "path, logged", [("/api/mcp/the-key", "/api/mcp/hidden"), ("/api/today", "/api/today")]
)
def test_the_access_log_never_shows_a_connector_key(path, logged):
    args = ("1.2.3.4:5", "POST", path, "1.1", 200)
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s %s %s %s %s", args, None)
    assert HideKeys().filter(record) is True
    assert record.getMessage() == f"1.2.3.4:5 POST {logged} 1.1 200"
