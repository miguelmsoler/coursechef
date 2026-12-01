# /// script
# requires-python = "==3.12.*"
# dependencies = ["pyyaml"]
# ///
"""The pair queue: which sound features to practise next, updated by rule after each check.

Copied into a language course's scripts/ (recipe/40-pronunciation.md), with course_link.py. The
queue lives in progress/state.yaml under modules.languages.pair_queue (schemas/state.md); the
features and pairs come from data/phonetics.yaml. No language content here.

Rules (one call = one check, with the results of every item practised in it):
- outcome `fail`: the feature's clean streak goes back to 0, `fails` grows; a check with at least
  one failure adds one to `failed_checks`; a feature is weak only from `weak_after_failed_checks`
  failed checks on;
- outcome `reservation` (achieved with reservation): neither adds nor subtracts;
- outcome `clean`, with no failure of that feature in the same check: the streak grows; at
  `leave_after_clean` the feature leaves the queue;
- a failure with `word` (a word the learner really got wrong) puts that word first and removes
  the generic pairs of its feature: real errors displace textbook pairs;
- a feature not in the queue enters it on its first failure (or with `enter`).

    uv run --script scripts/pair_queue.py show
    uv run --script scripts/pair_queue.py update --results RESULTS.json    # [{feature, outcome, word?}]
    uv run --script scripts/pair_queue.py enter FEATURE                    # e.g. when a unit introduces it
    uv run --script scripts/pair_queue.py next [--count 2]                 # what to practise, weak first
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import sys
from pathlib import Path

OUTCOMES = ("clean", "reservation", "fail")
DEFAULT_POLICY = {"leave_after_clean": 2, "weak_after_failed_checks": 2}


def empty() -> dict:
    return {"last_check": None, "features": {}}


def _entry(today: str, pairs: list[list[str]]) -> dict:
    return {"clean_streak": 0, "fails": 0, "failed_checks": 0, "weak": False,
            "items": [{"words": list(p), "origin": "pair"} for p in pairs], "since": today}


def pairs_for(phonetics: dict | None, feature: str, unit_order: list[str] | None = None,
              unit: str | None = None) -> list[list[str]]:
    """The verified pairs of a feature available at `unit` (from_unit not later than it)."""
    found = []
    for pair in (phonetics or {}).get("pairs") or []:
        if pair.get("feature") != feature or not pair.get("verified"):
            continue
        start = pair.get("from_unit")
        if start is not None and unit is not None and unit_order and str(start) in unit_order \
                and str(unit) in unit_order and unit_order.index(str(start)) > unit_order.index(str(unit)):
            continue
        found.append(list(pair["words"]))
    return found


def enter(queue: dict, feature: str, today: str, pairs: list[list[str]] | None = None) -> dict:
    queue = copy.deepcopy(queue or empty())
    if feature not in queue["features"]:
        queue["features"][feature] = _entry(today, pairs or [])
    return queue


def update(queue: dict, results: list[dict], today: str, policy: dict | None = None,
           pairs: dict[str, list[list[str]]] | None = None) -> dict:
    """The queue after one check. `results`: [{feature, outcome: clean|reservation|fail, word?}].
    `pairs`: feature -> generic pairs, used when a feature enters the queue."""
    policy = {**DEFAULT_POLICY, **(policy or {})}
    queue = copy.deepcopy(queue or empty())
    by_feature: dict[str, list[dict]] = {}
    for r in results:
        if r.get("outcome") not in OUTCOMES or not r.get("feature"):
            raise ValueError(f"each result needs feature and outcome in {OUTCOMES}: {r}")
        by_feature.setdefault(str(r["feature"]), []).append(r)
    for feature, rs in by_feature.items():
        failed = [r for r in rs if r["outcome"] == "fail"]
        entry = queue["features"].get(feature)
        if entry is None:
            if not failed:
                continue                     # a clean result on a feature not in the queue changes nothing
            entry = queue["features"][feature] = _entry(today, (pairs or {}).get(feature, []))
        if failed:
            entry["clean_streak"] = 0
            entry["fails"] += len(failed)
            entry["failed_checks"] += 1
            entry["weak"] = entry["failed_checks"] >= policy["weak_after_failed_checks"]
            real = [r["word"] for r in failed if r.get("word")]
            if real:
                kept = [i for i in entry["items"] if i.get("origin") == "real" and i["words"][0] not in real]
                entry["items"] = [{"words": [w], "origin": "real"} for w in dict.fromkeys(real)] + kept
        elif any(r["outcome"] == "clean" for r in rs):
            entry["clean_streak"] += 1
            if entry["clean_streak"] >= policy["leave_after_clean"]:
                del queue["features"][feature]
        # only reservations: nothing changes
    queue["last_check"] = today
    return queue


def next_items(queue: dict, count: int = 2) -> list[dict]:
    """What to practise: weak features first, then by failures, then by age in the queue."""
    ranked = sorted((queue or empty())["features"].items(),
                    key=lambda kv: (not kv[1]["weak"], -kv[1]["fails"], kv[1].get("since") or "", kv[0]))
    return [{"feature": f, "weak": e["weak"], "item": e["items"][0] if e["items"] else None}
            for f, e in ranked[:count]]


def practice_due(queue: dict, today: str, min_gap_days: int = 2) -> bool:
    """A short pair practice fits a session with nothing else due when the last check is old enough."""
    if not (queue or {}).get("features"):
        return False
    last = queue.get("last_check")
    return last is None or (dt.date.fromisoformat(today) - dt.date.fromisoformat(last)).days >= min_gap_days


# --------------------------------------------------------------------------- command line

def _phonetics(root: Path) -> dict:
    path = root / "data" / "phonetics.yaml"
    if not path.exists():
        return {}
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import course_link as link
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("action", choices=["show", "update", "enter", "next"])
    p.add_argument("feature", nargs="?")
    p.add_argument("--results", help="JSON file: [{feature, outcome, word?}]")
    p.add_argument("--count", type=int, default=2)
    p.add_argument("--course")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    root = link.course_root(a.course)
    queue = link.read_namespace(root, "pair_queue") or empty()
    today = str(link.today(root))
    phon = _phonetics(root)
    if a.action == "show":
        link.emit({"queue": queue, "practice_due": practice_due(queue, today)})
        return 0
    if a.action == "next":
        link.emit({"next": next_items(queue, a.count), "practice_due": practice_due(queue, today)})
        return 0
    if a.action == "enter":
        if not a.feature:
            p.error("enter needs FEATURE")
        known = {f.get("id") for f in phon.get("features") or []}
        if known and a.feature not in known:
            p.error(f"{a.feature!r} is not a feature of data/phonetics.yaml")
        queue = enter(queue, a.feature, today, pairs_for(phon, a.feature))
    else:
        if not a.results:
            p.error("update needs --results FILE")
        results = link.read_structured(a.results)
        features = {r.get("feature") for r in results}
        queue = update(queue, results, today, phon.get("policy"),
                       {f: pairs_for(phon, f) for f in features if f})
    link.write_namespace(root, "pair_queue", queue, a.dry_run)
    link.emit({"queue": queue, "written": not a.dry_run})
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
