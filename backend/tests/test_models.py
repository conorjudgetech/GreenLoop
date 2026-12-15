import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.db import Base

API_DIR = Path(__file__).resolve().parents[1]


def test_migration_creates_every_model_table(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=API_DIR,
        env={"DATABASE_URL": url, "PATH": ""},
        check=True,
        capture_output=True,
    )
    tables = set(inspect(create_engine(url)).get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
