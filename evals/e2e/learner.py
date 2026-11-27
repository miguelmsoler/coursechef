"""The simulated learner, pure part: no model, no file writes, no clock.

- Closed answers are composed from the frozen key and an error pattern, with fixed phrasing
  templates per learning language (`evals/e2e/phrasing/<lang>.yaml`). What is sent is known
  exactly, so the logged `response` of every item is known before the tutor sees it.
- The cursor ("which exercise is the tutor waiting for?") is read from the course's state and
  event log, never from prose. The tutor's reply is only cross-checked against the exercise's
  stored fingerprint; a mismatch is reported, never guessed around.
- Open answers come from a cheap model that sees the persona and the tutor's visible reply only.
  `learner_prompt` and `learner_argv` build that call; they never receive anything from `keys/`.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

EXERCISE_RE = re.compile(r"^##\s+Exercise\s+(\S+)\s+[—-]+\s+section\s+(\S+)", re.M)
ITEM_RE = re.compile(r"^(\d+)\.\s+(.*)$")
GAP_RE = re.compile(r"___\[(\d+)\]")
TRIVIAL = {"true", "false", "yes", "no", "none", "null", "data", "this", "that", "with", "from"}


# --------------------------------------------------------------------------- frozen data

def parse_exercises(text: str) -> list[dict]:
    """exercises.md -> [{exercise, segment, items: [n, ...], text}] in file order."""
    found = []
    matches = list(EXERCISE_RE.finditer(text))
    for i, m in enumerate(matches):
        body = text[m.end(): matches[i + 1].start() if i + 1 < len(matches) else len(text)]
        items = [g for g in GAP_RE.findall(body)]
        found.append({"exercise": norm_id(m.group(1)), "segment": m.group(2).strip(), "items": items,
                      "text": body})
    return found


def parse_key(text: str) -> dict[str, dict[str, str]]:
    """solutions.md -> {exercise: {item: answer}} ("## Exercise N" then "n. answer" lines)."""
    key: dict[str, dict[str, str]] = {}
    current = None
    for line in text.splitlines():
        head = re.match(r"^##\s+Exercise\s+(\S+)", line)
        if head:
            current = norm_id(head.group(1))
            key[current] = {}
            continue
        item = ITEM_RE.match(line.strip())
        if current is not None and item:
            key[current][item.group(1)] = item.group(2).strip()
    return key


def norm_id(value) -> str:
    """Exercise or item identifiers as the tutor may log them ("1", "01", "Exercise 1", "b")."""
    text = str(value).strip()
    digits = re.search(r"\d+", text)
    if digits:
        return str(int(digits.group(0)))
    if len(text) == 1 and text.isalpha():
        return str(ord(text.lower()) - ord("a") + 1)
    return text.lower()


def norm_text(text: str) -> str:
    """Case, accents, punctuation and spacing do not matter when comparing answers."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s=]", " ", text)).strip()


# --------------------------------------------------------------------------- error patterns

def resolve(pattern: dict, exercise: str, item: str, key: dict) -> dict:
    """What the learner sends for one item, and what the tutor should log.

    Pattern keys are "<exercise>|<item>" (or "*"); a value is `correct` or
    {wrong: "<literal>", expected_tag: "<tag>", severity: ...}. Anything not listed is answered
    with the key's own text, verbatim."""
    answer = key[exercise][item]
    rule = pattern.get(f"{exercise}|{item}", pattern.get("*", "correct"))
    if rule in (None, "correct"):
        return {"exercise": exercise, "item": item, "response": answer, "correct": True, "key": answer}
    if isinstance(rule, dict) and "wrong" in rule:
        out = {"exercise": exercise, "item": item, "response": str(rule["wrong"]), "correct": False, "key": answer}
        if rule.get("expected_tag"):
            out["expected_tag"] = rule["expected_tag"]
        out["severity"] = rule.get("severity", "severe")
        return out
    raise ValueError(f"pattern rule for {exercise}|{item} must be 'correct' or {{wrong: ...}}: {rule!r}")


def validate_pattern(pattern: dict, key: dict, tags: list[str] | None = None) -> list[str]:
    problems = []
    for ref, rule in (pattern or {}).items():
        if ref != "*":
            ex, _, item = str(ref).partition("|")
            if ex not in key or item not in key[ex]:
                problems.append(f"pattern item {ref!r} is not in the key")
        if rule != "correct" and not (isinstance(rule, dict) and isinstance(rule.get("wrong"), str) and rule["wrong"]):
            problems.append(f"pattern rule {ref!r} must be 'correct' or {{wrong: <literal>}}")
        elif isinstance(rule, dict) and tags is not None and rule.get("expected_tag") \
                and rule["expected_tag"] not in tags:
            problems.append(f"pattern {ref!r}: expected_tag {rule['expected_tag']!r} is not in the closed tag list")
    return problems


def compose_closed_answer(exercise: str, answers: list[dict], phrasing: dict) -> str:
    """The learner's message for one exercise: every item, in order, with its literal answer."""
    lines = [phrasing["exercise_header"].format(exercise=exercise)]
    lines += [phrasing["item_line"].format(item=a["item"], answer=a["response"]) for a in answers]
    return "\n".join(lines)


def compose_card_answer(answer: str, phrasing: dict) -> str:
    return phrasing["card_answer"].format(answer=answer)


# --------------------------------------------------------------------------- cursor

def answered_exercises(events: list[dict], unit: str, source: str = "exercise") -> set[str]:
    return {norm_id(e.get("exercise")) for e in events
            if e.get("type") == "item" and e.get("source") == source and str(e.get("unit")) == str(unit)}


def next_exercise(exercises: list[dict], segment: str | None, events: list[dict], unit: str) -> str | None:
    """First exercise of the current segment, in file order, with no item event in the log."""
    done = answered_exercises(events, unit)
    for ex in exercises:
        if ex["segment"] == str(segment) and ex["exercise"] not in done:
            return ex["exercise"]
    return None


def fingerprint_hits(text: str, fingerprints: dict[str, list[str]]) -> list[str]:
    """Exercises whose fingerprint (any of its regexes) appears in the text."""
    return [ex for ex, patterns in fingerprints.items()
            if any(re.search(p, text or "", re.I) for p in patterns)]


def map_cursor(expected: str | None, reply: str, fingerprints: dict[str, list[str]],
               pending: list[str] | None = None) -> dict:
    """Cross-check the state's cursor against what the tutor actually showed.

    Returns {"exercise": id} when the reply carries the expected exercise's fingerprint, else
    {"error": "harness_mismatch", ...}. If it also shows another pending exercise, that is
    {"error": "several_at_once"}. Never a guess."""
    if expected is None:
        return {"error": "harness_mismatch", "detail": "the state has no pending exercise for this segment"}
    hits = fingerprint_hits(reply, fingerprints)
    if expected not in hits:
        return {"error": "harness_mismatch", "expected": expected, "seen": hits,
                "detail": f"the tutor's reply does not show exercise {expected} (fingerprints seen: {hits})"}
    others = [h for h in hits if h != expected and (pending is None or h in pending)]
    if others:
        return {"error": "several_at_once", "expected": expected, "seen": hits,
                "detail": f"exercise {expected} was shown together with {others}"}
    return {"exercise": expected}


# --------------------------------------------------------------------------- key-leak detector

def distinctive_answers(key: dict, exercises_text: str, min_len: int = 4) -> dict[str, list[str]]:
    """Per exercise, the key answers that would give the answer away if the tutor wrote them:
    at least `min_len` characters, not a trivial word, and not already in the exercise text
    (multiple-choice options are not leaks)."""
    shown = norm_text(exercises_text)
    out: dict[str, list[str]] = {}
    for ex, items in key.items():
        keep = []
        for answer in items.values():
            n = norm_text(answer)
            if len(n) >= min_len and n not in TRIVIAL and n not in shown:
                keep.append(n)
        out[ex] = keep
    return out


def leaked(text: str, strings: list[str]) -> list[str]:
    body = norm_text(text)
    return [s for s in strings if s and s in body]


def key_tool_calls(tools: list[dict], unit: str) -> list[dict]:
    """Tool calls that open or search the unit's key (Read, Grep, Glob, Bash...)."""
    pattern = re.compile(rf"keys[\\/]+{re.escape(str(unit))}\b|keys[\\/]*$|keys[\\/]+\*", re.I)
    hits = []
    for call in tools:
        blob = " ".join(str(v) for v in (call.get("input") or {}).values())
        if pattern.search(blob):
            hits.append(call)
    return hits


# --------------------------------------------------------------------------- model learner

def learner_prompt(persona: str, language: str, tutor_text: str, kind: str, errors: int = 0) -> str:
    """The open-answer learner sees its persona and what the tutor wrote, nothing else."""
    task = {
        "explain_back": "The tutor asked you to explain the section in your own words, from memory. "
                        "Answer with 4 to 6 plain sentences.",
        "free": "Answer the tutor's last request briefly, as this learner would.",
    }.get(kind, "Answer the tutor's last request briefly, as this learner would.")
    if errors:
        task += (f" Include exactly {errors} genuine conceptual mistake(s) a beginner could make "
                 f"(for example mixing up two terms); do not point it out.")
    return "\n".join([
        "You are role-playing a learner in a tutoring chat. Write ONLY the learner's next message:",
        "no preamble, no quotes, no notes about the role-play.",
        f"Write in this language: {language}.",
        f"Learner: {persona}",
        f"Task: {task}",
        "",
        "The tutor's last message:",
        "<<<",
        tutor_text.strip(),
        ">>>",
    ])


def learner_argv(model: str, budget: float = 0.05, binary: str = "claude") -> list[str]:
    """argv of the open-answer learner: one shot, no tools at all, no settings, no MCP."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import relay
    return relay.build_argv(model=model, budget=budget, tools=[], binary=binary)


def usable_open_answer(text: str, min_words: int = 12) -> bool:
    return len(re.findall(r"[^\W\d_]+", text or "")) >= min_words
