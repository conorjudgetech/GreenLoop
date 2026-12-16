from datetime import UTC, datetime

from app import ai


def test_shelf_photo_gives_the_three_concept_items():
    items = ai.simulated_draft("shelf.jpg", "")
    assert [(i.title, i.quantity) for i in items] == [
        ("Keep cups", 12),
        ("Serving boards", 2),
        ("Glass jars", 30),
    ]


def test_demo_photo_name_also_gives_the_three_items():
    assert len(ai.simulated_draft("greenloop-demo-photo.png", "")) == 3


def test_text_with_several_items_gives_one_draft_each():
    items = ai.simulated_draft("", "12 keep cups and 5 kg coffee grounds")
    assert [(i.category, i.unit, i.weight_kg) for i in items] == [
        ("packaging_containers", "pieces", 2.4),
        ("horticulture_organic", "kg", 5),
    ]


def test_cardboard_is_not_mistaken_for_serving_boards():
    assert ai.simulated_draft("", "40 cardboard boxes")[0].title == "Cardboard boxes"


def test_number_words_and_unknown_items_are_understood():
    items = ai.simulated_draft("", "two chairs; three garden gnomes")
    assert (items[0].title, items[0].quantity) == ("Chairs", 2)
    assert (items[1].title, items[1].category, items[1].quantity) == ("Garden gnomes", "other", 3)


def test_a_photo_name_describes_the_item_when_no_text_is_given():
    assert ai.simulated_draft("old-chairs_2024.jpg", "")[0].title == "Chairs"


def test_match_needs_shared_words():
    wants = [("w1", "glass jars or cups for candle making"), ("w2", "spent coffee grounds")]
    fits = ai.match("Keep cups. Reusable keep cups.", wants)
    assert [f.want_id for f in fits] == ["w1"] and fits[0].reason.startswith("Wants")


def test_round_50_rounds_half_up():
    assert [ai.round_50(x) for x in (0, 24, 25, 450, 495, 5400.0)] == [0, 0, 50, 450, 500, 5400]


def test_next_pickup_is_thursday_at_four_in_dublin_at_least_a_day_away():
    now = datetime(2026, 12, 3, 10, tzinfo=UTC)
    pickup = ai.next_pickup(now)
    local = pickup.astimezone(ai.DUBLIN)
    assert (local.weekday(), local.hour) == (3, 16) and (pickup - now).days >= 1
