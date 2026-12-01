# core/ — the assistant-neutral part

Nothing in this folder knows which assistant will run the course.

| Path | What it is |
| --- | --- |
| `study.py` | Command-line entry point, run with `uv run --script`. Copied into every course as `tools/study.py`, with the PEP 723 header that course needs. |
| `coursechef/io.py` | Atomic writes, retries on sync-client locks, append, lock file, YAML/JSON, closed-pipe handling, scratch folder |
| `coursechef/config.py` | `course.yaml`: defaults, validation, the course file map |
| `coursechef/events.py` | The append-only event log: schema, validation, append, `void`/`amend`, queries |
| `coursechef/state.py` | `state.yaml`: closed schema, plan and step commands, the only writer |
| `coursechef/cards.py` | Spaced repetition replayed from events |
| `coursechef/stats.py` | Scores, criteria, error tags, triggers, calibration, generated Markdown views |
| `coursechef/planner.py` | Deterministic session plan, the daily brief, unit closing |
| `coursechef/units.py` | Unit index: validation, merge that preserves verified data, page maps, drafts |
| `coursechef/inventory.py` | Classifies a material folder; guesses roles and material type |
| `coursechef/pdf.py` | Probe, page images, text layer (pypdf + pypdfium2); pages shown in the browser |
| `coursechef/subs.py` | Subtitles to timestamped transcript |
| `coursechef/audio.py` | Audio segments with visible controls: a local browser page, else the console player (miniaudio), else the system player |
| `coursechef/deps.py` | Extras, the PEP 723 script header, finding uv, `doctor`, the guard log |
| `coursechef/maintenance.py` | Incident inbox and fix history |
| `coursechef/scaffold.py` | Course generation, `set-language`; template rendering; module and adapter loading |
| `coursechef/locale.py` | Learner-facing strings: key registry, BCP-47 check, catalogs, validation, `Messages` with English fallback |
| `locales/` | `en.yaml`, the English reference and the only catalog shipped (other languages are translated per course); copied into each course's `tools/locales/` |
| `schemas/` | The data model, documented |
| `templates/` | Guide skeleton, data-folder READMEs |

Rules for changing core: no assistant-specific text; only the standard library plus packages
declared in `deps.EXTRAS`, `pyproject.toml` and the header of `study.py`; every new command gets a test; a schema change
bumps `schema_version` and comes with a migration note in `docs/design.md`.
