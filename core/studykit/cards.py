"""Spaced repetition of failures only, replayed from the event log.

A card exists because the learner got something wrong (`card` event) and its
schedule is the deterministic replay of its `review` events. There is no card
file to keep in sync: `progress/cards.md` is a generated view.
Why failures only, why full prompts, why fixed intervals: docs/principles.md.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

from .io import StudyError

SEVERITY_ORDER = {"severe": 0, "minor": 1, "notation": 2}


def replay(events: list[dict], srs: dict) -> dict[str, dict]:
    """Card id -> current scheduling state, from effective events in file order."""
    intervals = srs["intervals_days"]
    cards: dict[str, dict] = {}
    for e in events:
        if e.get("type") == "card":
            created = dt.date.fromisoformat(e["t"][:10])
            cards[e["card"]] = {
                "card": e["card"], "prompt": e["prompt"], "answer": e["answer"], "origin": e["origin"],
                "tags": e.get("tags", []), "severity": e.get("severity", "severe"), "unit": e.get("unit"),
                "created": str(created), "stage": 0, "due": str(created + dt.timedelta(days=intervals[0])),
                "passes_at_last": 0, "lapses": 0, "retired": False, "leech": False, "history": [],
            }
        elif e.get("type") == "review" and e.get("card") in cards:
            c = cards[e["card"]]
            if c["retired"]:
                continue
            day = dt.date.fromisoformat(e["t"][:10])
            c["history"].append({"date": str(day), "result": e["result"]})
            if e["result"] == "conditioned":
                # A hit conditioned by a give-away (the answer showed up earlier in the same batch, in
                # a correction or another card) is not a clean pass: no step forward, no pass at the
                # last interval, no lapse; the card simply comes back tomorrow at the same interval.
                c["due"] = str(day + dt.timedelta(days=1))
                continue
            if e["result"] == "pass":
                if c["stage"] >= len(intervals) - 1:
                    c["passes_at_last"] += 1
                    if c["passes_at_last"] >= srs["retire_after_passes_at_last"]:
                        c["retired"], c["due"] = True, None
                        continue
                else:
                    c["stage"] += 1
                    c["passes_at_last"] = 0
            else:
                c["stage"], c["passes_at_last"] = 0, 0
                c["lapses"] += 1
                c["leech"] = c["lapses"] >= srs["leech_lapses"]
            c["due"] = str(day + dt.timedelta(days=intervals[c["stage"]]))
    return cards


def same_answer_key(answer) -> str:
    """Answers compared for "the same answer": Unicode-normalised, case-folded, spaces collapsed,
    surrounding punctuation dropped. Diacritics are kept (they can be the point of a card)."""
    text = unicodedata.normalize("NFKC", str(answer or "")).casefold()
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(" .,;:!?¡¿\"'«»“”‘’()[]")


def reviewed_on(cards: dict[str, dict], day: dt.date) -> list[dict]:
    """Cards with at least one review on that day."""
    return [c for c in cards.values() if any(h["date"] == str(day) for h in c["history"])]


def due(cards: dict[str, dict], today: dt.date, cap: int) -> dict:
    """Today's batch, most overdue first (ties by id), within the daily review cap.

    - The cap counts the reviews already done today (a second session the same day gets only
      what is left of it); what does not fit is `overflow`, first in line tomorrow.
    - A card whose answer equals the answer of another card in today's batch, or of a card
      already reviewed today, is `deferred` to tomorrow: answering the first would give the
      second away. It is the more overdue one tomorrow, so it comes first then.
    """
    pending = sorted((c for c in cards.values() if not c["retired"] and c["due"] <= str(today)),
                     key=lambda c: (c["due"], c["card"]))
    done_today = sum(1 for c in cards.values() for h in c["history"] if h["date"] == str(today))
    room = max(0, cap - done_today)
    taken = {same_answer_key(c["answer"]) for c in reviewed_on(cards, today)}
    batch, overflow, deferred = [], [], []
    for c in pending:
        key = same_answer_key(c["answer"])
        if key in taken:
            deferred.append(c)
        elif len(batch) < room:
            batch.append(c)
            taken.add(key)
        else:
            overflow.append(c)
    return {"today": batch, "overflow": overflow, "deferred": deferred, "cap": cap,
            "reviewed_today": done_today}


def created_on(events: list[dict], day: dt.date) -> int:
    return sum(1 for e in events if e.get("type") == "card" and e["t"][:10] == str(day))


def select_new(candidates: list[dict], already_today: int, cap: int) -> tuple[list[dict], list[dict]]:
    """Apply the daily creation cap: severe first, then minor, then notation.
    Returns (accepted, skipped). Skipped failures stay in the event log only."""
    if not isinstance(candidates, list):
        raise StudyError("expected a list of card candidates")
    ordered = sorted(enumerate(candidates),
                     key=lambda p: (SEVERITY_ORDER.get(p[1].get("severity", "severe"), 0), p[0]))
    room = max(0, cap - already_today)
    accepted = [c for _, c in ordered[:room]]
    skipped = [c for _, c in ordered[room:]]
    return accepted, skipped
