from app import ai


def test_a_sentence_gives_one_item_for_each_thing_in_it():
    items = ai.simulated_draft("12 keep cups, about 30 glass jars and 4 garden gnomes")
    assert [(i.title, i.quantity) for i in items] == [
        ("Keep cups", 12),
        ("Glass jars", 30),
        ("Garden gnomes", 4),
    ]


def test_a_thing_with_no_number_counts_as_one():
    items = ai.simulated_draft("garden gnome and")
    assert [(i.title, i.quantity, i.weight_kg) for i in items] == [("Garden gnome", 1, 0.5)]


def test_at_most_ten_items_are_read():
    assert len(ai.simulated_draft(", ".join(f"{n} gnomes" for n in range(1, 13)))) == 10
