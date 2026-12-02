# Claude Code adapter

Renders, into a generated course:

| File | From |
| --- | --- |
| `CLAUDE.md` | `templates/CLAUDE.md` + the modules' `claude_md` fragments |
| `.claude/skills/<id>-session/SKILL.md` and `-grader`, `-tutor`, `-progress`, `-special-lesson`, `-prepare`, `-fix` | `templates/skills/<role>/SKILL.md` + the matching module fragments |
| `.claude/skills/<id>-<role>/SKILL.md` for skills a module adds | `modules/<m>/claude/skills/<role>/SKILL.md` |
| `.claude/prompts/<id>-fix.md` | `templates/prompts/fix.md` |
| `.claude/hooks/feedback_first.py` and its entries in `.claude/settings.json` (other settings in that file are kept) | `templates/hooks/feedback_first.py`, registered by `adapter.HOOKS` |
| `promptSuggestionEnabled: false` in `.claude/settings.json` | `adapter.render_hooks`: the suggestion completes from what the learner typed before, so on a card's second review it offers them their own earlier answer |

The hook enforces "feedback first, then the record": once a key is read in a turn (`unit key`,
`cards answer`), the first writes or recording calls before any reply text are blocked, with the
instruction to reply with the correction; and the turn cannot stop until the record is made.
It exists because instructions alone did not hold: the evaluated model drafted the correction in
its thinking (never shown) and only reported the record (`evals/behavior/cases/grader-feedback-first.yaml`).
It fails open and blocks a bounded number of times, so it can never cost the learner a record.

Conventions of the skill templates:

- Frontmatter `name` is `{{skill_name}}`; `description` is a single-quoted YAML string that
  says what the skill does **and when to use it**, and embeds `{{triggers}}`: the phrases the
  learner says: the course's `locale.yaml` phrases (learning language) followed by the English
  ones, so routing works either way.
- Every skill states the learner's language and calls `{{tool}}` (`uv run --script tools/study.py`) for
  all state, logging, scoring and lookups. Tests fail on text-edit instructions and on any
  mention of a command that does not exist.
- Module text enters through slots: `{{>session}}`, `{{>grader}}`, `{{>tutor}}`,
  `{{>special_lesson}}`, `{{>prepare}}`, and `{{>claude_md}}` in the instruction file.

The generator itself is not here: it is the plugin skill `skills/course-generator/` at the
repository root, because it is installed once per user, not rendered per course.
