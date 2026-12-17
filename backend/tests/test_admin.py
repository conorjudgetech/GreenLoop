from sqlalchemy import select

from app import ai
from app.config import settings
from app.models import Deal, ModelCall, PageView
from tests.conftest import JARS


def test_only_named_operators_see_the_operator_page(client, signup, monkeypatch):
    aine = signup()
    assert client.get("/api/admin", headers=aine.h).status_code == 403
    assert client.get("/api/me", headers=aine.h).json()["operator"] is False
    monkeypatch.setattr(settings, "operator_emails", {aine.email})
    assert client.get("/api/admin", headers=aine.h).status_code == 200
    assert client.get("/api/me", headers=aine.h).json()["operator"] is True


def test_the_page_counts_accounts_deals_blocked_moves_and_model_calls(
    client, db, signup, agreed, monkeypatch
):
    monkeypatch.setattr(settings, "operator_emails", {"operator@test.example"})
    me = signup("Operator", "Smithfield")
    monkeypatch.setattr(settings, "operator_emails", {me.email})
    db.add(
        ModelCall(
            kind="Move",
            model="gpt-4.1-mini",
            ok=True,
            input_tokens=1_000_000,
            output_tokens=500_000,
            ms=900,
        )
    )
    db.add(ModelCall(kind="Items photo", model="gemini-3.8-flash", ok=False, ms=20_000))
    db.commit()
    page = client.get("/api/admin", headers=me.h).json()
    assert page["accounts"]["businesses"] == 3
    assert page["accounts"]["signups"][0]["count"] == 3
    assert page["market"]["deals"] == {"agreed": 1}
    assert page["agents"]["deals"] == 1 and page["agents"]["moves_per_deal"] > 0
    rows = {row["call"]: row for row in page["models"]}
    move, photo = rows["Agent move"], rows["Read a photo"]
    assert (move["call"], move["calls"], move["usd"]) == ("Agent move", 1, 1.2)
    assert (photo["call"], photo["failed"], photo["usd"]) == ("Read a photo", 1, 0)
    assert page["model_usd"] == 1.2


def test_a_page_view_keeps_the_page_and_never_the_ids_in_it(client, db, signup, monkeypatch):
    paths = (
        "/deals/3d61a7dc-d500-4be7-89c6-89504d083e06",
        "/deals/2f1b?x=1",
        "/orders/Qm9vbGVhbl9vcmRlcl90b2tlbl94Yg",
        "/home",
    )
    for path in paths:
        assert client.post("/api/seen", json={"path": path}).status_code == 204
    kept = sorted(view.path for view in db.query(PageView))
    assert kept == ["/deals/2f1b", "/deals/:id", "/home", "/orders/:id"]
    me = signup()
    monkeypatch.setattr(settings, "operator_emails", {me.email})
    pages = client.get("/api/admin", headers=me.h).json()["pages"]
    assert {"path": "/home", "views": 1} in pages


def test_the_page_shows_the_newest_emails_with_their_status_and_why_one_was_not_sent(
    client, db, signup, monkeypatch
):
    from app import mail

    monkeypatch.setattr(settings, "smtp_host", "")
    mail.later(db, "ciara@example.ie", "Your bag from Áine's Café", "Code 4821", "<p>4821</p>")
    db.commit()
    me = signup()
    monkeypatch.setattr(settings, "operator_emails", {me.email})
    [kept] = client.get("/api/admin", headers=me.h).json()["outbox"]
    assert (kept["email"], kept["subject"], kept["text"]) == (
        "ciara@example.ie",
        "Your bag from Áine's Café",
        "Code 4821",
    )
    assert (kept["status"], kept["reason"]) == ("Not sent", "SMTP_HOST is not set.")


def test_model_prices_cover_the_models_the_app_uses():
    assert ai.GEMINI in __import__("app.admin", fromlist=["PRICES"]).PRICES


def test_talks_that_failed_are_not_counted_as_deals_agreed_by_agents(
    client, db, signup, want, listing, monkeypatch
):
    monkeypatch.setattr(settings, "operator_emails", {"operator@test.example"})
    me = signup("Operator", "Smithfield")
    aine = signup()
    candles = signup("Liberties Candle Co", "The Liberties", monthly_budget_cents=5000)
    want(candles, JARS)
    assert listing(aine)["deals"] == []
    assert db.scalars(select(Deal.status)).all() == ["cancelled"]
    agents = client.get("/api/admin", headers=me.h).json()["agents"]
    assert (agents["deals"], agents["moves_per_deal"]) == (0, 0)
