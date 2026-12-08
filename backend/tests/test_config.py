import pytest
from pydantic import ValidationError

from app.config import DEV_JWT_SECRET, Settings


def test_database_address_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///other.db")

    assert Settings().database_url == "sqlite:///other.db"


@pytest.mark.parametrize("secret", [DEV_JWT_SECRET, "too-short"])
def test_production_refuses_a_weak_token_secret(secret):
    with pytest.raises(ValidationError):
        Settings(env="production", jwt_secret=secret)


def test_production_starts_with_its_own_token_secret():
    settings = Settings(env="production", jwt_secret="x" * 32)

    assert settings.jwt_secret == "x" * 32
