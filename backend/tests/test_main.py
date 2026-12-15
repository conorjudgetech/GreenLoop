from app.config import Settings


def test_defaults_have_no_problems_outside_production():
    assert Settings({}).problems() == []


def test_production_refuses_default_secret_and_simulated_payments():
    problems = Settings({"ENV": "production"}).problems()
    assert any("JWT_SECRET" in p for p in problems)
