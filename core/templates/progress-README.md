# progress/ — the learner's record for "{{title}}"

Everything here is **data managed by scripts**. Nothing in this folder is edited with a text
tool, by a person or by an assistant. To change or read anything, use `{{tool}} <command>`.

| File | What it is | Written by |
| --- | --- | --- |
| `events.jsonl` | Append-only log: one JSON object per line. **The single source of truth.** | `events add`, `note`, `cards add`, `cards review`, `unit close` |
| `state.yaml` | Snapshot of the learner's position and today's plan. If it disagrees with the log, the log wins. | `state`, `plan`, `step`, `next`, `unit close` |
| `journal.md`, `cards.md`, `errors.md`, `questions.md` | Readable **views** generated from the log. Editing them has no effect. | `derive` |

Structured input always goes through a UTF-8 file: write the JSON with a file-writing tool
into the `scratch_dir` reported by `{{tool}} brief` (outside the course folder) and pass
`--from FILE`. Shells strip quotes from JSON arguments and mangle here-documents.
The script assigns `id`, `t` (real local time), `session` and the current unit: never send them.
A second session on the same day gets its own session id (`2026-03-02b`), taken from its plan.

## Commands used during a session

```
{{tool}} brief                         # read-only: date, position, open plan, due cards, criteria, triggers
{{tool}} plan propose --write          # today's plan, computed deterministically, stored as a contract
{{tool}} step start|done|partial|skip N [--detail "..."]
{{tool}} events add --from FILE        # one event or a list; all-or-nothing validation
{{tool}} note KIND "text"              # journal line; KIND: session_open session_close step info decision replan interruption
{{tool}} cards due | cards answer ID | cards review ID pass|fail|conditioned | cards add --from FILE
{{tool}} stats report [--unit ID]      # criteria with official score and floor; never add by hand
{{tool}} stats report --day [DATE]     # one study day (default today), every session of it, with a day total
{{tool}} stats focus                   # special-lesson triggers and foci
{{tool}} unit show [ID] | unit list | unit close [--allow-cap]
{{tool}} unit key [ID] --exercise N    # the key of one exercise, only after the learner answered; says what comes next
{{tool}} next write                    # compute and store the next session; says whether it may be offered today
{{tool}} plan close
{{tool}} incident add --from FILE | incident none
{{tool}} derive                        # regenerate the Markdown views
{{tool}} check                         # validate everything
{{tool}} locale show | locale validate # the learner-language strings (../locale.yaml); maintenance: locale merge
```

Everything these commands say to the learner (plan steps, criterion names and details, views,
weekdays) comes from `../locale.yaml`, in the language the learner chose ({{language}}). The
event log itself is language-neutral: ids and English codes, plus free text as written.

Exit codes: 0 ok; 1 invalid usage or input; 2 target not found; 3 validation failed (nothing
was written). A case the commands do not cover is **reported as an incident**, never improvised
with a text edit.

## Event types (closed set)

Common fields added by the script: `id` (`YYYYMMDD-NNN`), `t`, `session`, `unit`. Optional on
any event: `note` (free text).

| `type` | Required fields | Optional |
| --- | --- | --- |
| `item` | `source`, `exercise`, `item`, `response` (literal, always), `key` (or null), `correct` (true/false/null) | `scores` (default true), `reason`, `tags`, `attempt` (1–3), `errors`, `segment`, `focus` |
| `aggregate` | `source`, `exercise`, `correct`, `total` (integers; e.g. words right in a dictated sentence) | `item` (the sentence number), `attempt`, `scores`, `reason`, `errors`, `segment`, `text` |
| `production` | `source`, `units` (sentences, steps or lines produced) | `errors`, `text`, `segment` |
| `rating` | `source`, `value`, `scale_max` (a self-assessment) | `segment` |
| `question` | `text`, `level` (hint level reached, 1–5), `status` (`open`/`resolved`) | `tags`, `segment` |
| `card` | `prompt` (full sentence or problem with `___` at the gap), `answer`, `origin` | `tags`, `severity` |
| `review` | `card`, `result` (`pass`/`fail`/`conditioned`: a hit after the answer was given away; it does not move the card) | |
| `note` | `kind`, `text` | |
| `session` | `steps`: list of `{kind, est_min, real_min}` (real_min null if unknown) | |
| `unit_close` | written by `unit close` | |
| `special` | `foci` (tags worked on in a special lesson) | |
| `void` | `ref` (list of ids), `reason_code`, `reason` | |
| `amend` | `ref` (one id), `changes`, `reason` | |

- `source` must be one of: {{sources_list}}.
- Tags must be one of: {{tags_list}}.
- An item with `scores: false` needs `reason`: `no_key`, `induced`, `key_seen`, `ambiguous`,
  `above_ceiling`, `open`, `tutor_help`, `step_up` or `media_defect` (the audio or image given
  was defective; it is given again and logged as `attempt` 2). It is still logged with its real
  `correct`.
- `errors` is a list of `{tag, error, form, severity}` with `severity` = `severe`, `minor` or
  `notation` (notation slips are recorded and can make a card, but never lower a score or
  trigger a special lesson). One confusion repeated in several gaps is **one** error record,
  on the first item. If an incorrect scoring item has no `errors` list, each of its `tags`
  counts as one error.
- Nothing is ever edited or deleted. A later exclusion is a `void`; a later correction is an
  `amend`.

Example file for `events add --from`:

```json
[
  {"type": "item", "source": "exercise", "exercise": "3", "item": "1", "response": "…", "key": "…", "correct": true},
  {"type": "item", "source": "exercise", "exercise": "3", "item": "2", "response": "…", "key": "…", "correct": false,
   "tags": ["<one of the course tags>"]}
]
```

## Incidents (`incident add --from FILE`)

One JSON object: `category` (`rule_unclear`, `wrong_data`, `tool_failure`, `missing_feature`,
`prompt_induced_error`, `learner_friction`, `sync_or_lock`, `silent_workaround`, `other`),
`severity` (`blocking`, `normal`, `minor`), `summary`, `evidence`, optional `suggestion`.

## Scores

`stats report` gives, for each criterion, the **official** score (items that score, highest
attempt, aggregates in place of their items) and the **floor** (official plus excluded items
with a known key and reason `induced`, `key_seen`, `ambiguous` or `tutor_help`, counted as
failures). Report the official number and mention the floor when they differ.

## Advancement criteria of this course

{{criteria_list}}

## Synced folders

Files may be locked for a moment by other programs (sync clients, antivirus scanners,
editors): the scripts retry on transient locks and write atomically. If `check` or `brief` lists a
"conflict copy", two devices wrote at once: it is merged by hand in time order by the
maintenance session, and the copy is deleted.
