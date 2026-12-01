# /// script
# requires-python = "==3.12.*"
# dependencies = ["pyyaml"]
# ///
"""Check data/phonetics.yaml against modules/languages/schemas/phonetics.md.

Copied into a language course's scripts/ (recipe/40-pronunciation.md). Run after writing or
changing the file; it lists every problem and which pairs may score (verified) and which are for
listening practice only (unverified). Exit 0 = valid, 3 = problems.

    uv run --script scripts/phonetics_validate.py [--file data/phonetics.yaml] [--course DIR]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

POLICY_KEYS = {"max_attempts", "requeue_failed", "model_voices", "leave_after_clean", "weak_after_failed_checks"}
TOP_KEYS = {"schema_version", "features", "pairs", "frames", "word_lists", "homophones", "policy"}


def validate(data: dict, unit_order: list[str] | None = None) -> dict:
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(data, dict):
        return {"ok": False, "problems": ["the file must be a mapping"], "warnings": [],
                "scoring_pairs": 0, "perception_only": 0}
    for key in sorted(set(data) - TOP_KEYS):
        problems.append(f"unknown top-level key {key!r}")
    if data.get("schema_version") != 1:
        problems.append("schema_version must be 1")
    features = data.get("features") or []
    ids: list[str] = []
    for n, f in enumerate(features):
        where = f"features[{n}]"
        if not isinstance(f, dict) or not f.get("id"):
            problems.append(f"{where}: needs id")
            continue
        if f["id"] in ids:
            problems.append(f"{where}: duplicate id {f['id']!r}")
        ids.append(f["id"])
        for key in ("label", "contrast"):
            if not str(f.get(key) or "").strip():
                problems.append(f"{where} ({f['id']}): needs {key}")
        if not isinstance(f.get("has_pair"), bool):
            problems.append(f"{where} ({f['id']}): has_pair must be true or false")
        hints = f.get("hints")
        if not (isinstance(hints, list) and len(hints) == 2 and all(str(h).strip() for h in hints)):
            problems.append(f"{where} ({f['id']}): hints must be exactly two non-empty texts")
    scoring = perception = 0
    with_pairs: set[str] = set()
    homophones = {frozenset(map(str, h)) for h in data.get("homophones") or [] if isinstance(h, list)}
    for n, pair in enumerate(data.get("pairs") or []):
        where = f"pairs[{n}]"
        if not isinstance(pair, dict):
            problems.append(f"{where}: must be a mapping")
            continue
        feature = pair.get("feature")
        if feature not in ids:
            problems.append(f"{where}: feature {feature!r} is not in features")
        words, glosses = pair.get("words"), pair.get("glosses")
        if not (isinstance(words, list) and len(words) == 2 and all(str(w).strip() for w in words)):
            problems.append(f"{where}: words must be two non-empty words")
            continue
        if str(words[0]).strip() == str(words[1]).strip():
            problems.append(f"{where}: the two words are the same")
        if frozenset(map(str, words)) in homophones:
            problems.append(f"{where}: {words} are listed as homophones: they cannot be a minimal pair")
        if not (isinstance(glosses, list) and len(glosses) == 2 and all(str(g).strip() for g in glosses)):
            problems.append(f"{where}: glosses must be one non-empty gloss per word")
        for key in ("verified", "no_auto_discrimination"):
            if not isinstance(pair.get(key, False), bool):
                problems.append(f"{where}: {key} must be true or false")
        start = pair.get("from_unit")
        if start is not None and unit_order and str(start) not in unit_order:
            problems.append(f"{where}: from_unit {start!r} is not a unit of the index")
        for sec in pair.get("secondary_features") or []:
            if sec not in ids:
                problems.append(f"{where}: secondary feature {sec!r} is not in features")
        if pair.get("verified") is True:
            scoring += 1
        else:
            perception += 1
        if feature:
            with_pairs.add(feature)
    for f in features:
        if isinstance(f, dict) and f.get("has_pair") and f.get("id") not in with_pairs:
            warnings.append(f"feature {f.get('id')!r} says has_pair but no pair uses it")
        if isinstance(f, dict) and f.get("has_pair") is False and not (data.get("word_lists") or {}).get(f.get("id")):
            warnings.append(f"feature {f.get('id')!r} has no pair and no word list: nothing to practise")
    for n, frame in enumerate(data.get("frames") or []):
        if str(frame).count("{word}") != 1:
            problems.append(f"frames[{n}]: must contain {{word}} exactly once")
    for feature in (data.get("word_lists") or {}):
        if feature not in ids:
            problems.append(f"word_lists: {feature!r} is not in features")
    policy = data.get("policy") or {}
    for key in sorted(set(policy) - POLICY_KEYS):
        problems.append(f"policy: unknown key {key!r}")
    for key in sorted(set(policy) & POLICY_KEYS):
        if not (isinstance(policy[key], int) and policy[key] >= 0):
            problems.append(f"policy.{key} must be a non-negative integer")
    if perception:
        warnings.append(f"{perception} unverified pair(s): listening practice only, they never score")
    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "scoring_pairs": scoring, "perception_only": perception}


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file")
    p.add_argument("--course")
    a = p.parse_args(argv)
    import course_link as link
    root = link.course_root(a.course) if (a.course or not a.file) else None
    path = Path(a.file) if a.file else root / "data" / "phonetics.yaml"
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    order = link.unit_order(root) if root else None
    result = validate(data, order)
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0 if result["ok"] else 3


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
