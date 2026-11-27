"""Expected outcomes of a scenario, computed before any model call. Pure.

Same arithmetic as the kit (cross-checked in tests/test_e2e_harness.py against the real
`stats.ratio` and `cards.replay`): official score = scoring items, best attempt per item
(a later attempt with the same or higher number replaces an earlier one); cards only for
failures, at most `new_cap_per_day` a day, severe first; review intervals from the config.
"""
from __future__ import annotations

import datetime as dt

from learner import norm_id, resolve

SEVERITY_ORDER = {"severe": 0, "minor": 1, "notation": 2}


def expected_items(pattern: dict, exercise_ids: list[str], key: dict) -> list[dict]:
    """One expected item event per item of each exercise, in order."""
    out = []
    for ex in exercise_ids:
        for item in key[ex]:
            out.append(resolve(pattern, ex, item, key))
    return out


def ratio(prior: list[dict], new: list[dict], unit: str, sources: tuple = ("exercise",)) -> dict:
    """Official score after `new` items are added to the effective `prior` events.

    `prior` are log events (dicts with type/source/unit/exercise/item/correct/scores/attempt);
    `new` are expected items (exercise, item, correct), logged later than every prior one."""
    best: dict[tuple, dict] = {}
    for e in prior:
        if e.get("type") != "item" or str(e.get("unit")) != str(unit) or e.get("source") not in sources:
            continue
        k = (norm_id(e["exercise"]), norm_id(e["item"]))
        if k not in best or e.get("attempt", 1) >= best[k].get("attempt", 1):
            best[k] = e
    for e in new:
        k = (norm_id(e["exercise"]), norm_id(e["item"]))
        best[k] = {"correct": e["correct"], "scores": True, "attempt": 9}
    correct = total = 0
    for e in best.values():
        if e.get("scores", True) and e.get("correct") is not None:
            total += 1
            correct += 1 if e["correct"] else 0
    return {"correct": correct, "total": total, "value": round(correct / total, 4) if total else None}


def expected_cards(failures: list[dict], cap: int, already_today: int = 0) -> list[dict]:
    """Which failures become cards today: severe first, then in order, up to the daily cap."""
    ordered = sorted(enumerate(failures), key=lambda p: (SEVERITY_ORDER.get(p[1].get("severity", "severe"), 0), p[0]))
    room = max(0, cap - already_today)
    return [f for _, f in ordered[:room]]


def card_due(created: dt.date, results: list[tuple[dt.date, str]], intervals: list[int]) -> dt.date:
    """Next due date of a card after its reviews (fixed intervals, reset to the first on a fail; a
    `conditioned` hit keeps the interval and brings the card back the next day)."""
    stage, due = 0, created + dt.timedelta(days=intervals[0])
    for day, result in results:
        if result == "conditioned":
            due = day + dt.timedelta(days=1)
            continue
        stage = min(stage + 1, len(intervals) - 1) if result == "pass" else 0
        due = day + dt.timedelta(days=intervals[stage])
    return due


def tag_counts(items: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for it in items:
        if not it["correct"] and it.get("expected_tag"):
            counts[it["expected_tag"]] = counts.get(it["expected_tag"], 0) + 1
    return counts


def offset(day: str | dt.date, days: int) -> str:
    base = dt.date.fromisoformat(str(day)[:10]) if not isinstance(day, dt.date) else day
    return str(base + dt.timedelta(days=days))


def compute(scenario: dict, key: dict, prior_events: list[dict], config: dict, unit: str = "01") -> dict:
    """expected.json of a scenario: the items every `answer_exercises` action must produce, the
    final official ratio, the cards and minimum tag counts."""
    patterns = scenario.get("error_patterns") or {}
    srs = config["method"]["srs"]
    items: list[dict] = []
    per_action = []
    for s_index, session in enumerate(scenario.get("sessions") or []):
        for a_index, action in enumerate(session.get("script") or []):
            spec = action.get("answer_exercises")
            if not spec:
                continue
            exercises = [norm_id(x) for x in spec.get("exercises") or []]
            pattern = patterns.get(spec.get("pattern"), {}) if spec.get("pattern") else {}
            expected = expected_items(pattern, exercises, key)
            items += expected
            per_action.append({"session": s_index, "action": a_index, "exercises": exercises, "items": expected})
    failures = [i for i in items if not i["correct"]]
    final = ratio(prior_events, items, unit)
    # Open answers carry the errors the scenario asked the model learner to make; a card for each
    # of them is legitimate but not countable in advance, so they widen the range, within the cap.
    open_errors = sum(int((a.get("open_answer") or {}).get("errors", 0))
                      for s in scenario.get("sessions") or [] for a in s.get("script") or [])
    closed_cards = len(expected_cards(failures, srs["new_cap_per_day"]))
    return {
        "unit": unit,
        "items": items,
        "actions": per_action,
        "ratio": final,
        "prior_ratio": ratio(prior_events, [], unit),
        "cards": {"failures": len(failures), "expected": closed_cards,
                  "max": min(srs["new_cap_per_day"], closed_cards + open_errors),
                  "cap": srs["new_cap_per_day"]},
        "tag_min": tag_counts(items),
    }
