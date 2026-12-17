from app import ai
from app.config import settings
from scripts import compare_models

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def photos(tmp_path):
    folder = tmp_path / "photos"
    (folder / "seed").mkdir(parents=True)
    (folder / "shelf.jpg").write_bytes(JPEG)
    (folder / "seed" / "cups.png").write_bytes(JPEG)
    (folder / "favicon.svg").write_text("<svg/>")
    return folder


def lines(text):
    return [line.strip("| ").split(" | ") for line in text.splitlines()[2:]]


def test_only_photos_with_the_asked_name_are_read(tmp_path):
    folder = photos(tmp_path)
    assert [p.name for p in compare_models.photos_in(folder)] == ["cups.png", "shelf.jpg"]
    assert [p.name for p in compare_models.photos_in(folder, "sh*")] == ["shelf.jpg"]


def test_a_dry_run_reads_every_photo_and_sentence_and_counts_the_blocks(tmp_path):
    out = tmp_path / "table.md"
    text = compare_models.main(["--dry-run", "--photos", str(photos(tmp_path)), "--out", str(out)])
    assert out.read_text() == text
    rows = {row[1]: row for row in lines(text)}
    assert rows["photo"][:3] == ["simulated", "photo", "2/2"]
    assert rows["sentence"][2] == f"{len(compare_models.SENTENCES)}/5"
    parsed, total = rows["move"][2].split("/")
    assert parsed == total and int(rows["move"][6]) >= 1
    assert rows["move"][5] == "4/5"
    assert rows["move, careless seller"][5:] == rows["move"][5:]


def test_a_model_that_never_answers_parses_nothing_and_settings_are_put_back(tmp_path, monkeypatch):
    asked = []

    def broken(prompt, schema, image):
        asked.append(settings.ai_mode)
        raise TimeoutError

    monkeypatch.setattr(ai, "providers", lambda order: [(order, broken)])
    monkeypatch.setattr(settings, "gemini_api_key", "key")
    text = compare_models.main(
        [
            "--models",
            "gemini",
            "--photos",
            str(photos(tmp_path)),
            "--out",
            str(tmp_path / "table.md"),
        ]
    )
    rows = {row[1]: row for row in lines(text)}
    assert [rows[task][2] for task in ("photo", "sentence")] == ["0/2", "0/5"]
    assert rows["move"][2] == f"0/{len(compare_models.TALKS)}" and rows["move"][5:] == ["0/5", "0"]
    assert rows["photo"][0] == "gemini-3.8-flash" and set(asked) == {"live"}
    assert (settings.ai_mode, settings.ai_read_order) == ("simulated", "azure,gemini")
