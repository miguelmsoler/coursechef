"""One headless Claude Code turn, shared by the behaviour evals and the end-to-end test.

`ask()` runs `claude -p` once: the prompt travels on stdin as UTF-8 bytes (accents and quotes
survive any shell), the argv is a list (no shell), the reply is read as stream-json and parsed
by `harness.parse_stream`. A multi-turn conversation is a chain of processes resumed with
`--resume <session_id>`. The stream's `total_cost_usd` is the session's running total (a
resumed process reports what the whole conversation has cost so far), while `--max-budget-usd`
limits only the process's own spend; so `ask()` returns as `cost` the process's own spend (the
difference with the session's previous total) and keeps the running total as `cost_total`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "behavior"))
import harness  # noqa: E402

# Tools a study session (or the generator) may use. No bypass of permissions: a call outside
# this list is denied and shows up in the turn's `denials`.
#
# `Bash(uv:*)` is the first token of the command the templates hand the model
# (`scaffold.build_context()["tool"]`, today `uv run --script tools/study.py`). It stays a
# literal here rather than being derived: deriving it would make this relay import the core it
# is meant to evaluate, and `build_context()` only answers with a whole normalized course
# config in hand, which the relay has no business building. `tests/test_evals_contract.py`
# asks the real source and fails the moment the two drift apart.
#
# The former `Bash(python:*)`, `Bash(python3:*)` and `Bash(py:*)` entries are gone on purpose:
# no documented path runs a Python interpreter directly any more and the kit forbids doing so,
# so a turn that reaches for one should be denied and recorded in `denials` -- which is the
# finding -- instead of quietly working and hiding the drift.
STUDY_TOOLS = ["Read", "Glob", "Grep", "Skill", "Write", "Edit", "Bash(uv:*)"]
# Everything a tool-less participant (the simulated learner, a judge) must not have.
NO_TOOLS_DENY = ["Bash", "PowerShell", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob", "Grep",
                 "WebFetch", "WebSearch", "Skill", "Task", "Agent"]


_SESSION_TOTALS: dict[str, float] = {}


def process_cost(resumed: str | None, session_id: str | None, reported: float,
                 totals: dict[str, float] | None = None) -> float:
    """This process's own spend, from the running total the stream reports for the session."""
    totals = _SESSION_TOTALS if totals is None else totals
    prior = totals.get(resumed, 0.0) if resumed else 0.0
    if session_id:
        totals[session_id] = max(reported, prior)
    return max(0.0, reported - prior)


def claude_binary() -> str:
    path = shutil.which("claude")
    if not path:
        raise SystemExit("the `claude` command was not found on PATH")
    return path


def build_argv(model: str | None = None, session: str | None = None, budget: float = 1.0,
               tools: list[str] | None = None, add_dirs: list[Path] | None = None,
               plugin_dir: Path | None = None, binary: str = "claude") -> list[str]:
    """The argv of one turn. `tools=None`: Claude Code's defaults; `tools=[]`: no tools at all."""
    cmd = [binary, "-p", "--output-format", "stream-json", "--verbose",
           "--setting-sources", "project", "--strict-mcp-config", "--max-budget-usd", f"{budget:.2f}"]
    if tools is not None:
        # The study tools run through Bash(uv:*). On Windows Claude Code also offers a
        # PowerShell tool, which the scoped list does not allow: every turn tried it first and
        # was denied (once a whole resumed turn stopped on that denial), so it is switched off.
        cmd += ["--allowedTools", *tools, "--disallowedTools", "PowerShell"] if tools             else ["--tools", "", "--disallowedTools", *NO_TOOLS_DENY]
    if model:
        cmd += ["--model", model]
    if session:
        cmd += ["--resume", session]
    for folder in add_dirs or []:
        cmd += ["--add-dir", str(folder)]
    if plugin_dir:
        cmd += ["--plugin-dir", str(plugin_dir)]
    return cmd


def ask(prompt: str, cwd: Path, model: str | None = None, session: str | None = None,
        budget: float = 1.0, timeout: int = 600, tools: list[str] | None = None,
        add_dirs: list[Path] | None = None, plugin_dir: Path | None = None,
        env_extra: dict[str, str] | None = None, scratch: Path | None = None) -> dict:
    """Run one turn and return the parsed turn (texts, tools, session_id, cost, error, denials)."""
    cmd = build_argv(model, session, budget, tools, add_dirs, plugin_dir, binary=claude_binary())
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if scratch:
        env.update(COURSECHEF_TMP=str(scratch), TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch))
    env.update(env_extra or {})
    try:
        proc = subprocess.run(cmd, input=prompt.encode("utf-8"), cwd=str(cwd), env=env, capture_output=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"texts": [], "tools": [], "session_id": session, "cost": 0.0, "error": f"timeout after {timeout}s",
                "result": "", "denials": [], "timeout": True}
    raw = proc.stdout.decode("utf-8", "replace")
    turn = harness.parse_stream(raw.split("\n"))
    turn["raw"] = raw
    turn["cost_total"] = turn["cost"]
    turn["cost"] = process_cost(session, turn["session_id"], turn["cost"])
    if proc.returncode != 0 and not turn["error"]:
        turn["error"] = f"exit {proc.returncode}: {proc.stderr.decode('utf-8', 'replace')[-300:]}"
    return turn


def claude_account() -> str:
    """Which Claude Code configuration the runs will use: `CLAUDE_CONFIG_DIR` when the caller set
    it, Claude Code's default otherwise. Every turn is a real session billed to whoever is logged
    in there, and the whole environment is handed to the child process, so the account is the
    caller's and nothing here can change it. It is reported because the alternative is finding
    out afterwards: on a machine with more than one login, a run started from the wrong shell
    spends somebody else's allowance and nothing in the output would say so."""
    return os.environ.get("CLAUDE_CONFIG_DIR") or "the default (CLAUDE_CONFIG_DIR is not set)"


def claude_version() -> str:
    try:
        proc = subprocess.run([claude_binary(), "--version"], capture_output=True, timeout=60)
        return proc.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired, SystemExit):
        return "unknown"
