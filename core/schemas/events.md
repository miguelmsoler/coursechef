# progress/events.jsonl

One JSON object per line, appended by `study.py` only. Never edited, never reordered.

Envelope (added by the script): `id` (`YYYYMMDD-NNN`, unique), `t` (`YYYY-MM-DD HH:MM`, real
local time, never earlier than the previous line), `type`, `session` (`YYYY-MM-DD`, with a
letter suffix for a later session the same day: `2026-03-02b`; the default is the session of
today's plan), `unit` (where it applies). Optional: `note`.

| `type` | Required | Optional | Meaning |
| --- | --- | --- | --- |
| `item` | `source`, `exercise`, `item`, `response`, `key`, `correct` | `scores`, `reason`, `tags`, `attempt`, `errors`, `segment`, `focus` | one gap or item of an exercise, with the learner's literal answer |
| `aggregate` | `source`, `exercise`, `correct`, `total` | `item`, `attempt`, `scores`, `reason`, `errors`, `segment`, `text` | a subtotal without per-item detail (words of a dictated sentence); replaces the items of that exercise in scores; with `item`, the highest `attempt` of that item counts, and only if it scores |
| `production` | `source`, `units` | `errors`, `text`, `segment` | free production (text, derivation, explanation), judged by a rubric |
| `rating` | `source`, `value`, `scale_max` | `segment` | a self-assessment |
| `question` | `text`, `level`, `status` | `tags`, `segment` | a doubt and the hint level reached (1–5); `status`: `open`, `resolved` |
| `card` | `prompt`, `answer`, `origin` | `card`, `tags`, `severity` | a review card born from a failure; `prompt` contains `___`; id `C001…` assigned by the script |
| `review` | `card`, `result` | | `pass`, `fail` or `conditioned` (a hit after the answer was given away earlier in the batch: no step forward, no lapse, due again the next day) |
| `note` | `kind`, `text` | | journal line; `kind`: `session_open`, `session_close`, `step`, `info`, `decision`, `replan`, `interruption` |
| `session` | `steps` | | `[{kind, est_min, real_min}]`, for calibrating estimates |
| `unit_close` | `result`, `criteria` | | written by `unit close`; `result`: `advance`, `cap`, `remedial` |
| `special` | `foci` | | a special lesson took place on these tags |
| `void` | `ref`, `reason_code`, `reason` | | the referenced items stop scoring |
| `amend` | `ref`, `changes`, `reason` | | field corrections to one earlier event (`id`, `t`, `type` excluded) |

- `scores` (default true): whether the item enters percentages. `scores: false` requires
  `reason`: `no_key`, `induced`, `key_seen`, `ambiguous`, `above_ceiling`, `open`,
  `tutor_help`, `step_up`, `media_defect` (the audio or image given was defective: the item is
  given again and logged with a higher `attempt`). The item is still logged with its real `correct`.
- `errors`: `[{tag, error, form, severity, counts}]`; `severity`: `severe`, `minor`,
  `notation`. Notation errors do not count toward tag triggers unless `counts: true`.
- `exercise`, `item` and `card` are stored as text ("1", not 1).
- Unknown fields, sources, tags (when `strict_tags`) and types are rejected; a batch is written
  entirely or not at all.

Derived from the log, never stored: the official score and the floor of each criterion, error
tag counts in a window of units, special-lesson triggers and foci, each card's schedule, median
real versus estimated minutes, and the Markdown views.
