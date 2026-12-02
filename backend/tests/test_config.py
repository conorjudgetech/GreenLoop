from app.config import Settings


def test_database_address_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///other.db")

    assert Settings().database_url == "sqlite:///other.db"
