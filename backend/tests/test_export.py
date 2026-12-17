import csv
import io

import pytest

from app.ai import DUBLIN
from app.db import utcnow
from app.models import Listing
from tests.test_home import complete


def exported(client, party, period="all"):
    r = client.get("/api/impact/export", params={"period": period}, headers=party.h)
    assert r.status_code == 200, r.text
    return r, list(csv.DictReader(io.StringIO(r.text)))


def give_away(client, giver, taker, listing, text="10 hessian coffee sacks"):
    item = listing(giver, text, price_cents=0)["listing"]
    deal = client.post(f"/api/listings/{item['id']}/reserve", json={}, headers=taker.h).json()
    client.post(f"/api/deals/{deal['id']}/approve", headers=giver.h)
    code = client.get(f"/api/deals/{deal['id']}/pass", headers=taker.h).json()["code"]
    client.post(f"/api/deals/{deal['id']}/scan", json={"code": code}, headers=giver.h)


@pytest.mark.parametrize("period, named", [("year", "%Y"), ("month", "%Y-%m"), ("all", "all")])
def test_the_export_is_a_csv_named_for_the_period(client, signup, period, named):
    r, rows = exported(client, signup(), period)
    filename = f"greenloop-activity-{utcnow().strftime(named)}.csv"
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == f'attachment; filename="{filename}"'
    assert rows == []


def test_each_handover_is_a_row_with_its_item_partner_role_price_and_co2e(client, agreed):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    _, [row] = exported(client, aine)
    assert row == {
        "Date": utcnow().astimezone(DUBLIN).date().isoformat(),
        "Item": "Keep cups",
        "Category": "Packaging",
        "Quantity": "12",
        "Unit": "pieces",
        "Weight (kg)": "2.4",
        "Partner": "Liberties Candle Co",
        "Role": "sold",
        "Price (EUR)": "54.00",
        "CO2e avoided (kg)": str(round(2.4 * 0.75 * 1000 / 907.18474, 2)),
    }
    _, [bought] = exported(client, candles)
    assert (bought["Role"], bought["Partner"]) == ("bought", "Áine's Café")


def test_a_free_item_is_given_by_one_side_and_received_by_the_other(client, signup, listing):
    aine = signup()
    kitchen = signup("Smithfield Community Kitchen", "Smithfield", kind="charity")
    give_away(client, aine, kitchen, listing)
    assert [row["Role"] for row in exported(client, aine)[1]] == ["given"]
    assert [row["Role"] for row in exported(client, kitchen)[1]] == ["received"]
    history = client.get("/api/impact", headers=kitchen.h).json()["history"]
    assert [row["role"] for row in history] == ["received"]


def test_the_export_adds_up_to_the_numbers_activity_shows(client, agreed, listing, signup):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    give_away(client, aine, signup("Smithfield Community Kitchen", "Smithfield"), listing)
    give_away(client, aine, candles, listing, "6 wooden pallets")
    for period in ("month", "year", "all"):
        shown = client.get("/api/impact", params={"period": period}, headers=aine.h).json()
        _, rows = exported(client, aine, period)
        kg = sum(float(row["Weight (kg)"]) for row in rows)
        co2e = sum(float(row["CO2e avoided (kg)"]) for row in rows)
        earned = sum(
            round(float(row["Price (EUR)"]) * 100) for row in rows if row["Role"] == "sold"
        )
        assert len(rows) == shown["completed"] == 3
        assert kg == pytest.approx(shown["kg_diverted"])
        assert co2e == pytest.approx(shown["kg_co2e_avoided"], abs=0.01 * len(rows))
        assert earned == shown["euro_reclaimed_cents"]
        assert [row["Item"] for row in rows] == [row["item"] for row in reversed(shown["history"])]


def test_a_cell_that_starts_like_a_formula_stays_text(client, agreed, db):
    aine, candles, deal_id = agreed
    complete(client, aine, candles, deal_id)
    listing = db.query(Listing).one()
    listing.title, listing.unit = "=HYPERLINK(1)", "=1+1"
    db.commit()
    _, [row] = exported(client, aine)
    assert (row["Item"], row["Unit"]) == ("\t=HYPERLINK(1)", "\t=1+1")


def test_the_export_needs_sign_in(client):
    assert client.get("/api/impact/export").status_code == 401
