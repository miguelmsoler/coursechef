# core/ — the assistant-neutral part

Nothing in this folder knows which assistant will run the course.

| Path | What it is |
| --- | --- |
| `study.py` | Command-line entry point. Copied into every course as `tools/study.py`. Runs under `python -I`. |
| `studykit/io.py` | Atomic writes, retries on sync-client locks, append, lock file, YAML/JSON, closed-pipe handling, scratch folder |
| `studykit/config.py` | `course.yaml`: defaults, validation, the course file map |
| `studykit/events.py` | The append-only event log: schema, validation, append, `void`/`amend`, queries |
| `studykit/state.py` | `state.yaml`: closed schema, plan and step commands, the only writer |
| `studykit/cards.py` | Spaced repetition replayed from events |
| `studykit/stats.py` | Scores, criteria, error tags, triggers, calibration, generated Markdown views |
| `studykit/planner.py` | Deterministic session plan, the daily brief, unit closing |
| `studykit/units.py` | Unit index: validation, merge that preserves verified data, page maps, drafts |
| `studykit/inventory.py` | Classifies a material folder; guesses roles and material type |
| `studykit/pdf.py` | Probe, page images, text layer (pypdf + pypdfium2); pages shown in the browser |
| `studykit/subs.py` | Subtitles to timestamped transcript |
| `studykit/audio.py` | Audio segments with visible controls: a local browser page, else the console player (miniaudio), else the system player |
| `studykit/deps.py` | Extras, `doctor`, `setup`, the shared environment |
| `studykit/maintenance.py` | Incident inbox and fix history |
| `studykit/scaffold.py` | Course generation, `set-language`; template rendering; module and adapter loading |
| `studykit/locale.py` | Learner-facing strings: key registry, BCP-47 check, catalogs, validation, `Messages` with English fallback |
| `locales/` | `en.yaml`, the English reference and the only catalog shipped (other languages are translated per course); copied into each course's `tools/locales/` |
| `schemas/` | The data model, documented |
| `templates/` | Guide skeleton, data-folder READMEs |

Rules for changing core: no assistant-specific text; only the standard library plus packages
declared in `deps.EXTRAS` and `pyproject.toml`; every new command gets a test; a schema change
bumps `schema_version` and comes with a migration note in `docs/design.md`.
