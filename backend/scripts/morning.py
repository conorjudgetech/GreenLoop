import argparse
import os
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from app.ai import DUBLIN
from app.seed import PASSWORD

GROUNDS = (
    ("aine", "We have 3 kg of spent coffee grounds to give away"),
    ("corner", "We have 4 kg of spent coffee grounds from the espresso bar to give away"),
    ("roastery", "We have 6 kg of spent coffee grounds from the cupping room to give away"),
)
GROWER = "Frank's Mushrooms"
GROUNDS_AS = {
    "title": "Spent coffee grounds",
    "category": "horticulture_organic",
    "condition": "By-product",
    "price_cents": 0,
}
CHAIRS = 6
CHAIRS_EACH = 2000
CHAIRS_LIMIT = 1900
PASTRIES = Path(__file__).resolve().parents[2] / "frontend/public/seed/ph-croissants.jpg"


class Owners:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client
        self.tokens: dict[str, str] = {}

    def call(
        self, who: str, method: str, path: str, body: dict | None = None, files: dict | None = None
    ) -> dict:
        if who not in self.tokens:
            email = f"{who}@greenloop.example"
            r = self.client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
            r.raise_for_status()
            self.tokens[who] = r.json()["token"]
        headers = {"Authorization": f"Bearer {self.tokens[who]}"}
        r = self.client.request(method, path, json=body, files=files, headers=headers)
        if r.is_error:
            raise SystemExit(f"{who} {method} {path} answered {r.status_code}: {r.text[:300]}")
        return r.json()

    def rules(self, who: str, **changes) -> None:
        self.call(who, "PUT", "/api/rules", self.call(who, "GET", "/api/rules") | changes)

    def offer(self, who: str, words: str, **changes) -> list[dict]:
        said = self.call(who, "POST", "/api/say", {"text": words})
        if said["kind"] != "listing":
            raise SystemExit(f'{who} said "{words}" and it was read as a request')
        draft = said["drafts"][0]
        self.call(who, "PATCH", f"/api/listings/{draft['id']}", changes)
        return self.call(who, "POST", f"/api/listings/{draft['id']}/publish")["deals"]

    def ask(self, who: str, words: str, **changes) -> dict:
        said = self.call(who, "POST", "/api/say", {"text": words})
        if said["kind"] != "request":
            raise SystemExit(f'{who} said "{words}" and it was read as a listing')
        return self.call(who, "POST", "/api/wants", said["request"] | changes)


def evening(now: datetime) -> tuple[datetime, datetime]:
    start = now.astimezone(DUBLIN).replace(hour=17, minute=0, second=0, microsecond=0)
    if start < now:
        start += timedelta(days=1)
    return start, start + timedelta(hours=1)


def build(client: httpx.Client, reset_key: str = "", now: datetime | None = None) -> list[str]:
    owners, done = Owners(client), []
    if reset_key:
        client.post("/api/demo/reset", headers={"X-Reset-Key": reset_key}).raise_for_status()
        done.append("The demo data is back to the start.")
    for who, words in GROUNDS:
        owners.rules(who, auto_approve_free=True)
        deals = owners.offer(who, words, **GROUNDS_AS)
        given = [deal for deal in deals if deal["other"]["name"] == GROWER]
        if not given:
            seen = [(deal["other"]["name"], deal["status"]) for deal in deals] or "no talks"
            raise SystemExit(f"{who}'s grounds found no agreement with {GROWER}: {seen}")
        done.append(f"{given[0]['listing']['title']} from {who} to {GROWER}, {given[0]['status']}.")

    owners.rules("aine", floor_percent=90)
    owners.rules("deli", monthly_budget_cents=50_000)
    owners.offer(
        "aine",
        f"{CHAIRS} café chairs from the old terrace",
        title="Café chairs",
        quantity=CHAIRS,
        price_cents=CHAIRS_EACH,
    )
    want = owners.ask(
        "deli",
        f"We need {CHAIRS} café chairs for the terrace, up to €{CHAIRS_LIMIT // 100} each.",
        quantity=CHAIRS,
        max_price_cents=CHAIRS_LIMIT,
    )
    if not want.get("deal_id"):
        raise SystemExit("The deli's agent found no agreement for the chairs")
    owners.call("deli", "POST", f"/api/deals/{want['deal_id']}/approve")
    deal = owners.call("aine", "GET", f"/api/deals/{want['deal_id']}")
    blocked = any(event["kind"] == "blocked" for event in deal["events"])
    done.append(
        f"Chairs agreed at €{deal['price_cents'] / 100:.2f} for {deal['quantity']}, approved "
        f"by the deli and waiting on Áine. A move was blocked: {'yes' if blocked else 'no'}."
    )

    start, end = evening(now or datetime.now(DUBLIN))
    bag = owners.call(
        "aine",
        "POST",
        "/api/bags",
        {
            "title": "Evening bag",
            "price_cents": 400,
            "worth_cents": 1200,
            "quantity": 4,
            "collect_from": start.isoformat(),
            "collect_to": end.isoformat(),
        },
    )
    photo = {"photo": ("pastries.jpg", PASTRIES.read_bytes(), "image/jpeg")}
    owners.call("aine", "POST", f"/api/bags/{bag['id']}/photo", files=photo)
    done.append(f"Áine has four evening bags at €4, collected {start:%A %H:%M} to {end:%H:%M}.")
    return done


# See also: https://docs.python.org/3/library/argparse.html
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    args = parser.parse_args(argv)
    with httpx.Client(base_url=args.url, timeout=300) as client:
        for line in build(client, os.environ.get("RESET_KEY", "")):
            print(line)


if __name__ == "__main__":
    main()
