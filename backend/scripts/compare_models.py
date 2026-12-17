import argparse
import mimetypes
import statistics
import time
from pathlib import Path
from types import SimpleNamespace as NS

from app import ai
from app.agents import Talk, negotiate
from app.config import model_names, settings

PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
SENTENCES = [
    "12 keep cups and about 30 glass jars",
    "6 broken pallets, the timber is dry",
    "2 serving boards (seconds), oak and ash offcuts",
    "10 kg spent coffee grounds from this morning",
    "8 croissants and 4 sourdough loaves",
]
TALKS = [
    {"price": 500, "floor": 90, "max_each": 500, "budget": 6000, "available": 12},
    {"price": 500, "floor": 90, "max_each": 500, "budget": 5000, "available": 12},
    {"price": 300, "floor": 100, "max_each": 300, "budget": 5000, "available": 6},
    {"price": 1000, "floor": 80, "max_each": 900, "budget": 20000, "available": 2, "wanted": 1},
    {
        "price": 0,
        "floor": 90,
        "max_each": 0,
        "budget": 0,
        "available": 8,
        "category": "food_beverage",
        "buyer_kind": "charity",
    },
]


def scripted_talk(
    price,
    floor,
    max_each,
    budget,
    available,
    wanted=None,
    category="packaging_containers",
    buyer_kind="business",
):
    common = {
        "auto_approve_donations": False,
        "auto_approve_free": False,
        "auto_approve_sales": False,
    }
    seller = NS(name="Áine's Café", rules=NS(floor_percent=floor, max_distance_km=5, **common))
    buyer = NS(
        name="Liberties Candle Co",
        kind=buyer_kind,
        collect_days="3",
        collect_at="16:00",
        rules=NS(max_distance_km=5, monthly_budget_cents=budget, **common),
    )
    listing = NS(
        price_cents=price,
        category=category,
        seller=seller,
        title="Keep cups",
        unit="pieces",
        quantity=available,
    )
    want = NS(max_price_cents=max_each, quantity=wanted, business=buyer)
    return Talk(listing, want, 1.4, available, budget)


class Timed:
    def __init__(self):
        self.answers = []
        self.failed = 0

    def ask(self, original):
        def wrapped(*args, **kwargs):
            answer, model = original(*args, **kwargs)
            self.failed += answer is None
            return answer, model

        return wrapped

    def call(self, task, *args):
        failed, start = self.failed, time.perf_counter()
        result = task(*args)
        self.answers.append((self.failed == failed, time.perf_counter() - start))
        return result


def row(model: str, task: str, timed: Timed, agreed: str, blocked: str) -> tuple:
    times = [seconds for _, seconds in timed.answers] or [0]
    parsed = sum(ok for ok, _ in timed.answers)
    return (
        model,
        task,
        f"{parsed}/{len(timed.answers)}",
        f"{statistics.median(times):.2f}",
        f"{max(times):.2f}",
        agreed,
        blocked,
    )


def photos_in(folder: Path, named: str = "*") -> list[Path]:
    return sorted(p for p in folder.rglob(named) if p.suffix.lower() in PHOTO_TYPES)


def read_photos(timed: Timed, photos: list[Path]) -> tuple[str, str]:
    for photo in photos:
        kind = mimetypes.guess_type(photo.name)[0] or "image/jpeg"
        timed.call(ai.draft, "", (photo.read_bytes(), kind), photo.name)
    return "", ""


def read_sentences(timed: Timed, photos: list[Path]) -> tuple[str, str]:
    for sentence in SENTENCES:
        timed.call(ai.draft, sentence, None)
    return "", ""


def make_moves(timed: Timed, photos: list[Path]) -> tuple[str, str]:
    agent_move = ai.agent_move
    ai.agent_move = lambda view: timed.call(agent_move, view)
    try:
        outcomes = [negotiate(scripted_talk(**talk)) for talk in TALKS]
    finally:
        ai.agent_move = agent_move
    agreed = sum(result == "agreed" for result, _, _ in outcomes)
    blocked = sum(kind == "blocked" for _, events, _ in outcomes for _, kind, _, _ in events)
    return f"{agreed}/{len(outcomes)}", str(blocked)


def careless_moves(timed: Timed, photos: list[Path]) -> tuple[str, str]:
    saved = (settings.demo_mode, settings.demo_careless_seller)
    settings.demo_mode = settings.demo_careless_seller = True
    try:
        return make_moves(timed, photos)
    finally:
        settings.demo_mode, settings.demo_careless_seller = saved


TASKS = {
    "photo": read_photos,
    "sentence": read_sentences,
    "move": make_moves,
    "move, careless seller": careless_moves,
}


def run_model(model: str, photos: list[Path]) -> list[tuple]:
    rows = []
    for task, run in TASKS.items():
        timed, ask = Timed(), ai.ask
        ai.ask = timed.ask(ask)
        try:
            agreed, blocked = run(timed, photos)
        finally:
            ai.ask = ask
        rows.append(row(model, task, timed, agreed, blocked))
    return rows


def use(name: str) -> str:
    if name == ai.SIMULATED:
        settings.ai_mode = ai.SIMULATED
        return ai.SIMULATED
    settings.ai_mode = "live"
    settings.ai_read_order = settings.ai_move_order = name
    return ai.label(name)


def table(rows: list[tuple]) -> str:
    head = ("Model", "Task", "Parsed", "Median s", "Slowest s", "Agreed", "Blocked")
    lines = [head, ("---",) * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def main(argv: list[str] | None = None) -> str:
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path, default=Path("../frontend/public"))
    parser.add_argument("--named", default="*")
    parser.add_argument("--models", default="azure,gemini")
    parser.add_argument("--out", type=Path, default=Path("model-comparison.md"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    names = [ai.SIMULATED] if args.dry_run else model_names(args.models)
    saved = (settings.ai_mode, settings.ai_read_order, settings.ai_move_order)
    rows = []
    try:
        for name in names:
            rows += run_model(use(name), photos_in(args.photos, args.named))
    finally:
        settings.ai_mode, settings.ai_read_order, settings.ai_move_order = saved
    text = table(rows)
    args.out.write_text(text)
    print(text)
    return text


if __name__ == "__main__":
    main()
