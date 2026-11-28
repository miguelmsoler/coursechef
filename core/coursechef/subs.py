"""Subtitles (.srt / .vtt) -> clean, timestamped text. Standard library only.

Lecture videos are studied from their transcript: the cleaned text is what the
tutor quotes and what gets segmented into study sections, and the timestamps
let a step say "watch 12:40-19:05" instead of "watch the video".
"""
from __future__ import annotations

import html
import re

TIME_RE = re.compile(r"(\d{1,2}:)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(\d{1,2}:)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
TAG_RE = re.compile(r"<[^>]+>|\{\\[^}]*\}")


def _seconds(h, m, s, ms) -> float:
    return int((h or "0:").rstrip(":")) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse(text: str) -> list[dict]:
    """Cues as {start, end, text}, with rolling-caption duplicates removed."""
    cues: list[dict] = []
    current = None
    for line in text.replace("﻿", "").replace("\r\n", "\n").split("\n"):
        m = TIME_RE.search(line)
        if m:
            g = m.groups()
            current = {"start": _seconds(*g[0:4]), "end": _seconds(*g[4:8]), "text": ""}
            cues.append(current)
        elif current is not None and line.strip() and not line.strip().isdigit():
            clean = html.unescape(TAG_RE.sub("", line)).strip()
            if clean:
                current["text"] = (current["text"] + " " + clean).strip()
        elif not line.strip():
            current = None
    out: list[dict] = []
    for cue in cues:
        if not cue["text"]:
            continue
        if out and (cue["text"] == out[-1]["text"] or out[-1]["text"].endswith(cue["text"])):
            out[-1]["end"] = cue["end"]
            continue
        if out and cue["text"].startswith(out[-1]["text"]):  # auto-captions that grow line by line
            out[-1].update(text=cue["text"], end=cue["end"])
            continue
        out.append(cue)
    return out


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def to_paragraphs(cues: list[dict], gap: float = 2.5, max_seconds: float = 60.0) -> list[dict]:
    """Join cues into paragraphs, breaking on a pause or after max_seconds at a sentence end."""
    paragraphs: list[dict] = []
    for cue in cues:
        last = paragraphs[-1] if paragraphs else None
        new = (last is None or cue["start"] - last["end"] > gap
               or (cue["start"] - last["start"] > max_seconds and last["text"].rstrip().endswith((".", "?", "!"))))
        if new:
            paragraphs.append(dict(cue))
        else:
            last["text"] += " " + cue["text"]
            last["end"] = cue["end"]
    return paragraphs


def to_markdown(cues: list[dict], title: str | None = None) -> str:
    lines = [f"# {title}\n"] if title else []
    for p in to_paragraphs(cues):
        lines.append(f"**[{clock(p['start'])}–{clock(p['end'])}]** {p['text']}\n")
    return "\n".join(lines) + "\n"
