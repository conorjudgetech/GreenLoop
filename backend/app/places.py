import threading
import time

import httpx
from fastapi import APIRouter, Query

from app.config import settings
from app.db import ApiError, require

router = APIRouter()

# Source: https://github.com/komoot/photon
# Source: https://github.com/komoot/photon/blob/master/docs/api-v1.md
AGENT = "GreenLoop/1.0 (+https://greenloop.ie)"
GAP_S = 0.2
DUBLIN = {"lat": 53.3498, "lon": -6.2603}
IRELAND = "-10.7,51.3,-5.9,55.5"
TOWNS = ("district", "locality", "city", "county")
PLACES = ("district", "locality", "city")
known: dict[str, list[dict]] = {}
by_label: dict[str, dict] = {}
asking = threading.Lock()
last_asked = 0.0


def ask(q: str) -> list[dict]:
    global last_asked
    with asking:
        time.sleep(max(0.0, last_asked + GAP_S - time.monotonic()))
        last_asked = time.monotonic()
        r = httpx.get(
            f"{settings.geocoder_url}/api",
            params={"q": q, "limit": 10, "lang": "en", "bbox": IRELAND} | DUBLIN,
            headers={"User-Agent": AGENT},
            timeout=6,
        )
    r.raise_for_status()
    return [
        hit for hit in r.json().get("features", []) if hit["properties"].get("countrycode") == "IE"
    ]


def place_of_hit(hit: dict) -> dict:
    parts = hit["properties"]
    lon, lat = hit["geometry"]["coordinates"]
    name = parts.get("name", "")
    street = " ".join(p for p in (parts.get("housenumber"), parts.get("street")) if p)
    town = name if parts.get("type") in PLACES else ""
    area = town or next((parts[key] for key in TOWNS if parts.get(key)), "")
    city = parts.get("city") or parts.get("county") or ""
    label = ", ".join(dict.fromkeys(p for p in (name, street, area, city) if p))
    return {"label": label, "area": area[:40], "lat": float(lat), "lon": float(lon)}


def look_up(q: str) -> list[dict]:
    key = " ".join(q.lower().split())
    if key not in known:
        found = {place["label"]: place for place in map(place_of_hit, ask(q))}
        known[key] = list(found.values())[:5]
        by_label.update(found)
    return known[key]


def place_for(address: str) -> dict | None:
    if not settings.geocoder_url:
        return None
    try:
        return by_label.get(address) or next(iter(look_up(address)), None)
    except httpx.HTTPError:
        return None


@router.get("/places")
def places(q: str = Query(min_length=3, max_length=200)):
    require(bool(settings.geocoder_url), 503, "lookup_off", "Address lookup is off.")
    try:
        return look_up(q)
    except httpx.HTTPError as error:
        raise ApiError(
            503, "lookup_down", "Address lookup is not answering. Try again in a minute."
        ) from error
