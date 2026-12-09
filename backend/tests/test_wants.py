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


def test_delete_own_want(client, signup, want):
    candles = signup("Liberties Candle Co", "The Liberties")
    item = want(candles, JARS)
    assert client.delete(f"/api/wants/{item['id']}", headers=candles.h).status_code == 204
    assert client.get("/api/wants", headers=candles.h).json() == []


def test_cannot_delete_another_business_want(client, signup, want):
    item = want(signup("Liberties Candle Co", "The Liberties"), JARS)
    response = client.delete(f"/api/wants/{item['id']}", headers=signup().h)
    assert response.status_code == 403


def test_deleting_a_missing_want_is_not_found(client, signup):
    assert client.delete("/api/wants/nope", headers=signup().h).status_code == 404
