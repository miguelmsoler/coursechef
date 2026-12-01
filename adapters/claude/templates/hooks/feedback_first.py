#!/usr/bin/env python3
# /// script
# requires-python = "==3.12.*"
# dependencies = []
# ///
"""Feedback first, then the record (CLAUDE.md, "How to write to the learner"): a project hook.

Observed with the evaluated model: after reading a key it drafts the correction in its thinking,
takes it as sent and goes on to record; the learner then gets only the bookkeeping. It does write
visible text reliably at the end of a reply. So the guard lets the correction be that text and
asks for the record right after, in the same turn:

- PreToolUse (Write, Edit, Bash...): once a key has been read in this turn (`unit key`, or
  `cards answer` in a card review), the first write or recording call with no reply text after
  the key is blocked, with the instruction to reply with the correction and end the reply there.
  It blocks at most MAX_BLOCKS times per key read, then lets the call through: a lost record is
  worse than a late correction.
- Stop: if a key was read in this turn and nothing was recorded after it (a successful
  `events add` or `cards review`), stopping is blocked once with the instruction to record now,
  in this turn. This is what makes "end your reply with the correction" safe.

Claude Code passes the event, the call and the transcript path as JSON on stdin. Exit 2 blocks
(stderr goes to the model) and every blocking message starts with MARK, which is what tells a
real block from a failure of the plumbing around it; exit 0 lets the call through. It fails open: any problem reading the input
or the transcript lets everything through, because a bug here must never stop a study session.

Run by `uv run --script` (adapters/claude/adapter.py: hook_command), with the same pinned Python
as the course's tools and no dependencies: the standard library is all it needs. Measured at
0.02-0.06 s warm on an Apple-silicon Mac, against a 60 s hook timeout -- a first run on a machine
spends most of that on uv resolving the header and fetching the pinned Python.
"""
from __future__ import annotations

import json
import re
import sys

KEY_READ = re.compile(r"study\.py\"?\s+(?:unit\s+key|cards\s+answer)\b")
RECORDING = re.compile(r"study\.py\"?\s+(?:events\s+add|cards\s+add|cards\s+review|step\s+(?:start|done|partial|skip)|note\s+\w)")
RECORDED = re.compile(r"study\.py\"?\s+(?:events\s+add|cards\s+review)\b")
WRITING_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

MAX_BLOCKS = 3
# Every message this guard prints on stderr starts with this marker, and nothing else here does.
# The command that launches the hook (adapters/claude/adapter.py: hook_command) blocks the tool
# call only on an exit 2 whose stderr carries it, because `uv run` answers 2 for its own usage
# errors too and a plumbing mistake must never block. Renaming it means changing that command:
# it reads this line out of this file, and tests/test_feedback_hook.py checks the two agree.
MARK = "[feedback-first guard]"
MESSAGE = (MARK + " Blocked: since the learner's last message{quote} you have written 0 characters of reply text "
           "after reading the key, so the learner has received no correction. Thinking is never shown "
           "to the learner, and neither are the key or the files you write: a correction you drafted "
           "there was never sent. Reply now with the correction as plain text (what they got right, each "
           "wrong item with the expected answer and why, in a teacher's tone) and end your reply there, "
           "with no further tool call: you will be asked to record it right after, in this same turn.")
RECORD_NOW = (MARK + " The correction has been sent. Now record it, in this same turn: write the events "
              "(and cards) files, run `events add` / `cards add` (or `cards review`), close the step if it "
              "ended, then end with the score from the script and the next exercise or step. Do not "
              "repeat the correction.")


def _is_prompt(entry: dict) -> bool:
    """A message the learner typed (not a tool result, not a skill or system insertion)."""
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
    return False


def _blocks(entry: dict) -> list[dict]:
    content = (entry.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def last_prompt(entries: list[dict]) -> int:
    return max((i for i, e in enumerate(entries) if _is_prompt(e)), default=-1)


def _prompt_text(entry: dict) -> str:
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        content = " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    text = " ".join(str(content or "").split())
    return text if len(text) <= 80 else text[:77] + "..."


def correction_pending(entries: list[dict]) -> bool:
    """True when, since the learner's last message, a key was read and no reply text followed it."""
    start = last_prompt(entries)
    pending, blocked = False, 0
    for entry in entries[start + 1:]:
        for block in _blocks(entry):
            kind = block.get("type")
            if entry.get("type") == "assistant":
                if kind == "tool_use" and KEY_READ.search(str((block.get("input") or {}).get("command", ""))):
                    pending, blocked = True, 0
                elif kind == "text" and str(block.get("text", "")).strip():
                    pending = False
            elif kind == "tool_result" and MARK in json.dumps(block.get("content"), ensure_ascii=False):
                blocked += 1
    return pending and blocked < MAX_BLOCKS


def record_pending(entries: list[dict]) -> bool:
    """True when, since the learner's last message, a key was read and nothing was recorded after it."""
    turn = entries[last_prompt(entries) + 1:]
    failed = {b.get("tool_use_id") for e in turn for b in _blocks(e)
              if b.get("type") == "tool_result" and b.get("is_error")}
    pending = False
    for entry in turn:
        if entry.get("type") != "assistant":
            continue
        for block in _blocks(entry):
            if block.get("type") == "tool_use":
                command = str((block.get("input") or {}).get("command", ""))
                if KEY_READ.search(command):
                    pending = True
                elif RECORDED.search(command) and block.get("id") not in failed:
                    pending = False  # a denied or failed call recorded nothing
    return pending


def _entries(transcript_lines: list[str]) -> list[dict]:
    entries = []
    for line in transcript_lines:
        line = line.strip()
        if line.startswith("{"):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def decide(call: dict, transcript_lines: list[str]) -> tuple[int, str]:
    """(exit code, message) for one hook call (PreToolUse, or Stop)."""
    if call.get("hook_event_name") == "Stop":
        if call.get("stop_hook_active"):
            return 0, ""
        return (2, RECORD_NOW) if record_pending(_entries(transcript_lines)) else (0, "")
    tool = call.get("tool_name") or ""
    command = str((call.get("tool_input") or {}).get("command", ""))
    if tool not in WRITING_TOOLS and not (tool in ("Bash", "PowerShell") and RECORDING.search(command)):
        return 0, ""
    entries = _entries(transcript_lines)
    if not correction_pending(entries):
        return 0, ""
    start = last_prompt(entries)
    quote = f' ("{_prompt_text(entries[start])}")' if start >= 0 else ""
    return 2, MESSAGE.format(quote=quote)


def main() -> int:
    try:
        call = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        with open(call["transcript_path"], encoding="utf-8", errors="replace") as f:
            code, message = decide(call, f.readlines())
    except Exception:  # fail open: never stop a session because of this guard
        return 0
    if code:
        # bytes in UTF-8: the console code page may not encode the learner's words (a quoted
        # prompt) and would mangle them or fail
        try:
            sys.stderr.buffer.write((message + "\n").encode("utf-8"))
            sys.stderr.flush()
        except Exception:
            return 0
    return code


if __name__ == "__main__":
    sys.exit(main())
