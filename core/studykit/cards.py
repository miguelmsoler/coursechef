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
    batch, conflicts = order_batch(batch)
    return {"today": batch, "overflow": overflow, "deferred": deferred, "cap": cap,
            "reviewed_today": done_today, "conflicts": conflicts}


# --------------------------------------------------------------------------- give-aways inside a batch

def plain_words(text: str) -> list[str]:
    """Words compared for give-aways: Unicode NFC, case folded, marks (accents, long marks...)
    dropped, every dash a separator, the rest of the punctuation ignored."""
    text = unicodedata.normalize("NFD", unicodedata.normalize("NFC", str(text or "")))
    kept = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "Mn" or (cat.startswith("P") and cat != "Pd"):
            continue
        kept.append(" " if cat == "Pd" else ch)
    return unicodedata.normalize("NFC", "".join(kept)).casefold().split()


def answer_words(card: dict) -> list[str]:
    """The whole word(s) that fill the gap, compared without case, marks or punctuation. A gap
    inside a word (`xyz___` with answer `abc`) is rebuilt into the full word (`xyzabc`): a bare
    ending would match everywhere."""
    answer = str(card.get("answer") or "")
    filled = [tok.replace("___", answer) for tok in str(card.get("prompt") or "").split() if "___" in tok]
    return plain_words(" ".join(filled) if filled else answer)


def gives_away(a: dict, b: dict) -> bool:
    """True when the visible part of card `a` (its prompt, with any gloss) contains the answer of
    card `b` as a whole word or phrase. Same word only: a related form does not give it away."""
    if a.get("card") == b.get("card"):
        return False
    target = answer_words(b)
    seen = plain_words(str(a.get("prompt") or "").replace("___", " "))
    size = len(target)
    return bool(size) and any(seen[i:i + size] == target for i in range(len(seen) - size + 1))


def order_batch(batch: list[dict]) -> tuple[list[dict], list[dict]]:
    """Reorder today's batch so that no card gives another away. Deterministic; a batch without
    conflicts keeps its order.

    - Mutual (each shows the other's answer): the earlier card goes first in the batch and the
      other last; with several mutual pairs, the first of each pair goes in the first half and the
      other in the second half, each in their base order. Such a pair should be rewritten (one of
      the two cards gets another sentence, with the learner's approval): it is reported.
    - One way (A shows B's answer): B, the given-away card, comes before A, with at least one card
      in between when the batch allows it; otherwise A comes right after B, never before.
    Returns (ordered batch, conflicts as {kind: mutual|one_way, cards: [giver, given away]}).
    """
    n = len(batch)
    gives = {(i, j) for i in range(n) for j in range(n) if i != j and gives_away(batch[i], batch[j])}
    if not gives:
        return list(batch), []
    mutual = sorted({(min(i, j), max(i, j)) for i, j in gives if (j, i) in gives})
    one_way = sorted((i, j) for i, j in gives if (j, i) not in gives)
    firsts: list[int] = []
    seconds: list[int] = []
    for i, j in mutual:
        if i not in firsts + seconds and j not in firsts + seconds:
            firsts.append(i)
            seconds.append(j)
    order = sorted(firsts) + [k for k in range(n) if k not in firsts and k not in seconds] + sorted(seconds)
    before = {(j, i) for i, j in one_way}          # (x, y): x must come before y
    # one-way constraints: a stable topological order, the current position breaking ties
    left, placed = list(order), []
    while left:
        free = [k for k in left if not any((p, k) in before for p in left if p != k)]
        pick = free[0] if free else left[0]        # a cycle of one-way give-aways: keep the order
        placed.append(pick)
        left.remove(pick)
    order = placed
    # at least one card between a given-away card and the one that gives it away, when possible
    for _ in range(n):
        changed = False
        for x, y in sorted(before):
            px, py = order.index(x), order.index(y)
            if py != px + 1:
                continue
            if py + 1 < n and (y, order[py + 1]) not in before:
                order[py], order[py + 1] = order[py + 1], order[py]
                changed = True
            elif px > 0 and (order[px - 1], x) not in before:
                order[px - 1], order[px] = order[px], order[px - 1]
                changed = True
        if not changed:
            break
    conflicts = [{"kind": "mutual", "cards": [batch[i]["card"], batch[j]["card"]]} for i, j in mutual]
    conflicts += [{"kind": "one_way", "cards": [batch[i]["card"], batch[j]["card"]]} for i, j in one_way]
    return [batch[k] for k in order], conflicts


def creation_checks(candidate: dict, active: list[dict]) -> dict:
    """The deterministic points of the card checklist, for a new card against the active ones:
    it must not show another card's answer, its answer must not already be shown by another card,
    and it should not share its answer with another card. Conflicts are reported, not refused:
    the batch order and the same-answer deferral handle them at review time."""
    return {"gives_away": [c["card"] for c in active if gives_away(candidate, c)],
            "given_away_by": [c["card"] for c in active if gives_away(c, candidate)],
            "same_answer_as": [c["card"] for c in active
                               if same_answer_key(c.get("answer")) == same_answer_key(candidate.get("answer"))]}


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
