JARS = "glass jars or cups for candle making, 200 to 300 ml"


def test_add_and_list_own_wants(client, signup, want):
    candles = signup("Liberties Candle Co", "The Liberties")
    want(candles, JARS)
    want(signup("Someone Else", "Smithfield"), "chairs", "furniture_equipment")
    wants = client.get("/api/wants", headers=candles.h).json()
    assert [(w["text"], w["max_price_cents"]) for w in wants] == [(JARS, 500)]


def test_add_want_checks_its_fields(client, signup):
    candles = signup("Liberties Candle Co", "The Liberties")
    bad = {"text": "jars", "category": "toys", "max_price_cents": 0}
    assert client.post("/api/wants", json=bad, headers=candles.h).status_code == 422
    bad = {"text": "jars", "category": "other", "max_price_cents": -1}
    assert client.post("/api/wants", json=bad, headers=candles.h).status_code == 422
