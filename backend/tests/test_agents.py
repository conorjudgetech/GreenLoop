def test_rules_start_with_the_defaults(client, signup):
    rules = client.get("/api/rules", headers=signup().h).json()
    assert rules == {
        "agent_on": False,
        "floor_percent": 90,
        "monthly_budget_cents": 0,
        "max_distance_km": 5,
        "charities_first_for_food": True,
    }


def test_rules_can_be_changed_within_limits(client, signup):
    aine = signup(max_distance_km=2)
    rules = client.get("/api/rules", headers=aine.h).json()
    assert rules["max_distance_km"] == 2
    response = client.put("/api/rules", json={**rules, "max_distance_km": 80}, headers=aine.h)
    assert response.status_code == 422


def test_the_floor_stays_between_half_and_the_full_price(client, signup):
    aine = signup(agent_on=True, floor_percent=80)
    rules = client.get("/api/rules", headers=aine.h).json()
    assert (rules["agent_on"], rules["floor_percent"]) == (True, 80)
    response = client.put("/api/rules", json={**rules, "floor_percent": 40}, headers=aine.h)
    assert response.status_code == 422
