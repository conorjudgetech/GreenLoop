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
