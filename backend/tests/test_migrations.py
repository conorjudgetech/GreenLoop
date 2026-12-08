import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from app.models import Base


@pytest.fixture
def migrated(tmp_path):
    database = f"sqlite:///{tmp_path / 'migrated.db'}"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "DATABASE_URL": database},
        check=True,
    )
    engine = create_engine(database)
    yield inspect(engine)
    engine.dispose()


def test_migrations_run_on_a_new_database(migrated):
    assert "alembic_version" in migrated.get_table_names()


def test_migrations_make_the_same_tables_as_the_models(migrated):
    for table in Base.metadata.sorted_tables:
        columns = {column["name"] for column in migrated.get_columns(table.name)}
        assert columns == set(table.columns.keys())
