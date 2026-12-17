from datetime import datetime

from app.ai import DUBLIN
from app.seed import PASSWORD, seed
from scripts import morning


def signed_in(client, who: str) -> dict:
    email = f"{who}@greenloop.example"
    token = client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).json()[
        "token"
    ]
    return {"Authorization": f"Bearer {token}"}


def today_for(client, who: str) -> dict:
    return client.get("/api/today", headers=signed_in(client, who)).json()


def test_a_morning_gives_frank_a_round_and_aine_a_deal_to_approve(client, db):
    seed(db)
    done = morning.build(client)
    frank = today_for(client, "grower")
    rounds = [day for day in frank["collections"] if len(day["collect"]) > 1]
    assert [len(day["collect"]) for day in rounds] == [3]
    aine = today_for(client, "aine")
    waiting = [card for card in aine["needs_you"] if card["listing"]["title"] == "Café chairs"]
    assert [(card["status"], card["next"]) for card in waiting] == [("agreed", "approve")]
    bags = client.get("/api/bags", headers=signed_in(client, "aine")).json()
    [tonight] = [bag for bag in bags if bag["status"] == "open"]
    assert tonight["photo_url"].startswith("/api/photos/")
    assert len(done) == 5


def test_evening_bags_go_to_tomorrow_once_today_has_passed():
    late = datetime(2026, 12, 13, 19, 30, tzinfo=DUBLIN)
    start, end = morning.evening(late)
    assert (start.day, start.hour, end.hour) == (14, 17, 18)
    early = datetime(2026, 12, 13, 9, 45, tzinfo=DUBLIN)
    assert morning.evening(early)[0].day == 13
