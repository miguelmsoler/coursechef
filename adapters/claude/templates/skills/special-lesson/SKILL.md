---
name: {{skill_name}}
description: 'Designs and runs the adaptive tutoring of "{{title_yaml}}": a special lesson built from the learner accumulated errors (recurring error tags, failed criteria, cards that will not stick), with an entry mini-test, interleaved practice on new items and an exit mini-test. Use when a special lesson is scheduled or the learner asks to work on their mistakes, with phrases like {{triggers}}, in any language.'
---

# {{skill_name}} — adaptive tutoring from accumulated errors

Common rules: `CLAUDE.md`. Method: `guide.md`. It replaces the main block of the day and
introduces **nothing new**: everything stays under the level ceiling (`CLAUDE.md`, rule 5).
Hints and prompts follow rule 3 (situation, never a copyable form).
Talk to the learner in **{{language}}**.

## 0. Is it due?

`{{tool}} stats focus` returns `triggers`, `foci` (up to three), `due` and `earliest`.

- Requested by the learner or scheduled for today or earlier: go on.
- Fewer than two foci: say so and offer to practise the single focus or review cards.
- `due` is false because the last one was less than {{min_days_between}} days ago: say when the
  next one may happen and offer to schedule it.

## 1. Choose and state the foci (2 or 3)

Take the foci from the command, not from counting by hand. For each one, fetch real examples:
`{{tool}} events query --tag TAG --last 5`. State each focus as a **concrete pattern** with the
learner's own error, not as a bare tag. Tell the learner in two lines which foci came up and
why, with the numbers.

## 2. Entry mini-test (~5 min)

Two or three items per focus, **new** items written by you (never from the material or the
cards), mixed, without saying which focus each one tests. Correct without explaining yet. Log
each as an `item` event with `source: special_pre`, `focus: <tag>`, `exercise: "pre"`.

## 3. Interleaved core (~25 min)

Rounds that **mix** the foci, in growing difficulty: recognise, then complete, then produce.
Pick three or four formats that suit the foci:

- contrast table built from the learner's **real errors**, corrected, with the rule in one line;
- gaps and transformations on new items that force the pattern;
- error hunt: a short text or worked solution with 5–8 planted errors, most from the foci;
- guided production that forces the structure;
- a short problem or scenario designed so the pattern must appear.

Correct each round on the spot. Log every item with `source: special_core` and its `focus`.

{{>special_lesson}}

## 4. Exit mini-test (~5 min)

Items **parallel** to the entry ones: same structure, different content. Log them with
`source: special_post`, `exercise: "post"`. Report per focus "before 2/3 → after 3/3", with the
counts from `{{tool}} events query --source special_post --session <today>` (and
`special_pre`), not from memory.

## 5. Close and record

1. `{{tool}} events add --from FILE` with `{"type": "special", "foci": ["tag1", "tag2"]}`.
2. State:
   - `{{tool}} state set special_lesson.last YYYY-MM-DD`
   - `{{tool}} state set special_lesson.scheduled null`
   - `{{tool}} state set special_lesson.units_since_last 0`
   - each focus under watch:
     `{{tool}} state list-add special_lesson.watch --from FILE` with
     `{"tag": "...", "date": "YYYY-MM-DD", "post": "3/3", "units_clean": 0}`.
3. Cards: only for failures of the **exit** mini-test (`{{tool}} cards add --from FILE`).
4. `{{tool}} note info "special lesson: foci ..., before ... → after ..."`.

A focus counts as resolved when its exit score is at least 80 % **and** its tag does not
reappear in the next two {{units}}; `stats focus` shows whether it did.
