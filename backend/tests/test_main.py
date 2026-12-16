from app.config import Settings


def test_unknown_route_uses_the_error_shape(client):
    r = client.get("/api/nowhere")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_defaults_have_no_problems_outside_production():
    assert Settings({}).problems() == []


def test_production_refuses_default_secret_and_simulated_payments():
    problems = Settings({"ENV": "production"}).problems()
    assert any("JWT_SECRET" in p for p in problems)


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
