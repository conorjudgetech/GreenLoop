import httpx
import pytest
from sqlalchemy import select

from app import places
from app.config import settings
from app.models import Business


def hit(name, lat, lon, country="IE", **parts):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"name": name, "countrycode": country, **parts},
    }


HITS = [
    hit("Manor Street", 53.3536, -6.2852, type="street", district="Stoneybatter", city="Dublin"),
    hit("Manor Place", 53.3541, -6.2860, type="street", district="Stoneybatter", city="Dublin"),
]
PICKED = "Manor Street, Stoneybatter, Dublin"


@pytest.fixture
def asked(monkeypatch):
    questions = []
    monkeypatch.setattr(settings, "geocoder_url", "https://geocoder.test")
    monkeypatch.setattr(places, "known", {})
    monkeypatch.setattr(places, "by_label", {})
    monkeypatch.setattr(places, "ask", lambda q: questions.append(q) or HITS)
    return questions


class Clock:
    def __init__(self):
        self.now, self.slept = 50.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 2))
        self.now += seconds


def test_a_search_gives_short_addresses_with_their_area_and_point(client, asked):
    found = client.get("/api/places", params={"q": "manor street"}).json()
    assert [(p["label"], p["area"]) for p in found] == [
        (PICKED, "Stoneybatter"),
        ("Manor Place, Stoneybatter, Dublin", "Stoneybatter"),
    ]
    assert (found[0]["lat"], found[0]["lon"]) == (53.3536, -6.2852)


def test_the_same_search_is_asked_only_once(client, asked):
    for q in ("Manor Street", "manor  street"):
        assert client.get("/api/places", params={"q": q}).status_code == 200
    assert asked == ["Manor Street"]


def test_a_new_account_sits_at_the_address_it_picked(client, asked, db):
    client.get("/api/places", params={"q": "manor street"})
    body = {"email": "cafe@test.example", "password": "long-enough", "name": "Cafe"}
    r = client.post("/api/auth/register", json=body | {"kind": "business", "address": PICKED})
    assert (r.json()["business"]["address"], r.json()["business"]["area"]) == (
        PICKED,
        "Stoneybatter",
    )
    cafe = db.scalar(select(Business).where(Business.email == "cafe@test.example"))
    assert (cafe.lat, cafe.lon) == (53.3536, -6.2852)
    assert asked == ["manor street"]


def test_a_business_moves_when_its_address_changes(client, asked, signup, db):
    cafe = signup(area="Temple Bar")
    r = client.patch("/api/me", json={"address": PICKED}, headers=cafe.h)
    assert (r.json()["address"], r.json()["area"]) == (PICKED, "Stoneybatter")
    assert db.get(Business, cafe.id).lat == 53.3536


def test_a_lookup_that_does_not_answer_says_so(client, monkeypatch):
    monkeypatch.setattr(settings, "geocoder_url", "https://geocoder.test")
    monkeypatch.setattr(places, "known", {})

    def down(q):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(places, "ask", down)
    r = client.get("/api/places", params={"q": "manor street"})
    assert r.status_code == 503 and "not answering" in r.text
    assert places.place_for("Manor Street, Dublin 7") is None


def test_with_the_lookup_off_the_search_says_so_and_the_district_still_places_an_address(client):
    assert client.get("/api/places", params={"q": "manor street"}).status_code == 503
    body = {"email": "john@test.example", "password": "long-enough", "name": "John"}
    r = client.post(
        "/api/auth/register",
        json=body | {"kind": "individual", "address": "Manor Street, Dublin 7"},
    )
    assert r.json()["business"]["area"] == "Stoneybatter"


def test_requests_are_spaced_stay_in_ireland_lean_towards_dublin_and_name_the_app(monkeypatch):
    clock, sent = Clock(), []
    monkeypatch.setattr(places, "time", clock)
    monkeypatch.setattr(places, "last_asked", 0.0)
    monkeypatch.setattr(settings, "geocoder_url", "https://geocoder.test")
    found = [HITS[0], hit("Manor Street", 54.6, -5.9, country="GB", type="street")]

    def get(url, **asked):
        params = asked["params"]
        sent.append(
            (url, params["bbox"], params["lat"], params["lon"], asked["headers"]["User-Agent"])
        )
        return httpx.Response(200, json={"features": found}, request=httpx.Request("GET", url))

    monkeypatch.setattr(places.httpx, "get", get)
    places.ask("Manor Street")
    clock.now += 0.05
    assert places.ask("Thomas Street") == [HITS[0]]
    assert clock.slept == [0.0, 0.15]
    assert (
        sent == [("https://geocoder.test/api", places.IRELAND, 53.3498, -6.2603, places.AGENT)] * 2
    )


def test_a_house_number_an_area_and_a_named_place_each_read_as_an_address(client, monkeypatch):
    monkeypatch.setattr(settings, "geocoder_url", "https://geocoder.test")
    monkeypatch.setattr(places, "known", {})
    monkeypatch.setattr(places, "by_label", {})
    house = hit(
        "",
        53.35,
        -6.28,
        type="house",
        housenumber="12",
        street="Manor Street",
        district="Stoneybatter",
        city="Dublin",
    )
    area = hit("Stoneybatter", 53.354, -6.284, type="district", city="Dublin")
    shop = hit(
        "Lidl",
        53.355,
        -6.283,
        type="house",
        street="Manor Street",
        district="Stoneybatter",
        city="Dublin",
    )
    monkeypatch.setattr(places, "ask", lambda q: [house, area, shop])
    found = client.get("/api/places", params={"q": "sto"}).json()
    assert [(p["label"], p["area"]) for p in found] == [
        ("12 Manor Street, Stoneybatter, Dublin", "Stoneybatter"),
        ("Stoneybatter, Dublin", "Stoneybatter"),
        ("Lidl, Manor Street, Stoneybatter, Dublin", "Stoneybatter"),
    ]
