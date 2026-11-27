# progress/state.yaml

A snapshot that makes sessions resumable. Written only by `study.py` (`state`, `plan`, `step`,
`next`, `unit close`): each command loads the file under a lock, validates it, applies one
change, validates the whole document again and replaces the file atomically. Unknown fields are
rejected. If the state and the log disagree, the log wins.

```yaml
schema_version: 1
unit_current: "03"              # unit id, or null when the course is finished
phase: study                    # study | close | review | done
segment_current: "3.2"          # derived from what is left of the protocol
protocol_done: ["study/3.1/input", "study/3.1/exercises"]   # protocol steps finished in this unit
unit_started: "2026-03-02"
unit_days: ["2026-03-02", "2026-03-03"]     # study days used by this unit (for the day cap)
step_in_progress: null          # or {n, name, started, detail}
session_plan:                   # today's contract, or null
  date: "2026-03-03"
  session: "2026-03-03"         # the session id its events get; 2026-03-03b for a later session that day
  proposed: "19:05"
  status: open                  # open | replanned | closed
  est_min: 40
  steps:
    - {n: 1, what: "review 4 due card(s): C003, C007, ...", min: 4, kind: cards, status: done}
    - {n: 2, what: "chapter 03 «…», section 3.2 «…»: read …", min: 20, kind: protocol,
       status: in_progress, ref: {key: study/3.2/input, step: study/3.2/input, mode: self}}
  interruptions: []
next_session: null              # or {computed, for, steps, assumptions}, written at closing time
criteria_pending: []            # [{criterion, detail, retry, unit}]: written by `unit close` when it refuses
review_queue: []                # [{unit, date, kind}] closed units to revisit
deferred_units: []              # [{unit, missing}] closed by cap, to retake
special_lesson: {scheduled: null, last: null, units_since_last: 0, watch: []}
modules: {}                     # one free namespace per domain module
updated: "2026-03-03"
```

- Step `status`: `pending`, `in_progress`, `partial`, `done`, `skipped`. Step `kind`: `cards`,
  `protocol`, `review`, `special_lesson`, `daily`, `other`.
- A plan created after a plan of the same day was closed is a later session of that day: its
  `session` gets the next letter, it leaves out the `daily` steps (once a day), and the daily
  review cap counts the cards already reviewed that day. A `--replace` re-plan keeps the session.
- A revisit step (`kind: review`, `ref: {revisit, date}`) leaves `review_queue` when it is done.
- The only valid next step is the first one not `done` or `skipped`; `step start` on any other
  is refused. A different plan requires `plan create --replace`, which records a `replan` note.
- `state set` accepts only: `phase`, `segment_current`, `unit_current`,
  `special_lesson.scheduled`, `special_lesson.last`, `special_lesson.units_since_last`,
  `modules.*`. Lists editable with `state list-add` / `list-remove`: `criteria_pending`,
  `review_queue`, `deferred_units`, `special_lesson.watch`.
