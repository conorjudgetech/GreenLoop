from datetime import UTC, datetime
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel, Field

from app import ai
from app.config import settings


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


def test_ask_returns_none_when_no_answer_is_valid(monkeypatch, live_mode):
    fake_providers(monkeypatch, "not json", '{"wrong": 1}')
    assert ai.ask("Write", Reply) == (None, "")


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
