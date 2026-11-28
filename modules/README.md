# Domain modules

The core is subject-neutral. A module adds what one family of subjects needs, as **data and
text fragments**, not as code paths:

```
modules/<name>/
  module.yaml          summary, pip extras it needs, defaults merged into course.yaml
  fragments/<slot>.md  method text inserted into the generated instructions and skills
  claude/skills/<role>/SKILL.md   (optional) extra skill templates for the Claude adapter
  recipe/00-overview.md           (optional) what the generator reads, only for this kind of course
  examples/  schemas/             (optional) scripts a course may copy into its scripts/, and their data
```

- `module.yaml: config` is merged into the drafted `course.yaml` (lists are united; a module's
  `method.protocol` replaces the default protocol). After that, `course.yaml` is the only
  source: the generator and the learner adjust it per course.
- Fragment slots: `claude_md`, `session`, `grader`, `tutor`, `special_lesson`, `prepare`.
  A template pulls them in with `{{>slot}}`. Fragments may use the same `{{placeholders}}` as
  templates.
- `extras` are groups of pip packages declared in `core/coursechef/deps.py`. A module never
  requires a system binary, a browser plugin or a second runtime.

| Module | For | Extras | Adds |
| --- | --- | --- | --- |
| `languages` | Natural languages (textbook, audio) | `audio` (optional `speech`) | dictation, daily note, scene, interference tags; a recipe (`recipe/`, `examples/`) for synthesised audio, pronunciation and review queues |
| `stem` | Maths, physics, CS, engineering | none | problem sets, derivations, code checked by running it, explain-back |
| `video` | Lecture videos with subtitles | none | transcripts from subtitles, timed segments, prediction pauses |

Modules combine: a MOOC on algorithms uses `stem` + `video`.

## Adding a module

1. Create the folder with `module.yaml` and the fragments it needs.
2. Add a fixture and a test in `tests/test_scaffold.py` (the module must generate a valid course).
3. If it changes how a skill behaves, add a behavioural eval case (`docs/evals.md`).
