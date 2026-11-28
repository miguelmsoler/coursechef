# course.yaml

Everything specific to one course and one learner. Drafted by `scaffold draft-config` from
core defaults + module defaults + adapter defaults, adjusted by the generator, approved by the
learner, validated by `scaffold new` and by `study.py check`.

```yaml
schema_version: 1
course:
  id: linear-algebra            # lowercase slug; prefixes the skill names
  title: Linear Algebra (Strang)
  material_root: ../material    # absolute, or relative to the course folder; read-only
  material_language: en         # BCP-47 tag of the material (quoted verbatim), or null when mixed
  unit_term: {singular: chapter, plural: chapters}       # English word; the learner's is in locale.yaml
  segment_term: {singular: section, plural: sections}    # and a study section inside it
learner:
  name: Ana                     # how to address the learner
  language: es-AR               # the learning language the learner chose (BCP-47): ALL interaction
  background: "..."             # what they already know
  constraints: "..."            # time, devices, keyboard, schedule
modules: [stem, video]          # optional domain modules
module_config:                  # per-module settings, e.g. for the languages module:
  languages: {target_language: it, first_language: null}   # BCP-47; first defaults to learner.language
adapter: claude
kit_root: /path/to/coursechef    # the kit this course was generated from (written by `scaffold new`;
                                # `scaffold set-kit` records a new place); only maintenance needs it
requires: [pdf]                 # pip extras this course needs (core is implicit)
method:
  session_minutes: {min: 35, max: 45}
  unit_day_cap_factor: 2        # a unit closes "by cap" after factor x est_days.max study days
  revisit_after_close_days: [2, 7]
  protocol:                     # what a session is made of; drives `plan propose`
    daily:  [{id, label, minutes, mode}]     # every session
    study:  [{id, label, minutes, mode}]     # repeated for each section of a unit
    close:  [{id, label, minutes, mode}]     # once per unit
  srs: {intervals_days: [1, 3, 7, 21], review_cap_per_day: 10, new_cap_per_day: 10,
        retire_after_passes_at_last: 2, leech_lapses: 2}
  sources: [exercise, entry_test, production, ...]   # closed list of event sources
  criteria:                     # advancement criteria, always shown by label
    - {id: exercises, label: closed exercises, kind: ratio, sources: [exercise], threshold: 0.9, blocking: true}
    - {id: production, label: written production, kind: rubric, sources: [production], min_units: 8, max_severe: 2}
    - {id: listening, label: listening without the text, kind: rating, sources: [listening_check], min: 2, blocking: false}
  error_tags: [concept, algebra, sign, ...]          # closed list; a new tag is a method change
  strict_tags: true
  special_lesson: {tag_threshold: 3, window_units: 4, criterion_fail_streak: 2,
                   periodic_units: 2, min_days_between: 7}
maintenance: {dir: maintenance, history_file: history.md, others_file: others.md, session_name: linear-algebra-fix}
media: {pdf_viewer: null}       # or [program, args with {file} and {page}]: `media pdf` uses it
triggers: {}                  # legacy: extra trigger phrases per skill (they now live in locale.yaml)
```

- `mode`: `self` (the learner does it away from the chat) or `chat`.
- Criterion kinds: `ratio` (correct / scored items of the sources, at or above `threshold`),
  `rubric` (latest production: at least `min_units`, at most `max_severe` severe errors),
  `rating` (latest self-rating at or above `min`). `blocking: false` makes it informative.
- Labels and terms here are the English reference; what the learner reads comes from
  `locale.yaml` (schema: `locale.md`).
- Nothing personal lives anywhere else in a course or in the kit.
