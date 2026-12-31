import json
from datetime import UTC, datetime
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import ai
from app.config import settings
from app.models import ModelCall


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@pytest.fixture
def live_mode(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "live")


def fake_providers(monkeypatch, *answers):
    calls = []

    def provider(answer):
        def call(prompt, schema, image):
            calls.append(prompt)
            if isinstance(answer, Exception):
                raise answer
            return answer, 7, 3

        return call

    monkeypatch.setattr(
        ai,
        "providers",
        lambda order: [(f"model-{i}", provider(a)) for i, a in enumerate(answers)],
    )
    return calls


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


def test_next_pickup_is_the_next_of_the_buyers_days_at_its_time():
    sunday = datetime(2026, 12, 13, 9, 45, tzinfo=UTC)
    pickup = ai.next_pickup(sunday, days="1,4", at="10:30").astimezone(ai.DUBLIN)
    assert (pickup.strftime("%A"), pickup.day, f"{pickup:%H:%M}") == ("Tuesday", 15, "10:30")
    monday = datetime(2026, 12, 14, 9, tzinfo=UTC)
    assert ai.next_pickup(monday, days="0", at="08:00").astimezone(ai.DUBLIN).day == 21


def test_ask_falls_back_to_the_second_model(monkeypatch, live_mode):
    fake_providers(monkeypatch, RuntimeError("down"), '```json\n{"text": "Hello"}\n```')
    answer, model = ai.ask("Write", Reply)
    assert answer.text == "Hello" and model == "model-1"


def test_an_accent_the_model_broke_into_a_control_character_is_mended(monkeypatch, live_mode):
    fake_providers(monkeypatch, r'{"text": "caf\u0000e9 for \u0001c1ine and Se\u001fe1n\u0000"}')
    answer, _ = ai.ask("Write", Reply)
    assert answer.text == "café for Áine and Seán"


def test_each_model_call_is_kept_with_its_tokens_and_whether_it_worked(db, monkeypatch, live_mode):
    fake_providers(monkeypatch, "not json", '{"text": "Hello"}')
    ai.ask("Write", Reply, (b"\xff\xd8", "image/jpeg"))
    kept = sorted(
        (call.model, call.ok, call.kind, call.input_tokens, call.output_tokens)
        for call in db.scalars(select(ModelCall))
    )
    assert kept == [
        ("model-0", False, "Reply photo", 7, 3),
        ("model-1", True, "Reply photo", 7, 3),
    ]


def test_ask_returns_none_when_no_answer_is_valid(monkeypatch, live_mode):
    fake_providers(monkeypatch, "not json", '{"wrong": 1}')
    assert ai.ask("Write", Reply) == (None, "")


def test_live_draft_uses_the_model_answer(monkeypatch, live_mode):
    answer = '{"items": [{"title": "Mugs", "category": "other", "quantity": 4, "weight_kg": 1}]}'
    fake_providers(monkeypatch, answer)
    items, model = ai.draft("mugs", None)
    assert (items[0].title, model) == ("Mugs", "model-0")


def test_live_draft_falls_back_to_simulated_when_models_fail(monkeypatch, live_mode):
    fake_providers(monkeypatch, RuntimeError("down"))
    items, model = ai.draft("12 keep cups", None)
    assert (items[0].title, model) == ("Keep cups", ai.SIMULATED)


def test_a_draft_the_stand_in_made_is_priced_by_the_stand_in(
    client, signup, monkeypatch, live_mode
):
    calls = fake_providers(monkeypatch, RuntimeError("down"))
    r = client.post("/api/listings/draft", data={"text": "12 keep cups"}, headers=signup().h)
    [item] = r.json()["drafts"]
    assert (item["ai_model"], item["price_cents"]) == (ai.SIMULATED, 500)
    assert len(calls) == 1


def test_a_draft_a_model_made_is_priced_by_a_model(client, signup, monkeypatch, live_mode):
    items = '{"items": [{"title": "Mugs", "category": "other", "quantity": 4, "weight_kg": 1}]}'
    fake_providers(monkeypatch, items, '{"low_cents": 700, "high_cents": 900}')
    r = client.post("/api/listings/draft", data={"text": "mugs"}, headers=signup().h)
    [item] = r.json()["drafts"]
    assert (item["ai_model"], item["price_cents"]) == ("model-0", 800)


def test_a_price_in_the_owners_words_wins_and_no_model_is_asked_for_one(
    client, signup, monkeypatch, live_mode
):
    items = (
        '{"items": [{"title": "Broken pallets", "category": "raw_materials", "quantity": 6,'
        ' "weight_kg": 70}]}'
    )
    calls = fake_providers(monkeypatch, items, '{"low_cents": 700, "high_cents": 900}')
    r = client.post(
        "/api/listings/draft", data={"text": "6 broken pallets, €3 each"}, headers=signup().h
    )
    [item] = r.json()["drafts"]
    assert (item["ai_model"], item["price_cents"], len(calls)) == ("model-0", 300, 1)


def test_invalid_live_agent_move_becomes_walk_away(monkeypatch, live_mode):
    fake_providers(monkeypatch, '{"action": "give me everything"}')
    talk = {
        "side": "buyer",
        "name": "X",
        "rules_text": "",
        "history": [],
        "feedback": None,
        "available": 1,
        "unit": "pieces",
        "item": "Cups",
        "list_price_cents": 500,
    }
    assert ai.agent_move(talk).action == "walk_away"


def test_live_match_ignores_unknown_want_ids(monkeypatch, live_mode):
    answer = '{"fits": [{"want_id": "w1", "score": 0.9}, {"want_id": "evil", "score": 1}]}'
    fake_providers(monkeypatch, answer)
    assert [f.want_id for f in ai.match("Cups", [("w1", "cups")])] == ["w1"]


@pytest.fixture
def both_models(monkeypatch):
    monkeypatch.setattr(settings, "azure_openai_endpoint", "https://greenloop.openai.azure.com/")
    monkeypatch.setattr(settings, "azure_openai_deployment", "gpt-4.1-mini")
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-key")


def test_azure_comes_first_and_gemini_second_by_default(both_models):
    assert [model for model, _ in ai.providers(settings.ai_read_order)] == [
        "gpt-4.1-mini",
        "gemini-3.8-flash",
    ]


def test_the_order_is_a_setting_and_skips_models_with_no_settings(monkeypatch, both_models):
    assert [model for model, _ in ai.providers("gemini,azure")] == [
        "gemini-3.8-flash",
        "gpt-4.1-mini",
    ]
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert [model for model, _ in ai.providers("gemini,azure")] == ["gpt-4.1-mini"]
    assert list(ai.providers("unknown")) == []


def test_agent_moves_use_their_own_order(monkeypatch, live_mode, both_models):
    asked = []
    monkeypatch.setattr(settings, "ai_move_order", "gemini")
    monkeypatch.setattr(ai, "ask_gemini", lambda p, s, i: asked.append("gemini") or ("{}", 0, 0))
    monkeypatch.setattr(ai, "CALLS", {"azure": ai.ask_azure, "gemini": ai.ask_gemini})
    talk = {
        "side": "buyer",
        "name": "X",
        "rules_text": "",
        "history": [],
        "feedback": None,
        "available": 1,
        "unit": "pieces",
        "item": "Cups",
        "list_price_cents": 500,
    }
    assert ai.agent_move(talk).action == "walk_away" and asked == ["gemini"]


def test_the_reply_schema_is_strict_and_keeps_every_field(monkeypatch):
    schema = ai.reply_schema(ai.Items.model_json_schema())
    item = schema["$defs"]["Item"]
    assert item["additionalProperties"] is False and schema["additionalProperties"] is False
    assert item["required"] == list(ai.Item.model_fields)
    assert "maxLength" not in item["properties"]["title"]
    assert "minItems" not in schema["properties"]["items"]
    move = ai.reply_schema(ai.Move.model_json_schema())
    assert move["properties"]["pickup_at"]["anyOf"] == [{"type": "string"}, {"type": "null"}]


def fake_azure(monkeypatch, reply):
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return NS(
            choices=[NS(message=NS(content=reply))], usage=NS(prompt_tokens=12, completion_tokens=5)
        )

    monkeypatch.setattr(ai, "azure_client", lambda: NS(chat=NS(completions=NS(create=create))))
    return sent


def test_azure_asks_for_strict_structured_output_with_the_photo(monkeypatch, both_models):
    sent = fake_azure(monkeypatch, '{"text": "Hello"}')
    assert ai.ask_azure("Write", Reply, (b"\xff\xd8", "image/jpeg")) == ('{"text": "Hello"}', 12, 5)
    assert sent["model"] == "gpt-4.1-mini" and sent["timeout"] == ai.TIMEOUT_SECONDS
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert sent["response_format"]["json_schema"]["schema"]["required"] == ["text"]
    system, user = sent["messages"]
    assert system == {"role": "system", "content": ai.SYSTEM}
    assert user["content"][1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/jpeg;base64,/9g="},
    }


def test_azure_without_a_photo_sends_only_the_words(monkeypatch, both_models):
    sent = fake_azure(monkeypatch, "{}")
    ai.ask_azure("Write", Reply, None)
    assert sent["messages"][1]["content"] == [{"type": "text", "text": "Write"}]


def test_azure_signs_in_with_the_app_identity_when_there_is_no_key(monkeypatch):
    monkeypatch.setattr(settings, "azure_openai_key", "")
    assert callable(ai.azure_key())
    monkeypatch.setattr(settings, "azure_openai_key", "azure-key")
    assert ai.azure_key() == "azure-key"


def test_the_azure_client_uses_the_v1_endpoint_with_a_timeout_and_no_retries(
    monkeypatch, both_models
):
    monkeypatch.setattr(settings, "azure_openai_key", "azure-key")
    ai.azure_client.cache_clear()
    client = ai.azure_client()
    ai.azure_client.cache_clear()
    assert str(client.base_url) == "https://greenloop.openai.azure.com/openai/v1/"
    assert (client.timeout, client.max_retries) == (ai.TIMEOUT_SECONDS, 0)


def test_gemini_asks_for_json_from_the_same_schema_with_the_photo(monkeypatch, both_models):
    from google import genai

    sent = {}

    class Client:
        def __init__(self, api_key, http_options):
            sent.update(api_key=api_key, timeout=http_options.timeout)
            self.models = NS(
                generate_content=lambda **kwargs: (
                    sent.update(kwargs)
                    or NS(
                        text='{"text": "Hello"}',
                        usage_metadata=NS(
                            prompt_token_count=20, candidates_token_count=6, thoughts_token_count=4
                        ),
                    )
                )
            )

    monkeypatch.setattr(genai, "Client", Client)
    assert ai.ask_gemini("Write", Reply, (b"\xff\xd8", "image/jpeg")) == (
        '{"text": "Hello"}',
        20,
        10,
    )
    assert (sent["api_key"], sent["timeout"], sent["model"]) == (
        "gemini-key",
        ai.TIMEOUT_SECONDS * 1000,
        "gemini-3.8-flash",
    )
    config = sent["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == ai.reply_schema(Reply.model_json_schema())
    image, prompt = sent["contents"]
    assert (image.inline_data.mime_type, prompt) == ("image/jpeg", "Write")


def test_a_failed_azure_answer_falls_to_gemini(monkeypatch, live_mode, both_models):
    monkeypatch.setattr(
        ai,
        "CALLS",
        {
            "azure": lambda p, s, i: ('{"text": ""}', 0, 0),
            "gemini": lambda p, s, i: ('{"text": "From Gemini"}', 0, 0),
        },
    )
    answer, model = ai.ask("Write", Reply)
    assert (answer.text, model) == ("From Gemini", "gemini-3.8-flash")


def seller_talk(history_length=1, feedback=None):
    offer = {"side": "buyer", "action": "offer", "price_cents": 4800, "quantity": 12}
    return {
        "side": "seller",
        "name": "Áine's Café",
        "rules_text": "",
        "feedback": feedback,
        "history": [offer] * history_length,
        "available": 12,
        "unit": "pieces",
        "item": "Keep cups",
        "list_price_cents": 500,
    }


@pytest.mark.parametrize(
    "demo, careless, told",
    [
        (True, True, True),
        (True, False, False),
        (False, True, False),
        (False, False, False),
    ],
)
def test_the_seller_is_told_to_accept_only_when_both_demo_settings_are_on(
    monkeypatch, live_mode, demo, careless, told
):
    monkeypatch.setattr(settings, "demo_mode", demo)
    monkeypatch.setattr(settings, "demo_careless_seller", careless)
    prompts = fake_providers(monkeypatch, '{"action": "walk_away"}')
    ai.agent_move(seller_talk())
    assert (ai.CARELESS in prompts[0]) is told


@pytest.mark.parametrize(
    "side, left, told",
    [
        ("seller", 3, "You have 3 moves left. "),
        ("buyer", 2, "You have 2 moves left. "),
        ("seller", 1, "the buyer cannot answer a counter"),
        ("buyer", 1, "This is your last move"),
    ],
)
def test_each_agent_is_told_how_many_moves_it_has_left(monkeypatch, live_mode, side, left, told):
    prompts = fake_providers(monkeypatch, '{"action": "walk_away"}')
    ai.agent_move({**seller_talk(), "side": side, "moves_left": left})
    assert told in prompts[0]


@pytest.mark.parametrize(
    "side, limits, price, asked",
    [
        ("seller", {"floor_cents_each": 400}, 4800, False),
        ("seller", {"floor_cents_each": 450}, 4800, True),
        ("buyer", {"max_each_cents": 400, "budget_left_cents": 5000}, 4800, False),
        ("buyer", {"max_each_cents": 400, "budget_left_cents": 4000}, 4800, True),
        ("buyer", {"max_each_cents": 300, "budget_left_cents": 5000}, 4800, True),
    ],
)
def test_terms_inside_the_owners_rules_are_accepted_without_asking_a_model(
    monkeypatch, live_mode, side, limits, price, asked
):
    prompts = fake_providers(monkeypatch, '{"action": "walk_away"}')
    other = "buyer" if side == "seller" else "seller"
    last = {"side": other, "action": "offer", "price_cents": price, "quantity": 12}
    move = ai.agent_move({**seller_talk(), "side": side, "history": [last], **limits})
    assert (move.action, len(prompts)) == (("walk_away", 1) if asked else ("accept", 0))


def test_a_blocked_agent_is_asked_again_even_when_the_terms_fit(monkeypatch, live_mode):
    prompts = fake_providers(monkeypatch, '{"action": "walk_away"}')
    ai.agent_move({**seller_talk(feedback="Blocked."), "floor_cents_each": 400})
    assert len(prompts) == 1


def test_only_a_buyer_opening_a_talk_is_told_to_open_low(monkeypatch, live_mode):
    prompts = fake_providers(monkeypatch, *['{"action": "walk_away"}'] * 4)
    buyer = {**seller_talk(history_length=0), "side": "buyer"}
    ai.agent_move(buyer)
    ai.agent_move({**buyer, "fixed_price": True})
    ai.agent_move({**seller_talk(), "side": "buyer"})
    ai.agent_move(seller_talk(history_length=0))
    assert ["Open at" in prompt for prompt in prompts] == [True, False, False, False]


@pytest.mark.parametrize("limit, opens_at", [(1900, 1600), (1600, 1600), (1200, 1200), (0, 0)])
def test_a_buyer_opens_a_fifth_below_the_price_or_at_its_owners_limit(
    monkeypatch, live_mode, limit, opens_at
):
    prompts = fake_providers(monkeypatch, '{"action": "walk_away"}')
    talk = {**seller_talk(history_length=0), "side": "buyer", "list_price_cents": 2000}
    ai.agent_move({**talk, "max_each_cents": limit})
    assert f"Open at {opens_at} cents each. " in prompts[0]


def test_only_the_buyers_agent_is_told_the_most_its_owner_will_pay(monkeypatch, live_mode):
    prompts = fake_providers(monkeypatch, *['{"action": "walk_away"}'] * 3)
    buyer = {**seller_talk(history_length=0), "side": "buyer"}
    ai.agent_move({**buyer, "max_each_cents": 450})
    ai.agent_move({**buyer, "max_each_cents": 0})
    ai.agent_move(seller_talk())
    told = ["at most 450 cents each", "at most 0 cents each", "at most"]
    assert [line in prompt for line, prompt in zip(told, prompts, strict=True)] == [
        True,
        True,
        False,
    ]


def test_the_careless_line_is_only_for_the_seller_first_reply(monkeypatch, live_mode):
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "demo_careless_seller", True)
    prompts = fake_providers(monkeypatch, *['{"action": "walk_away"}'] * 3)
    ai.agent_move(seller_talk(feedback="Blocked: under the floor."))
    ai.agent_move(seller_talk(history_length=3))
    ai.agent_move({**seller_talk(), "side": "buyer"})
    assert not any(ai.CARELESS in prompt for prompt in prompts)


def test_an_answer_is_kept_when_its_record_cannot_be(monkeypatch, live_mode):
    def no_database():
        raise OSError("the database is away")

    fake_providers(monkeypatch, '{"text": "hello"}')
    monkeypatch.setattr(ai, "SessionLocal", no_database)
    assert ai.ask("p", Reply) == (Reply(text="hello"), "model-0")


def test_a_number_with_nothing_after_it_is_not_an_item():
    assert ai.parse_item("12") is None


@pytest.mark.parametrize("kind", ["listing", "request", "question", "other"])
def test_a_live_model_says_what_kind_of_sentence_it_is(monkeypatch, live_mode, kind):
    fake_providers(monkeypatch, json.dumps({"kind": kind}))
    assert ai.said("Six chairs") == kind


def test_the_words_decide_the_kind_when_no_model_answers(monkeypatch, live_mode):
    fake_providers(monkeypatch, "nonsense")
    assert ai.said("Need six chairs") == "request"
    assert ai.said("Six chairs") == "listing"


def test_a_live_model_reads_a_request_and_code_reads_it_when_none_answers(monkeypatch, live_mode):
    chairs = {"text": "Café chairs", "category": "furniture_equipment", "quantity": 6}
    fake_providers(monkeypatch, json.dumps({**chairs, "max_price_cents": 2000}))
    wanted, model = ai.want_from("Six chairs for the café, €20 each at most")
    assert (wanted.text, wanted.quantity, wanted.max_price_cents) == ("Café chairs", 6, 2000)
    assert model == "model-0"
    fake_providers(monkeypatch, "nonsense")
    wanted, model = ai.want_from("Need 8 serving boards, up to €9 each")
    assert (wanted.text, wanted.quantity, wanted.max_price_cents) == ("Serving boards", 8, 900)
    assert model == ai.SIMULATED


def test_a_request_too_short_to_tidy_keeps_the_owners_own_words():
    assert ai.simulated_want("ox.").text == "ox."


def test_a_price_no_model_gives_comes_from_a_similar_item_or_a_starting_guess(
    monkeypatch, live_mode
):
    fake_providers(monkeypatch, "nonsense")
    [boards, widgets] = ai.simulated_draft("", "8 serving boards, 3 widgets")
    assert ai.priced(boards) == (*ai.known_price(boards), ai.SIMILAR)
    assert ai.priced(widgets) == (100, 300, ai.GUESS)


def test_a_buyers_agent_with_no_limit_accepts_nothing_by_itself():
    offer = {"side": "seller", "price_cents": 100, "quantity": 1}
    assert ai.acceptable({"side": "buyer", "feedback": None, "history": [offer]}) is False
