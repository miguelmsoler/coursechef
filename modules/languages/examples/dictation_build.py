# /// script
# requires-python = "==3.12.*"
# dependencies = ["edge-tts", "pyyaml"]
# ///
"""Build a dictation from its key: one synthesised, checked audio file per sentence and a playlist.

Copied into a language course's scripts/ (recipe/30-dictation.md), with tts_build.py, wer.py and
course_link.py, only when the course's dictation audio comes from speech synthesis.

Input: the key the grader already wrote, `keys/<unit>/<exercise>.txt` (one sentence per line).
Output, never showing a sentence:
- `media/dictation/<unit>/<exercise>/NN.mp3` (or .wav), a random approved voice each;
- `playlist.json` for `media play --list ... --bare` (numbers only, nothing gives the text away);
- the key rewritten without the sentences no voice could say intelligibly (when the quality check
  ran), so key line N is playlist item N is the `item` of the sentence's `aggregate` event.

A sentence whose audio turns out defective during the dictation is said again with another voice
before the key is shown (`--redo N`): it writes `retry-NN.json`, a one-item playlist; the first
attempt is logged with `scores: false, reason: media_defect` and the new one as `attempt: 2`.

    uv run --script scripts/dictation_build.py --unit 03 [--exercise dictation-20260302]
    uv run --script scripts/dictation_build.py --unit 03 --exercise dictation-20260302 --redo 4
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tts_build  # noqa: E402


def read_key(path: Path) -> list[str]:
    return [line.strip() for line in Path(path).read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    tmp.replace(path)


def paths(root: Path, unit: str, exercise: str) -> dict:
    return {"key": root / "keys" / str(unit) / f"{exercise}.txt",
            "media": root / "media" / "dictation" / str(unit) / exercise}


def build(root: Path, unit: str, exercise: str, engine, voices: list[str], *, transcriber=None,
          language: str | None = None, seed: int | None = None, max_tries: int = 4) -> dict:
    where = paths(root, unit, exercise)
    sentences = read_key(where["key"])
    if not sentences:
        raise ValueError(f"{where['key']} has no sentences")
    manifest = tts_build.build([{"text": s} for s in sentences], where["media"], engine, voices,
                               transcriber=transcriber, language=language, seed=seed, max_tries=max_tries,
                               hide_text=True)
    kept = [r for r in manifest["items"] if r["status"] != "omitted"]
    if manifest["omitted"]:
        write_text(where["key"], "".join(sentences[r["n"] - 1] + "\n" for r in kept))
    playlist = [{"file": r["file"], "label": str(i)} for i, r in enumerate(kept, 1)]
    tts_build.write_json(where["media"] / "playlist.json", playlist)
    return {"unit": str(unit), "exercise": exercise, "sentences": len(kept), "omitted": len(manifest["omitted"]),
            "qc": manifest["qc"], "playlist": str(where["media"] / "playlist.json"), "key": str(where["key"]),
            "voices": [r["voice"] for r in kept]}


def redo(root: Path, unit: str, exercise: str, n: int, engine, voices: list[str], *, transcriber=None,
         language: str | None = None, seed: int | None = None, max_tries: int = 4) -> dict:
    """Say sentence n (playlist and key numbering) again with a voice not used for it yet."""
    where = paths(root, unit, exercise)
    sentences = read_key(where["key"])
    if not 1 <= n <= len(sentences):
        raise ValueError(f"sentence {n} is not in the key (1-{len(sentences)})")
    playlist = json.loads((where["media"] / "playlist.json").read_text(encoding="utf-8"))
    used_file = playlist[n - 1]["file"]
    manifest_path = where["media"] / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    used = {t["voice"] for r in manifest["items"] if r.get("file") == used_file for t in r["tries"]}
    retries = manifest.setdefault("retries", [])
    used |= {t["voice"] for r in retries if r.get("sentence") == n for t in r["tries"]}
    attempt = 2 + sum(1 for r in retries if r.get("sentence") == n)
    if attempt > 3:
        raise ValueError(f"sentence {n} was already said three times: leave it out (scores: false, media_defect)")
    retry_dir = where["media"] / "retry"
    result = tts_build.build([{"text": sentences[n - 1], "exclude_voices": sorted(used)}], retry_dir, engine, voices,
                             transcriber=transcriber, language=language,
                             seed=seed if seed is not None else random.randrange(1 << 30),
                             max_tries=max_tries, hide_text=True, stem=f"{n:02d}-a{attempt}-")
    record = result["items"][0]
    retries.append({"sentence": n, "attempt": attempt, "voice": record["voice"], "status": record["status"],
                    "file": f"retry/{record['file']}" if record["file"] else None, "tries": record["tries"]})
    tts_build.write_json(manifest_path, manifest)
    (retry_dir / "manifest.json").unlink()
    if record["status"] == "omitted":
        return {"sentence": n, "attempt": attempt, "ok": False,
                "next": "no other voice could say it: leave this sentence out (scores: false, media_defect)"}
    single = where["media"] / f"retry-{n:02d}.json"
    tts_build.write_json(single, [{"file": f"retry/{record['file']}", "label": str(n)}])
    return {"sentence": n, "attempt": attempt, "ok": True, "voice": record["voice"], "playlist": str(single)}


def main(argv: list[str] | None = None) -> int:
    import datetime as dt

    import course_link as link
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--unit", required=True)
    p.add_argument("--exercise", help="default: dictation-<today as YYYYMMDD>")
    p.add_argument("--redo", type=int, help="say sentence N again with another voice")
    p.add_argument("--qc", choices=["auto", "on", "off"], default="auto")
    p.add_argument("--seed", type=int)
    p.add_argument("--course")
    a = p.parse_args(argv)
    root = link.course_root(a.course)
    exercise = a.exercise or "dictation-" + dt.date.fromisoformat(str(link.today(root))).strftime("%Y%m%d")
    settings = tts_build.audio_settings(root)
    engine = tts_build.make_engine(settings["engine"])
    common = dict(transcriber=tts_build.default_transcriber(a.qc), language=settings["language"], seed=a.seed)
    try:
        if a.redo:
            result = redo(root, a.unit, exercise, a.redo, engine, settings["voices"], **common)
        else:
            result = build(root, a.unit, exercise, engine, settings["voices"], **common)
    except (ValueError, FileNotFoundError) as e:
        sys.stderr.write(f"{e}\n")
        return 2
    link.emit(result)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
