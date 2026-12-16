from app import signals

SNAPSHOT = {
    "items": [
        {"name": "Scones", "category": "Bakery", "quantity": 5},
        {"name": "Mugs", "category": "Retail", "quantity": 6},
        {"name": "Cups", "category": "Retail", "quantity": 4},
        {"name": "Bread", "category": "Bakery", "quantity": 0},
    ],
    "sold": {"Scones": 30, "Cups": 2},
}


def connect(client, party):
    url = client.post("/api/connections/square/start", headers=party.h).json()["url"]
    return client.get(url, follow_redirects=False)


def sync(client, party):
    return client.post("/api/connections/square/sync", headers=party.h)


def suggestions(client, party):
    return client.get("/api/today", headers=party.h).json()["suggestions"]


def test_perishables_left_at_close_and_slow_sellers_are_noticed():
    assert signals.square_rules(SNAPSHOT, at_close=True) == [
        ("Scones", 5, "left_at_close"),
        ("Mugs", 6, "not_selling"),
    ]


def test_before_closing_only_slow_sellers_are_noticed():
    assert signals.square_rules(SNAPSHOT, at_close=False) == [("Mugs", 6, "not_selling")]


def test_simulated_square_connects_through_the_callback(client, signup):
    aine = signup()
    r = connect(client, aine)
    assert r.status_code == 303 and r.headers["location"].endswith("/settings?square=connected")
    [connection] = client.get("/api/connections", headers=aine.h).json()
    assert connection["provider"] == "square" and "access_token" not in connection


def test_a_forged_state_does_not_connect(client, signup):
    r = client.get("/api/connections/square/callback?code=x&state=forged", follow_redirects=False)
    assert r.headers["location"].endswith("/settings?square=failed")


def test_sync_needs_a_connection(client, signup):
    r = sync(client, signup())
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_connected"


def test_suggestions_belong_to_their_business(client, signup):
    aine = signup()
    connect(client, aine)
    found = sync(client, aine).json()[0]
    other = signup("Ringsend Upholstery", "Ringsend")
    assert client.post(f"/api/signals/{found['id']}/list", headers=other.h).status_code == 403
