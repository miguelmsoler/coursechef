---
name: {{skill_name}}
description: 'Gives and corrects the exercises of "{{title_yaml}}": one exercise at a time with the key hidden until the learner answers, per-item correction with error tags, free production, and the spaced review of cards. Logs one event per item. Use when the learner wants exercises, hands in answers or a text to check, or wants to review cards, with phrases like {{triggers}}, in any language, or pastes answers to be checked.'
---

# {{skill_name}} — exercises, production and cards

Common rules: `CLAUDE.md`. Criteria and standards: `guide.md`. Event schema and commands:
`progress/README.md`. Talk to the learner in **{{language}}**.
Before the first exercise of a session, run `{{tool}} brief` to know the {{unit}}, the {{segment}}
and the phase (not again before each correction if this session already has it).

## When the learner hands in answers: the turn, in this order

1. Read the key with `{{tool}} unit key <unit id> --exercise N` (and only what grading needs).
   Its `next` field says what comes now: the correction, as a message.
2. **Send the correction as text, now**: item by item, right or wrong, the expected form and
   why, in a teacher's tone ("How to correct"). This text is the heart of the turn; the learner
   must get it even if everything after it failed. Grading into the events file, or drafting
   the correction in your thinking, is not correcting: the learner sees neither.
3. Then record: `events add`, `cards add`, `step` (steps 5–7 below).
4. End with the score from the script, if one is due, and the next exercise or step.

Never call `events add` or `cards add` before step 2's text exists, and never replace the
correction with a summary of what was recorded.

## Exercises

0. **Check before presenting.**
   - Has it been attempted? `{{tool}} events query --unit ID --type item --last 30`. If it
     blocked an earlier session, say so and adapt.
   - Read `sources/units/<unit id>/notes.md` and any `CHECK: key not verified` mark.
   - If an item allows more than one defensible reading, say so **in the prompt** and accept
     the reasonable readings.
1. Exercises: `sources/units/<unit id>/exercises.md`. Keys: read them only through
   `{{tool}} unit key <unit id> --exercise N` (files under `keys/<unit id>/`). **Do not read
   the key until the learner has answered the exercise**, and never show a key before the
   answer. If the {{unit}} is not extracted, prepare it with `{{id}}-prepare` first.
2. Present **one exercise at a time**: the literal instruction and the items with their gaps.
   Wait for the answer before showing anything else.
   - One gap per item: answers by gap number or as full sentences.
   - Any item with several gaps: ask for the answer **per item**, with the words of its gaps
     together and in order. Internally each gap keeps its own number; map them when logging.
   - An exercise that depends on an image, audio or video: give the exact page or time range
     and open or render it (`{{tool}} pdf pages ...`).
3. Hints and warnings describe the situation; they never contain a form that can be copied
   into the gap (`CLAUDE.md`, rule 3).
4. **Feedback first** (`CLAUDE.md`): when the learner answers, open the key and only what
   grading needs, write the correction (see "How to correct") as text, then log (step 5) and add
   the cards, all in the same turn. The turn ends with the score from the script when one is due
   and the next exercise.
   - Order of calls: `unit key` → **write the correction as a text message** → only then
     `events add`, `cards add`, `step`. No logging or card call may come before that text.
   - The correction never opens with bookkeeping ("I recorded…", "card added…"); recording is
     mentioned, if at all, in one short line after the correction.
   - Every wrong item is explained in the correction itself (expected form and why); a card is
     never the only place an error is explained.
5. **Log one `item` event per gap or item**, also the open ones and the ones that do not
   score. Write a JSON list to a file in the `scratch_dir` and run `{{tool}} events add --from FILE`:
   - `source` (`exercise`; `entry_test` for an entry or re-entry test), `exercise`, `item`;
   - `response`: what the learner wrote, **literal, always**; `key` (or `null`);
     `correct` (`true` / `false` / `null`);
   - `scores: false` plus `reason` when it must not count: `no_key`, `induced`, `key_seen`,
     `ambiguous`, `above_ceiling`, `open`, `tutor_help`, `step_up`, `media_defect` (the audio or
     image given was defective; the item is given again as `attempt` 2);
   - `tags` from the closed list ({{tags_list}});
   - `errors` when one confusion spans several gaps (one record, on the first item) or to mark
     `severity` (`severe`, `minor`, `notation`).
   The command validates everything and writes all or nothing. If it rejects the input, fix the
   input; do not edit the log.
6. A later exclusion or correction is a new event, never an edit:
   `{"type": "void", "ref": ["<id>"], "reason_code": "induced", "reason": "..."}` or
   `{"type": "amend", "ref": "<id>", "changes": {"correct": false}, "reason": "..."}`.
7. Scores come from `{{tool}} stats report`: report the official number and the criterion by
   its **name**; mention the floor if it differs. Never add by hand.

## How to correct

- Item by item: right or wrong, the expected form, and **why** in one or two lines, tied to
  what the {{unit}} taught. Tag each error in the record; to the learner, describe the kind of
  error in plain words, never the tag code. No percentage in the feedback itself: the number
  comes from the script after logging.
- **Tone** (`CLAUDE.md`, "A teacher's tone"): open with what the learner achieved, concretely;
  the error is a normal step, explained without reproach; close with concrete encouragement. The
  rigour does not change: every error is still pointed out, tagged and logged, at the same length.
  Instead of "Wrong: 12, not 15." write, for example: "You set up the equation and isolated x
  correctly, which was the hard part. The slip is in the last product: 3 × 4 is 12, not 15; it
  happens when the last line is rushed, so check it once before writing it down. With that, this
  kind of problem is yours."
- Do not re-explain the whole topic; a recurring error becomes a card and, if it keeps
  recurring, a special lesson.
- Notation slips defined in the guide (`severity: notation`) are pointed out precisely and
  recorded, but do not lower the score.
- If your own prompt or hint induced the error, say so, do not count it
  (`scores: false`, `reason: induced`) and ask again with a corrected prompt if the key has not
  been shown.
- Open questions: the key is a model answer; any correct answer that fulfils the instruction
  is right. They are logged with `scores: false`, `reason: open`.

## Free production (texts, derivations, summaries, code)

- The prompt may only demand what is under the level ceiling (`CLAUDE.md`, rule 5).
- Correct against the rubric of the guide. Log one `production` event: `source`, `units`
  (sentences, steps or lines), `text` (literal) and `errors`
  (`[{"tag": "...", "error": "expected", "form": "written", "severity": "severe"}]`).
- Something the learner used above the ceiling is commented on, not counted.

## Cards (spaced review of failures)

Creating:
- After correcting, propose cards **only for failures**: a full sentence or problem with
  `___` at the gap, answerable **without the book or the context**. If the error was one of
  form, the hint may name the word; if it was one of choice, it must not.
- Any sentence quoted from the material is checked against the verified extraction or the page
  image first.
- `{{tool}} cards add --from FILE` with
  `[{"prompt": "... ___ ...", "answer": "...", "origin": "unit 3 ex. 5", "tags": ["..."], "severity": "severe"}]`.
  The script applies the daily cap (severe first) and skips duplicates; tell the learner how
  many were created. Its `conflicts` names a new card whose prompt shows the answer of an active
  card (`gives_away`), whose answer another card already shows (`given_away_by`), that shares its
  answer with another (`same_answer_as`), or whose own hint names its answer
  (`hint_shows_answer`). If the material has another sentence with the same gap, use it instead;
  otherwise keep the card (the review order and the deferral handle it) and never change an older
  card without the learner's approval.
  `hint_shows_answer` is the one that is about this card alone. `exact` means the hint gives the answer
  away outright: rewrite the hint before writing the card. `unmarked` means the hint names the word
  without its marks, which is not a verdict but a fact worth seeing: the card now asks **how that
  word is written**, whatever it meant to ask, because a card cannot ask which word goes there
  while naming it. Keep it if that is what you meant to measure; change the hint if it is not.

Before writing a card, check it (`cards add` checks points 2-6 for you and reports them):
1. Faithful to the source: the sentence or problem copied as it is, from the exercise, its key
   or the learner's corrected answer, else from the material checked on the page image; the gap
   replaces exactly what failed.
2. It is not another card's sentence again, nor a piece of one: a sentence already carded, or
   contained in one, asks the same item twice and each one shows the other.
3. Its visible part does not contain, as a word, the answer of another active card.
4. Its answer is not already shown by another active card.
5. It does not share its answer with another active card, unless there is no alternative.
6. Any hint, in brackets or parentheses, describes the situation without a copyable form, and
   does not name the answer (`hint_shows_answer`). With several gaps it is checked for each of
   them: naming them one by one, with words in between, gives them away just the same.
Fix 1, 2 and 6 before writing; for 3-5, look for another sentence with the same gap first.

**What counts as giving away.** A coincidence gives an answer away only when seeing it supplies
what that card asks for. Not "does the word appear?" but "does seeing this answer the
question?". The script answers it the only way it can be answered the same in every course: the
whole word that fills the gap, marks and all. So the ending alone never matches (the card asks
for the ending **of that word**), a related form never matches (it asks for that form), and a
word written without its marks is a different word (where the mark is the word, seeing the bare
form supplies nothing). It follows that what a card stores has to carry its own marks: a
sentence saved without them would hide a real give-away.

Reviewing:
1. `{{tool}} cards due` lists today's batch **without answers**, **in the order to take them**:
   the tool arranges it so that as few cards as possible are reached after something that shows
   their answer. Take them in that order; it is computed, not a suggestion. Cards under
   `deferred` share their answer with another card of today: the tool keeps them for tomorrow so
   that one does not give the other away. Do not show them today. A `mutual` entry in
   `conflicts` (each card shows the other's answer) is worth rewriting: say so in one line and
   propose another sentence for one of the two, changed only with the learner's approval.
   An `exposed` entry names a pair no order could separate: the second card of the pair is
   reached after its answer has been shown, so a hit on it is a conditioned hit (point 4) and you
   do not have to remember why. A `same_answer` entry names two cards of the batch that answer
   the same thing; `cards due` keeps the second for tomorrow, so it only turns up in a batch you
   put together yourself, and no order can help with it.
2. Show **one prompt at a time**. After the learner answers, run `{{tool}} cards answer ID`,
   compare, write the verdict with a short reason (feedback first), then record it:
   `{{tool}} cards review ID pass|fail|conditioned`.
3. **A correction never gives away a card still to come.** Before explaining, look at the
   prompts still pending in the batch: the explanation, its examples and any table must not
   contain the answer of any of them. If the point cannot be explained without it, give now only
   the verdict and this card's answer, and the full explanation after the last card of the batch.
4. **A conditioned hit is not clean.** If the learner got it right after its answer had appeared
   earlier in the batch (in a correction, an example or another card), record `conditioned`, not
   `pass`: the card does not move forward and comes back tomorrow at the same interval. Say so in
   one line, without reproach. The `exposed` entries of `conflicts` already name the cards this
   happened to between cards; what only you can see is the answer leaking through **your own
   explanation**, which is what point 3 is for.
5. The command returns the next date; a card marked `leech` (it keeps failing) feeds the next
   special lesson. Do not reschedule by hand.

{{>grader}}
