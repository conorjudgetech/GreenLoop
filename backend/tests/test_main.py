import asyncio
import runpy

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, db, main
from app.config import DEFAULT_JWT_SECRET, Settings, settings
from app.db import make_engine
from app.models import Business


def test_health_reports_simulated_modes_by_default(client):
    body = client.get("/api/health").json()
    assert body == {
        "status": "ok",
        "mode": {"ai": "simulated", "payments": "simulated", "square": "simulated"},
    }


def test_unknown_route_uses_the_error_shape(client):
    r = client.get("/api/nowhere")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_defaults_have_no_problems_outside_production():
    assert Settings({}).problems() == []


def test_production_refuses_default_secret_and_simulated_payments():
    problems = Settings({"ENV": "production"}).problems()
    assert any("JWT_SECRET" in p for p in problems)
    assert any("simulated payments" in p for p in problems)


def test_production_allows_simulated_payments_in_demo_mode():
    env = {"ENV": "production", "DEMO_MODE": "true", "JWT_SECRET": "x" * 40}
    assert Settings(env).problems() == []


def test_production_refuses_default_secret_even_in_demo_mode():
    env = {"ENV": "production", "DEMO_MODE": "true", "JWT_SECRET": DEFAULT_JWT_SECRET}
    assert Settings(env).problems()


def test_live_modes_need_their_keys():
    env = {"AI_MODE": "live", "PAYMENTS_MODE": "stripe", "SQUARE_MODE": "live"}
    assert len(Settings(env).problems()) == 3


def test_an_unknown_mode_is_refused_rather_than_simulated():
    problems = Settings({"PAYMENTS_MODE": "live"}).problems()
    assert problems == ["PAYMENTS_MODE must be simulated or stripe."]


def test_live_ai_works_with_azure_alone_and_needs_no_key():
    env = {
        "AI_MODE": "live",
        "AZURE_OPENAI_ENDPOINT": "https://x.openai.azure.com",
        "AZURE_OPENAI_DEPLOYMENT": "gpt-4.1-mini",
    }
    assert Settings(env).problems() == []


def test_live_ai_works_with_gemini_alone():
    assert Settings({"AI_MODE": "live", "GEMINI_API_KEY": "key"}).problems() == []


def test_live_ai_needs_a_model_from_each_order_set_up():
    env = {"AI_MODE": "live", "GEMINI_API_KEY": "key", "AI_MOVE_ORDER": "azure"}
    assert Settings(env).problems() == [
        "AI_MODE=live needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT, or GEMINI_API_KEY."
    ]


def test_an_unknown_model_in_an_order_is_refused():
    env = {"AI_MODE": "live", "GEMINI_API_KEY": "key", "AI_READ_ORDER": "gemini,other"}
    assert Settings(env).problems() == ["AI_READ_ORDER must list azure, gemini or both."]


def test_the_careless_demo_seller_is_off_by_default():
    assert Settings({}).demo_careless_seller is False
    assert Settings({"DEMO_CARELESS_SELLER": "true"}).demo_careless_seller is True


@pytest.mark.parametrize("length, refused", [(31, True), (32, False)])
def test_production_needs_a_signing_secret_of_32_characters(length, refused):
    env = {"ENV": "production", "DEMO_MODE": "true", "JWT_SECRET": "x" * length}
    assert bool(Settings(env).problems()) is refused


def test_the_app_does_not_start_while_a_setting_has_a_problem(monkeypatch):
    monkeypatch.setattr(settings, "payments_mode", "live")
    with pytest.raises(RuntimeError, match="Refusing to start: PAYMENTS_MODE"):
        runpy.run_module("app.main")


def test_the_app_serves_the_web_app_beside_the_api_when_it_is_told_where_it_is(
    monkeypatch, tmp_path
):
    (tmp_path / "index.html").write_text("<div id=root></div>")
    (tmp_path / "assets").mkdir()
    monkeypatch.setattr(settings, "web_dir", str(tmp_path))
    site = TestClient(runpy.run_module("app.main")["app"])
    assert "root" in site.get("/home").text
    assert site.get("/api/health").json()["status"] == "ok"


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_a_postgresql_address_is_opened_with_psycopg(scheme):
    engine = make_engine(f"{scheme}://greenloop@db.example:5432/greenloop")
    assert engine.url.drivername == "postgresql+psycopg" and engine.url.host == "db.example"


def test_more_calls_than_connections_all_get_an_answer(monkeypatch, tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'busy.db'}",
        connect_args={"check_same_thread": False},
        pool_size=db.CALLS_AT_ONCE,
        max_overflow=0,
        pool_timeout=2,
    )
    db.Base.metadata.create_all(engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(engine, expire_on_commit=False))
    with db.SessionLocal() as session:
        owner = Business(email="a@test.example", password_hash="!", name="Busy", area="Smithfield")
        session.add(owner)
        session.commit()
        headers = {"Authorization": f"Bearer {auth.make_token(owner.id)}"}

    async def all_at_once():
        app = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=app, base_url="http://test") as client:
            calls = [client.get("/api/me", headers=headers) for _ in range(120)]
            return await asyncio.gather(*calls)

    assert {r.status_code for r in asyncio.run(all_at_once())} == {200}
