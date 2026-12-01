# /// script
# requires-python = "==3.12.*"
# dependencies = ["pyyaml"]
# ///
"""The audio review queue: after closing a unit, listen again to earlier units on set days.

Copied into a language course's scripts/ (recipe/70-audio-review.md), with course_link.py. The
queue lives in progress/state.yaml under modules.languages.audio_review_queue (schemas/state.md);
the offsets come from course.yaml (module_config.languages.audio.review_offsets). Pure rules:

- closing unit N on day D schedules, for each offset [back, days], unit N-back on day D+days
  (offsets that fall before the first unit are skipped);
- at most one review per day: a collision moves the later one to the next free day;
- a unit already waiting in the queue is not added twice;
- a unit without audio is reviewed by reading it aloud (`kind: read_aloud`);
- `suspended: true` (a consolidation period) makes nothing due; the dates stay as they are.

    uv run --script scripts/audio_review_queue.py schedule --unit 05          # after `unit close` of 05
    uv run --script scripts/audio_review_queue.py due                         # today's review, if any
    uv run --script scripts/audio_review_queue.py done --unit 03
    uv run --script scripts/audio_review_queue.py suspend | resume
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import sys
from pathlib import Path

DEFAULT_OFFSETS = [[1, 1], [3, 3], [7, 6]]


def empty() -> dict:
    return {"suspended": False, "items": []}


def schedule(queue: dict, closed: str, unit_order: list[str], close_date: str,
             offsets: list | None = None, with_audio: set[str] | None = None) -> dict:
    """The queue after closing `closed` on `close_date` (YYYY-MM-DD)."""
    queue = copy.deepcopy(queue or empty())
    offsets = offsets if offsets is not None else DEFAULT_OFFSETS
    if str(closed) not in unit_order:
        raise ValueError(f"unit {closed!r} is not in the unit order")
    position = unit_order.index(str(closed))
    taken = {i["date"] for i in queue["items"]}
    waiting = {i["unit"] for i in queue["items"]}
    day0 = dt.date.fromisoformat(close_date)
    for back, days in offsets:
        if position - back < 0:
            continue
        unit = unit_order[position - back]
        if unit in waiting:
            continue
        date = day0 + dt.timedelta(days=days)
        while date.isoformat() in taken:
            date += dt.timedelta(days=1)
        kind = "listen" if with_audio is None or unit in with_audio else "read_aloud"
        queue["items"].append({"unit": unit, "date": date.isoformat(), "kind": kind, "closed": str(closed)})
        taken.add(date.isoformat())
        waiting.add(unit)
    queue["items"].sort(key=lambda i: (i["date"], i["unit"]))
    return queue


def due(queue: dict, today: str) -> dict | None:
    """Today's review: the oldest item due, one per day; none while suspended."""
    queue = queue or empty()
    if queue.get("suspended"):
        return None
    ready = [i for i in queue["items"] if i["date"] <= today]
    return ready[0] if ready else None


def done(queue: dict, unit: str) -> dict:
    queue = copy.deepcopy(queue or empty())
    before = len(queue["items"])
    queue["items"] = [i for i in queue["items"] if i["unit"] != str(unit)]
    if len(queue["items"]) == before:
        raise ValueError(f"unit {unit!r} is not in the audio review queue")
    return queue


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import course_link as link
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("action", choices=["show", "schedule", "due", "done", "suspend", "resume"])
    p.add_argument("--unit")
    p.add_argument("--date", help="the closing date (default: today)")
    p.add_argument("--course")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    root = link.course_root(a.course)
    queue = link.read_namespace(root, "audio_review_queue") or empty()
    today = str(link.today(root))
    if a.action == "show":
        link.emit(queue)
        return 0
    if a.action == "due":
        link.emit({"due": due(queue, today)})
        return 0
    try:
        if a.action == "schedule":
            if not a.unit:
                p.error("schedule needs --unit")
            offsets = (link.language_config(root).get("audio") or {}).get("review_offsets")
            queue = schedule(queue, a.unit, link.unit_order(root), a.date or today, offsets,
                             link.units_with_audio(root))
        elif a.action == "done":
            if not a.unit:
                p.error("done needs --unit")
            queue = done(queue, a.unit)
        else:
            queue = {**queue, "suspended": a.action == "suspend"}
    except ValueError as e:
        sys.stderr.write(f"{e}\n")
        return 2
    link.write_namespace(root, "audio_review_queue", queue, a.dry_run)
    link.emit({"queue": queue, "written": not a.dry_run})
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
