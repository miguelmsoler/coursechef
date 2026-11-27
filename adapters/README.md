# Adapters

An adapter turns a generated course's data (configuration, method fragments) into the files a
particular assistant reads: its instruction file, its skills or equivalents, its maintenance
prompt. The core knows nothing about any assistant; a test enforces it.

Contract (`adapters/<name>/adapter.py`):

```python
CONFIG_DEFAULTS: dict     # merged into a drafted course.yaml (e.g. where maintenance files live)

def render(kit, course, ctx, modules, render_text) -> list[str]:
    """Write the assistant-specific files into course.root; return their relative paths.
    ctx: placeholder values built by core (course id, title, learner language, criteria list,
         protocol list, trigger phrases...). modules: enabled modules (name, dir, metadata).
    render_text(text, origin): replaces {{placeholders}} and {{>slot}} module fragments."""
```

`scaffold new` calls it once; `scaffold render --dest COURSE` calls it again after templates
change. An adapter must not write under `progress/`, `sources/` or `keys/`.

| Adapter | State |
| --- | --- |
| `claude/` | implemented: `CLAUDE.md`, `.claude/skills/<id>-<role>/SKILL.md`, `.claude/prompts/<id>-fix.md` |
| `antigravity/` | placeholder: notes on what an implementation needs |
