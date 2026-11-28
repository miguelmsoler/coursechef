# Data model

| File in a course | Format | Source of truth? | Schema |
| --- | --- | --- | --- |
| `course.yaml` | YAML | yes: course, learner, method | [`course.md`](course.md) |
| `sources/units.yaml` | YAML, script-written | yes: what the course contains | [`units.md`](units.md) |
| `progress/events.jsonl` | JSON Lines, append-only | **yes: everything that happened** | [`events.md`](events.md) |
| `progress/state.yaml` | YAML, script-written | no: a snapshot; the log wins | [`state.md`](state.md) |
| `progress/*.md` | Markdown | no: generated views | `stats.py` |
| `<maintenance dir>/inbox.jsonl`, `history.jsonl` | JSON Lines, append-only | yes: incidents, fix history | `maintenance.py` |

Conventions: UTF-8 without BOM, LF line endings, dates `YYYY-MM-DD`, times `YYYY-MM-DD HH:MM`
in local time, identifiers as strings. Every domain that can be closed is closed (enumerations
below are exhaustive); the code is the authority (`core/coursechef/*.py`) and the tests keep
these documents honest about command names.

Why text files and not a database: `docs/design.md`, section 3.
