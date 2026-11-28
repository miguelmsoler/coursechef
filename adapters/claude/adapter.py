"""Claude Code adapter: renders the instruction file, the skills, the maintenance prompt and the
project hooks (`.claude/settings.json`).

Everything Claude-specific is here and in ./templates. The core never mentions
`.claude`, skills or CLAUDE.md. A different assistant gets its own adapter
exposing the same two names: CONFIG_DEFAULTS and render().
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"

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
    written += render_hooks(root, python=ctx.get("tool", "python").split()[0])
    return written


def render_hooks(root: Path, python: str = "python") -> list[str]:
    """Copy the hook scripts and register them in .claude/settings.json, keeping whatever else the
    file holds (permissions, other hooks): only the entries that run our scripts are replaced."""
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
            entry["hooks"] = [{"type": "command", "command": hook_command(python, ours), "timeout": 10}]
            hooks[event] = entries + [entry]
    _write(path, json.dumps(settings, ensure_ascii=False, indent=2))
    written.append(".claude/settings.json")
    return written


# Interpreters a hook tries after the configured one: `python` is missing on some systems (only
# `python3`), or is a placeholder that does not run; the shared environment's interpreter is
# always there once `study.py setup` has run.
HOOK_PYTHONS = ("python3", "$HOME/.coursechef/venv/Scripts/python.exe", "$HOME/.coursechef/venv/bin/python")


def hook_command(python: str, script: str) -> str:
    """Shell command for a project hook that fails open: an empty CLAUDE_PROJECT_DIR falls back
    to the working folder, and a missing script lets the call through (exit 0) instead of
    Python's exit 2, which Claude Code would read as "block every call". It runs the script with
    the first interpreter that works; with none, it lets the call through too."""
    candidates = " ".join(f'"{p}"' for p in dict.fromkeys((python, *HOOK_PYTHONS)))
    return (f'f="${{CLAUDE_PROJECT_DIR:-.}}/{script}"; [ -f "$f" ] || exit 0; '
            f'for p in {candidates}; do "$p" -c "" >/dev/null 2>&1 && exec "$p" "$f"; done; exit 0')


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
