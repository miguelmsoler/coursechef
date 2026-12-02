"""Claude Code adapter: renders the instruction file, the skills, the maintenance prompt and the
project hooks (`.claude/settings.json`).

Everything Claude-specific is here and in ./templates. The core never mentions
`.claude`, skills or CLAUDE.md. A different assistant gets its own adapter
exposing the same two names: CONFIG_DEFAULTS and render().
"""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"


def hook_uvs() -> list[str]:
    """Where a project hook looks for uv: the PATH first, then every place an install leaves it.

    The list itself lives in core (`deps.UV_PLACES`) and nowhere else: an adapter may read core,
    and a second hand-kept copy of it would drift -- a hook looking in the wrong place disables
    its guard in silence, which is the whole failure this guard exists to avoid."""
    from coursechef import deps
    # "$UV" first: uv exports it with its own full path, so when the hook is reached from
    # something already running under uv the answer is exact instead of a search. Unset, it
    # expands to the empty string and the loop simply moves on.
    return ["$UV", "uv", *deps.uv_shell_candidates()]

# Merged into a drafted course.yaml. `.claude/fix` matches the convention of maintenance
# sessions named `<course>-fix` that keep their history next to the project's Claude files.
CONFIG_DEFAULTS = {"maintenance": {"dir": ".claude/fix"}}

CORE_SKILLS = ["session", "grader", "tutor", "progress", "special-lesson", "prepare", "fix"]

# Project hooks: script under .claude/hooks/ -> [(event, tool matcher or None)]. Each is a
# deterministic guard for a rule that instructions alone did not hold (see the script's docstring).
HOOKS = {"feedback_first.py": [("PreToolUse", "Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell"),
                               ("Stop", None)]}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((text if text.endswith("\n") else text + "\n").replace("\r\n", "\n").encode("utf-8"))


def skill_sources(modules: list[dict]) -> dict[str, Path]:
    """role -> template path: the core skills plus the ones each enabled module adds."""
    found = {role: TEMPLATES / "skills" / role / "SKILL.md" for role in CORE_SKILLS}
    for module in modules:
        extra = module["dir"] / "claude" / "skills"
        if extra.is_dir():
            for folder in sorted(p for p in extra.iterdir() if (p / "SKILL.md").exists()):
                found[folder.name] = folder / "SKILL.md"
    return found


def render(kit: Path, course, ctx: dict, modules: list[dict], render_text) -> list[str]:
    """Write CLAUDE.md, .claude/skills/<id>-<role>/SKILL.md and the maintenance prompt."""
    root: Path = course.root
    course_id = ctx["id"]
    written: list[str] = []
    sources = skill_sources(modules)
    rows = []
    for role, template in sources.items():
        name = f"{course_id}-{role}"
        triggers = ctx.get(f"triggers.{role}", "")
        local = dict(ctx, skill_name=name, triggers=triggers)
        text = _render_with(render_text, template, local, ctx)
        _write(root / ".claude" / "skills" / name / "SKILL.md", text)
        written.append(f".claude/skills/{name}/SKILL.md")
        summary = _frontmatter_value(text, "description").split(". ")[0].strip('" ')
        rows.append(f"| `{name}` | {summary} | {triggers} |")
    ctx["skills_table"] = "\n".join(["| Skill | What it does | Typical phrases |", "| --- | --- | --- |", *rows])
    _write(root / "CLAUDE.md", render_text(_read(TEMPLATES / "CLAUDE.md"), str(TEMPLATES / "CLAUDE.md")))
    written.append("CLAUDE.md")
    prompt = f".claude/prompts/{ctx['fix_session']}.md"
    _write(root / prompt, render_text(_read(TEMPLATES / "prompts" / "fix.md"), "prompts/fix.md"))
    written.append(prompt)
    written += render_hooks(root)
    return written


def render_hooks(root: Path) -> list[str]:
    """Copy the hook scripts and register them in .claude/settings.json, keeping whatever else the
    file holds (permissions, other hooks): only the entries that run our scripts are replaced.

    Both fields on the entry exist to keep a guard that cannot run from being a silent one. A hook
    that hits its timeout is cancelled, its output dropped and the call let through, so the shell
    dies before `off()` can write the line that `doctor` and `brief` report: the course then looks
    guarded when it is not. 60 s, not the 10 s of when the command was `exec python "$f"` and
    resolved nothing: every call now goes through `uv run --script`, and the first one on a
    machine downloads CPython -- 12.2 s measured in a clean Debian container, against 0.02-0.06 s
    once uv's cache is warm. A cold start is almost all download, so a link several times slower
    (or a Windows antivirus scanning the new binary) still fits, while 10 s did not. It is not
    free either: the timeout is how long the learner waits before their call goes on, which is why
    it is 60 and not 600, and it is paid once per machine.

    `shell: "bash"` because a shell-form command runs under PowerShell on a Windows machine with
    no Git Bash, and `d="${CLAUDE_PROJECT_DIR:-.}"` is not PowerShell: the hook would die on a
    code that is neither 0 nor 2, the call would go through unguarded, and `off()` would not run
    either -- the same traceless window, on the one platform where the guard is certainly off.
    This names the problem; it does not close it. The docs do not say what an explicit "bash" does
    when Git Bash is absent, and finding out takes a real Windows machine (a known pending)."""
    written = []
    for script in HOOKS:
        _write(root / ".claude" / "hooks" / script, _read(TEMPLATES / "hooks" / script))
        written.append(f".claude/hooks/{script}")
    path = root / ".claude" / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    hooks = settings.setdefault("hooks", {})
    for script, registrations in HOOKS.items():
        ours = f".claude/hooks/{script}"
        for event, matcher in registrations:
            entries = [e for e in hooks.get(event) or []
                       if not any(ours in str(h.get("command", "")) for h in e.get("hooks") or [])]
            entry = {"matcher": matcher} if matcher else {}
            entry["hooks"] = [{"type": "command", "command": hook_command(ours), "timeout": 60,
                               "shell": "bash"}]
            hooks[event] = entries + [entry]
    # The learner answers cards and exercises by typing in the chat, and the assistant's prompt
    # suggestion completes from what that same person typed before: on the second review of a
    # card it offers them their own earlier answer, which they accept with one key. The card is
    # given away and recorded as a clean hit, so the deck learns the opposite of the truth and
    # nothing in the data shows it. Off in the course's own folder; nobody's machine is touched.
    settings["promptSuggestionEnabled"] = False
    _write(path, json.dumps(settings, ensure_ascii=False, indent=2))
    written.append(".claude/settings.json")
    return written


# Appended to <course>/<deps.GUARD_LOG> whenever a guard could not run or failed on its own
# plumbing, so `study.py doctor` reports it afterwards and fails. The name is core's and is read
# from there, never copied: core is what reads that file back, and a second hand-written copy of
# the name would drift the day one of them changed -- the hook would then write where nobody
# looks, which is the silent failure this guard exists to avoid.
def guard_log_name() -> str:
    from coursechef import deps
    return deps.GUARD_LOG
GUARD_OFF = "the feedback-first guard did NOT run"


def guard_mark() -> str:
    """The marker the hook prints on stderr when it genuinely decides to block, read out of the
    script itself so the script and the command that reads it cannot drift."""
    found = re.search(r'(?m)^MARK = "([^"]+)"', _read(TEMPLATES / "hooks" / "feedback_first.py"))
    if not found:
        raise ValueError("feedback_first.py no longer defines MARK: the hook command needs it to "
                         "tell a real block from a plumbing failure")
    return found.group(1)


def hook_command(script: str) -> str:
    """Shell command for a project hook: find uv, run the script through it, and translate the
    result into the two exit codes Claude Code understands.

    The translation is the point. `uv run` answers 2 for any usage error of its own -- a script
    path that does not resolve, a flag a future uv renames, no arguments at all -- and 2 from a
    PreToolUse hook means "block this tool call". Passed through, a plumbing mistake would
    reject every Write, Edit and Bash call with no way to keep working: a guard that fails
    closed and loud, which is worse than the one that failed open and quiet. The script's own 2
    is indistinguishable from uv's by the code alone, so what tells them apart is stderr: only
    an exit 2 whose stderr carries the guard's own marker blocks. Everything else lets the call
    through (exit 0) and is written to the course's guard log, which `doctor` then reports and
    fails on: the exit code decides blocking, the log decides visibility, and neither of them
    does both. An empty CLAUDE_PROJECT_DIR falls back to the working folder.
    """
    uvs = " ".join('"%s"' % place for place in hook_uvs())
    return (
        'd="${CLAUDE_PROJECT_DIR:-.}"; f="$d/' + script + '"; v=; '
        # 1. uv itself: the PATH first, then every place an install leaves it
        'for u in ' + uvs + '; do command -v "$u" >/dev/null 2>&1 && { v="$u"; break; }; done; '
        # the guard log, plus a line on stderr for whoever reads the debug output
        "off() { printf '%s %s (%s)\\n' \"$(date +%Y-%m-%dT%H:%M:%S 2>/dev/null)\" "
        '"' + GUARD_OFF + '" "$1" >> "$d/' + guard_log_name() + '" 2>/dev/null; '
        'echo "' + GUARD_OFF + ': $1. This call ran unguarded; run doctor." >&2; }; '
        # 2. no uv, or no script: never block
        '{ [ -n "$v" ] && [ -f "$f" ]; } || { off "no uv found, or no $f"; exit 0; }; '
        # 3. run it, keeping stdout for Claude Code and capturing stderr to look at. The `3>&1`
        # belongs to an outer group, not to the one inside the substitution: inside, fd 3 is the
        # capture pipe itself, so stdout would be captured along with stderr and never reach
        # Claude Code -- which is how a PreToolUse hook allows or denies with a reason, or adds
        # context. The guard prints nothing on stdout today; the day it does, it must arrive.
        '{ e=$({ "$v" run --script "$f" 2>&1 1>&3 3>&-; }); c=$?; } 3>&1; '
        '[ -n "$e" ] && printf ' + '"%s\\n"' + ' "$e" >&2; '
        # 4. the only path that blocks: exit 2 carrying the guard's own marker
        # the marker comes out of the guard script (guard_mark), so it is quoted for the shell
        # rather than assumed quote-free: a marker holding a `'` would otherwise end the quoted
        # word and leave a syntax error here -- a command that never blocks anything.
        '[ "$c" = 2 ] && printf \'%s\' "$e" | grep -qF ' + shlex.quote(guard_mark()) + ' && exit 2; '
        # 5. any other failure is plumbing: let the call through, and record that the guard was off
        '[ "$c" = 0 ] || off "$v exited $c without the message the guard prints when it blocks"; '
        # 6. the script let the call through
        'exit 0')


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


def _render_with(render_text, template: Path, local: dict, ctx: dict) -> str:
    """Render with two extra per-skill placeholders without the core knowing about them."""
    # {{triggers}} only appears inside the single-quoted YAML description: double any apostrophe
    text = _read(template).replace("{{skill_name}}", local["skill_name"]).replace(
        "{{triggers}}", local["triggers"].replace("'", "''"))
    return render_text(text, str(template))


def _frontmatter_value(text: str, key: str) -> str:
    for line in text.split("\n")[1:]:
        if line.strip() == "---":
            break
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip()
    return ""
