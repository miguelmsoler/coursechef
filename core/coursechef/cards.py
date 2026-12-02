"""Spaced repetition of failures only, replayed from the event log.

A card exists because the learner got something wrong (`card` event) and its
schedule is the deterministic replay of its `review` events. There is no card
file to keep in sync: `progress/cards.md` is a generated view.
Why failures only, why full prompts, why fixed intervals: docs/principles.md.

Only the standard library, on purpose. A generated course cannot import from the kit: the
course folder travels between machines and the kit does not, so a course that needs this
logic keeps a copy of this file and pins it by hash. An import from the rest of the kit
would force whoever copies it to edit it, and an edited copy cannot be checked against
anything: it drifts in silence. A test keeps this file importing nothing of ours.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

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


def answer_key(card: dict) -> str:
    """Two cards have "the same answer" when the words that fill their gaps are the same, which is
    not the same as their `answer` fields matching: two cards asking for the same ending both
    store that ending, while the words they complete are different. Comparing the raw field
    deferred one of them to tomorrow for nothing."""
    return " ".join(answer_words(card))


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
    taken = {answer_key(c) for c in reviewed_on(cards, today)}
    batch, overflow, deferred = [], [], []
    for c in pending:
        key = answer_key(c)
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
    """Words compared for give-aways: Unicode NFC, case folded, every dash a separator, the rest
    of the punctuation ignored. **Marks are kept.**

    Dropping them made an accented letter and its bare form the same word, which is only right
    where the card takes the word's identity as known and asks how it is written. Measured on two
    live decks: dropping them removed nothing in a Latin one (6 give-aways either way, because its
    text always carries its long marks) and invented 12 give-aways out of 81 in a Portuguese one,
    where the mark is the word. What the learner types is normalised elsewhere, with their own
    typing equivalences: that is a different operation, on a different text, and does not belong
    here.
    """
    kept = []
    for ch in unicodedata.normalize("NFC", str(text or "")):
        cat = unicodedata.category(ch)
        if cat.startswith("P") and cat != "Pd":
            continue
        kept.append(" " if cat == "Pd" else ch)
    return "".join(kept).casefold().split()


def unmarked(words: list[str]) -> list[str]:
    """The same words with their marks dropped. Not used to compare two cards (see `plain_words`):
    only to tell a card's own hint that it names the answer, where the mark is exactly what the
    card may be asking for."""
    bare = unicodedata.normalize("NFD", " ".join(words))
    return unicodedata.normalize("NFC", "".join(c for c in bare if unicodedata.category(c) != "Mn")).split()


def _holds(seen: list[str], target: list[str]) -> bool:
    """`target` appears in `seen` as a whole word or an unbroken phrase."""
    size = len(target)
    return bool(size) and any(seen[i:i + size] == target for i in range(len(seen) - size + 1))


def answer_parts(card: dict) -> list[list[str]]:
    """What fills each gap, one group of words per gap. A gap inside a word (`xyz___` with answer
    `abc`) is rebuilt into the full word (`xyzabc`): a bare ending would match everywhere.

    With several gaps the answer names one part per gap, separated by commas, in order: two gaps
    and the answer `ae, ae` fill one each. Filling every gap with the whole answer, as this did,
    built words that exist nowhere and compared them against the deck."""
    answer = str(card.get("answer") or "")
    gapped = [tok for tok in str(card.get("prompt") or "").split() if "___" in tok]
    parts = [p.strip() for p in answer.split(",")]
    if len(gapped) == 1:
        filled = [gapped[0].replace("___", answer)]
    elif len(gapped) > 1 and len(parts) == len(gapped):
        filled = [tok.replace("___", part) for tok, part in zip(gapped, parts)]
    else:
        filled = [answer]                # no gap, or an answer that does not say what fills each
    return [words for words in (plain_words(f) for f in filled) if words]


def answer_words(card: dict) -> list[str]:
    """Everything that fills the gaps, in order: one phrase to look for in another card's text."""
    return [word for part in answer_parts(card) for word in part]


def gives_away(a: dict, b: dict) -> bool:
    """True when the visible part of card `a` (its prompt, with any gloss) contains the answer of
    card `b` as a whole word or phrase. Same word only: a related form does not give it away."""
    if a.get("card") == b.get("card"):
        return False
    return _holds(plain_words(str(a.get("prompt") or "").replace("___", " ")), answer_words(b))


def _leaks(order: list[int], gives: set) -> int:
    """How many cards this order reaches after something has shown their answer."""
    place = {k: pos for pos, k in enumerate(order)}
    return sum(1 for i, j in gives if place[i] < place[j])


def order_batch(batch: list[dict]) -> tuple[list[dict], list[dict]]:
    """Order today's batch so that as few cards as possible are taken after something that gives
    their answer away. Deterministic; a batch with no give-away keeps its order.

    Take first what nothing still to come gives away, ties in the base order, and never take a
    card right after the one whose answer it shows: the question would follow the answer with
    nothing in between, and distance between seeing a thing and being asked it is what the whole
    schedule is made of (that part is best effort: it is given up before a leak, and a batch can
    be too tight for it). When every card left is given away by another one left -- a cycle, which
    no order can undo -- take the one the fewest give away, which is where the fewest answers
    leak. The old rules did the opposite on a cycle: they kept the order and let every leak
    through. Measured over 30 simulated days on a live deck, the difference is 24.1 conditioned
    hits a month against 2.6: the order, not the way give-aways are judged, is what was keeping
    cards from ever moving forward.

    Returns (ordered batch, conflicts). `mutual` (each shows the other's answer) is worth
    rewriting, one of the two getting another sentence with the learner's approval, and `one_way`
    says who shows whom. `exposed` names the pairs the order could not undo, the given-away card
    second: a hit on that card is a conditioned hit, and nobody has to remember why.

    `same_answer` names two cards of this batch that answer the same thing. `due` keeps the
    second of them for tomorrow and they never meet here, but a batch put together by hand does
    not go through `due`, and then nothing at all said so: no card shows the other's answer, so
    the give-away graph is empty and the batch looked clean. An order can do nothing about it --
    it is reported, not arranged away.
    """
    n = len(batch)
    gives = {(i, j) for i in range(n) for j in range(n) if i != j and gives_away(batch[i], batch[j])}
    keys = [answer_key(card) for card in batch]
    twins = [{"kind": "same_answer", "cards": [batch[i]["card"], batch[j]["card"]]}
             for i in range(n) for j in range(i + 1, n) if keys[i] and keys[i] == keys[j]]
    if not gives:
        return list(batch), twins
    left, order = list(range(n)), []
    while left:
        # what taking k now would expose: the cards still to come whose answer k shows
        leaks = {k: sum(1 for p in left if (k, p) in gives) for k in left}
        fewest = min(leaks.values())
        tied = [k for k in left if leaks[k] == fewest]            # ties keep the base order
        # ... except that a card is not taken right after the one whose answer it shows: the
        # question would follow the answer with nothing in between. Distance between seeing a
        # thing and being asked it is what the whole schedule is made of; here it costs a swap.
        apart = [k for k in tied if not order or (k, order[-1]) not in gives]
        pick = (apart or tied)[0]
        order.append(pick)
        left.remove(pick)
    # The tie-break above only chooses among the cards free at that instant, so a neutral card
    # that came earlier in the base order is spent before the given-away card is reached and
    # there is nothing left to put in between. One pass back over the result fixes that, and
    # only ever by a swap that leaks no more than the order already did.
    leaking = _leaks(order, gives)
    for _ in range(n):
        moved = False
        for i, j in sorted(gives):
            at_i, at_j = order.index(i), order.index(j)
            if at_i != at_j + 1:                                  # not "asked right after shown"
                continue
            for a, b in ((at_i, at_i + 1), (at_j - 1, at_j)):     # the giver later, or the other earlier
                if not (0 <= a < b < n):
                    continue
                swapped = list(order)
                swapped[a], swapped[b] = swapped[b], swapped[a]
                if _leaks(swapped, gives) <= leaking:
                    order, moved = swapped, True
                    break
            if moved:
                break
        if not moved:
            break
    place = {k: pos for pos, k in enumerate(order)}
    mutual = sorted({(min(i, j), max(i, j)) for i, j in gives if (j, i) in gives})
    one_way = sorted((i, j) for i, j in gives if (j, i) not in gives)
    exposed = sorted((i, j) for i, j in gives if place[i] < place[j])
    conflicts = [{"kind": "mutual", "cards": [batch[i]["card"], batch[j]["card"]]} for i, j in mutual]
    conflicts += [{"kind": "one_way", "cards": [batch[i]["card"], batch[j]["card"]]} for i, j in one_way]
    conflicts += [{"kind": "exposed", "cards": [batch[i]["card"], batch[j]["card"]]} for i, j in exposed]
    return [batch[k] for k in order], conflicts + twins


def creation_checks(candidate: dict, active: list[dict]) -> dict:
    """The deterministic points of the card checklist, for a new card against the active ones:
    it must not show another card's answer, its answer must not already be shown by another card,
    and it should not share its answer with another card. Conflicts are reported, not refused:
    the batch order and the same-answer deferral handle them at review time."""
    return {"gives_away": [c["card"] for c in active if gives_away(candidate, c)],
            "given_away_by": [c["card"] for c in active if gives_away(c, candidate)],
            "same_answer_as": [c["card"] for c in active if answer_key(c) == answer_key(candidate)],
            "hint_shows_answer": hint_shows_answer(candidate)}


CLOSES = {"[": "]", "(": ")"}


def hints(prompt: str) -> str:
    """What the hints of a prompt say, brackets and parentheses alike, nesting included.

    Depth is counted rather than matched by a pattern, which stopped at the first closing mark:
    a hint holding a parenthesis of its own was read up to it and the rest -- where the answer
    may well be -- was dropped without a word. Reading too little is this check's failure mode,
    and it never announces itself."""
    out, depth, opener = [], 0, ""
    for ch in str(prompt or ""):
        if depth == 0 and ch in CLOSES:
            depth, opener = 1, ch
        elif depth:
            if ch == opener:
                depth += 1
            elif ch == CLOSES[opener]:
                depth -= 1
            if depth:
                out.append(ch)
            else:
                out.append(" ")
    return "".join(out)


def hint_shows_answer(card: dict) -> str:
    """Whether the card's own hint supplies its own answer: `"exact"`, `"unmarked"` or `""`.

    Nothing else checks a card against itself (`gives_away` answers False for one card), and a
    hint is the one part of a prompt written freely, so it is where the answer leaks. Brackets
    and parentheses both count, and so does whatever they hold (see `hints`): which one a course
    writes its hints in is a habit, and a check that reads only one of them reports nothing on
    the other and looks exactly like a clean deck. In the sentence itself nothing is read: there
    the word may have to appear.

    Each gap is looked for on its own, not as one unbroken phrase: a hint that names the two
    answers of a two-gap card ("the names Mario and Julia") separates them, and looking for
    "mario julia" together would miss it.

    `"exact"` is always wrong -- the card asks for something it has already shown. `"unmarked"`
    (it shows the word without its marks) is a fact, not a verdict: it makes the card one about
    how the word is written, whatever it meant to ask, because a card cannot ask which word goes
    there while naming the word. Whether that is what it meant to measure is for whoever writes
    the card, at the moment they choose the hint.
    """
    parts = answer_parts(card)
    if not parts:
        return ""
    hint = plain_words(hints(str(card.get("prompt") or "")))
    if all(_holds(hint, part) for part in parts):
        return "exact"
    bare = unmarked(hint)
    return "unmarked" if all(_holds(bare, unmarked(part)) for part in parts) else ""


def created_on(events: list[dict], day: dt.date) -> int:
    return sum(1 for e in events if e.get("type") == "card" and e["t"][:10] == str(day))


def select_new(candidates: list[dict], already_today: int, cap: int) -> tuple[list[dict], list[dict]]:
    """Apply the daily creation cap: severe first, then minor, then notation.
    Returns (accepted, skipped). Skipped failures stay in the event log only."""
    if not isinstance(candidates, list):
        raise TypeError("expected a list of card candidates")
    ordered = sorted(enumerate(candidates),
                     key=lambda p: (SEVERITY_ORDER.get(p[1].get("severity", "severe"), 0), p[0]))
    room = max(0, cap - already_today)
    accepted = [c for _, c in ordered[:room]]
    skipped = [c for _, c in ordered[room:]]
    return accepted, skipped
