import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.db import Base
from app.models import AREAS, Business, apart_km, km_between, place_of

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


def test_a_business_without_its_own_point_sits_at_the_centre_of_its_area():
    cafe = Business(area="Stoneybatter")
    workshop = Business(area="The Liberties", lat=53.3345, lon=-6.27)
    assert place_of(cafe) == AREAS["Stoneybatter"] and place_of(workshop) == (53.3345, -6.27)
    centres = km_between(AREAS["Stoneybatter"], AREAS["The Liberties"])
    assert centres < apart_km(cafe, workshop) < 2.5
