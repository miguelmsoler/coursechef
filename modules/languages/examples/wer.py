# /// script
# requires-python = "==3.12.*"
# dependencies = []
# ///
"""Word error rate, intelligibility and a word-by-word diff: pure functions, no models, no content.

Copied into a language course's scripts/ (recipe/30-dictation.md, recipe/40-pronunciation.md).
Works for any language and script:

- both texts are Unicode-normalised (NFC) and case-folded, so a letter written with a combining
  mark and the same letter precomposed are equal;
- punctuation is dropped; hyphens and dashes are separators in both texts (a recogniser writes
  "well-known" as "well known" as often as not);
- diacritics are kept: a missing mark is a different word;
- `unit="char"` compares characters instead of words, for scripts written without spaces
  (the course says which in its data, never this file).

    uv run --script scripts/wer.py --ref "the reference sentence" --hyp "what was heard"
"""
from __future__ import annotations

import argparse
import json
import sys
import unicodedata

HYPHENS = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u2e3a\u2e3b\ufe58\ufe63\uff0d"


def normalize(text: str) -> str:
    """NFC, case-folded, punctuation removed, hyphens and dashes as spaces, spaces collapsed."""
    text = unicodedata.normalize("NFC", str(text or "")).casefold()
    out = []
    for ch in text:
        if ch in HYPHENS:
            out.append(" ")
        elif unicodedata.category(ch).startswith("P"):
            out.append(" " if ch in "/\\" else "")
        else:
            out.append(ch)
    return " ".join("".join(out).split())


def tokens(text: str, unit: str = "word") -> list[str]:
    norm = normalize(text)
    if unit == "char":
        return [ch for ch in norm if not ch.isspace()]
    if unit != "word":
        raise ValueError("unit must be 'word' or 'char'")
    return norm.split()


def align(ref: list[str], hyp: list[str]) -> list[dict]:
    """Minimal edit alignment: [{op: ok|sub|del|ins, ref, hyp}] in reading order."""
    n, m = len(ref), len(hyp)
    cost = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        cost[i][0] = i
    for j in range(1, m + 1):
        cost[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            same = ref[i - 1] == hyp[j - 1]
            cost[i][j] = min(cost[i - 1][j - 1] + (0 if same else 1), cost[i - 1][j] + 1, cost[i][j - 1] + 1)
    ops, i, j = [], n, m
    while i or j:   # on ties, keep matches: a match, then a deletion or insertion, then a substitution
        if i and j and ref[i - 1] == hyp[j - 1] and cost[i][j] == cost[i - 1][j - 1]:
            ops.append({"op": "ok", "ref": ref[i - 1], "hyp": hyp[j - 1]})
            i, j = i - 1, j - 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            ops.append({"op": "del", "ref": ref[i - 1], "hyp": None})
            i -= 1
        elif j and cost[i][j] == cost[i][j - 1] + 1:
            ops.append({"op": "ins", "ref": None, "hyp": hyp[j - 1]})
            j -= 1
        else:
            ops.append({"op": "sub", "ref": ref[i - 1], "hyp": hyp[j - 1]})
            i, j = i - 1, j - 1
    return ops[::-1]


def wer(ref: str, hyp: str, unit: str = "word") -> float:
    """Errors (substitutions + deletions + insertions) over reference length. Empty ref: 0 or 1."""
    r, h = tokens(ref, unit), tokens(hyp, unit)
    if not r:
        return 0.0 if not h else 1.0
    errors = sum(1 for o in align(r, h) if o["op"] != "ok")
    return round(errors / len(r), 4)


def intelligibility(ref: str, hyp: str, unit: str = "word") -> float:
    """1 - WER, never below 0: the share of the reference a listener (or recogniser) got."""
    return round(max(0.0, 1.0 - wer(ref, hyp, unit)), 4)


def word_diff(ref: str, hyp: str, unit: str = "word") -> dict:
    """Per-token comparison for a correction: right tokens, the alignment and the counts."""
    r, h = tokens(ref, unit), tokens(hyp, unit)
    ops = align(r, h)
    correct = sum(1 for o in ops if o["op"] == "ok")
    return {"correct": correct, "total": len(r), "ops": ops,
            "wrong": [o for o in ops if o["op"] != "ok"]}


def pair_heard(transcript: str, word: str, other: str | None = None) -> str:
    """Light minimal-pair check on a transcript: 'word', 'other', 'both' or 'neither'."""
    heard = set(tokens(transcript))
    has_word = all(t in heard for t in tokens(word)) and bool(tokens(word))
    has_other = bool(other) and bool(tokens(other)) and all(t in heard for t in tokens(other))
    if has_word and has_other:
        return "both"
    return "word" if has_word else ("other" if has_other else "neither")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--ref", required=True)
    p.add_argument("--hyp", required=True)
    p.add_argument("--unit", choices=["word", "char"], default="word")
    a = p.parse_args(argv)
    result = {"wer": wer(a.ref, a.hyp, a.unit), "intelligibility": intelligibility(a.ref, a.hyp, a.unit),
              **word_diff(a.ref, a.hyp, a.unit)}
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
