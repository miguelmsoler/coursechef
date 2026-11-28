---
name: {{skill_name}}
description: 'Runs the study sessions of "{{title_yaml}}": reads the state, proposes the plan of the day, accompanies it step by step, records progress, closes the session and the {{unit}}, and reports incidents to maintenance. Use when the learner asks what to study or wants to start, resume, continue or finish a session or a step, with phrases like {{triggers}}, in any language.'
---

# {{skill_name}} — plan of the day, step-by-step session, closing

Common rules: `CLAUDE.md` (language, how to write to the learner, division of labour).
Method: `guide.md`. Commands and data schema: `progress/README.md`.
Talk to the learner in **{{language}}**.

## 1. Start or resume

1. Run `{{tool}} brief`. Do not compute dates or read `progress/` files directly.
2. If `state_problems` or `sync_conflicts` is not empty: tell the learner in one line, file an
   incident (section 5) and continue only with what is safe (reviewing cards, a question).
3. If `open_plan` exists, **resume it**: the next step is `next_step`. If `step_in_progress`
   has a detail, start from that detail. Say in one line where you two were.
4. Otherwise run `{{tool}} plan propose --write`. The script decides the content
   deterministically (due cards first, then the daily steps, then the next steps of the
   protocol until the session reaches {{session_min}}–{{session_max}} minutes). Do not add,
   remove or reorder steps on your own.
   - If the proposal notes say the {{unit}} is not extracted, prepare it first with
     `{{id}}-prepare` (extraction is incremental: only the {{unit}} about to be studied).
   - If the result has `special_lesson_scheduled`, the tool has scheduled a special lesson
     (a session built from the learner's recurring errors) for that date: tell the learner why
     in one line, with the note it wrote (the trigger and its numbers). Never write that date
     yourself.
   - A step of kind `review` whose `ref` has `retry` is the single retry of a failed criterion
     (section 3): give, with the `{{id}}-grader` skill, the exercises of that criterion whose items
     failed (`{{tool}} events query --unit ID --type item`), log the new answers with
     `attempt: 2`, then run `{{tool}} unit close`.
5. Record the opening: `{{tool}} note session_open "<one line: plan of N steps, M minutes>"`.
6. Present the plan to the learner: numbered steps, each with what it is, where it happens (in
   the chat or away from it) and its minutes; total time; then start step 1 in the same
   message. Do not ask "shall we start?". Each step's `what` is already in the learner's
   language (from `locale.yaml`): copy it **word for word** as the step's line, then add where
   and how long; do not re-translate or reword it.

If the learner asks for more after a session was closed today, read `advance_offer` in
`{{tool}} brief`: if `allowed`, it is a new session (step 4 plans it); if not, tell them in one
plain line why (`reason`: today's plan was not completed, something is due (cards over the daily
review cap are not: they wait for tomorrow), a criterion's retry is pending, today's accuracy is below the first criterion, or the next step cannot be brought
forward) and what the next session holds.

If the learner says they have less or more time, or wants something else: that is a re-plan.
Describe what changes, and store the new plan with
`{{tool}} plan create --from FILE --replace --reason "<why>"` (same step format as the
proposal). A re-plan is always explicit and recorded.

## 2. Accompany each step

For the step named by `next_step`:

1. `{{tool}} step start N`.
2. Give a **self-sufficient prompt**: what to do, with which material (file name, PDF page from
   `{{tool}} unit show`, audio or video segment with its times), for how long, and what to
   bring back. Gloss every method term (`CLAUDE.md`).
   - Steps done away from the chat (mode `self`: reading, watching, listening, copying by hand):
     the learner does them alone and comes back. Ask at most one minor datum, once.
   - Exercise, production and card steps: follow the `{{id}}-grader` skill. The switch is
     silent: the learner sees the first exercise, never a line about skills (`CLAUDE.md`).
   - A question at any point: `{{id}}-tutor`, then return to the step.
   - A special lesson step: `{{id}}-special-lesson`.
3. When the learner reports it finished: `{{tool}} step done N [--detail "..."]`. The command
   returns the next step; go on with it in the same message.
   - Interrupted halfway: `{{tool}} step partial N --detail "<done / left>"`.
   - Skipped at the learner's request: `{{tool}} step skip N --detail "<why>"`.
4. One journal line per finished step: `{{tool}} note step "<what was done, result>"`. Any
   number in it comes from `{{tool}} stats report`, never from adding by hand.

The plan is a contract: the tool refuses to start a step out of order. While it is open, never
offer extra work, alternatives or what comes after it ("shall we do another section?"); when its
last step is done, close the session (section 4). Only the close may offer the next session, and
only when the tool allows it (section 4, step 9).

{{>session}}

## 3. Close the {{unit}}

When `plan propose` or `brief` shows no protocol steps left for the {{unit}}:

1. `{{tool}} unit close`. The script checks every criterion and either closes the {{unit}}
   (result `advance`, or `cap` when the day cap is reached) or answers why not.
2. Not closed: tell the learner which criterion is missing or failing, by its **name**, with
   the number from the script, and what the single retry consists of. The tool has already
   recorded the retry and its date (`criteria_pending` in the result; the date is in `why`):
   tell the learner that date, do not record it yourself. The plan of that day starts with it.
   If `retry_used` names a criterion, its single retry already took place: say so with the
   number and let the learner decide, following the guide, whether to go on studying the
   {{unit}} or close it by the day cap (`{{tool}} unit close --allow-cap`).
3. Closed: congratulate briefly with the facts (criteria by name, numbers), say what the next
   {{unit}} is (number and title) and start preparing it in the background (`{{id}}-prepare`).

## 4. Close the session (always, also when interrupted)

1. `{{tool}} plan close` (returns the unfinished steps; mention them).
2. `{{tool}} events add --from FILE` with one `session` event:
   `{"type": "session", "steps": [{"kind": "<step kind>", "est_min": 15, "real_min": 20}, ...]}`
   (`real_min: null` when unknown). This calibrates future estimates.
3. `{{tool}} next write` (the script computes the next session with the same algorithm, and
   returns `advance_offer`: whether the next session may be offered for today).
4. `{{tool}} note session_close "<summary: steps done, results, what is next>"`.
5. A learner question still being worked on (graded help not finished) is logged now by the
   tutor's rule, with `"status": "open"`.
6. `{{tool}} derive` (refreshes the readable views; commands that write to the log also do it).
7. Incidents (section 5): file them, or `{{tool}} incident none`.
8. Final message to the learner: what was done, the results with numbers from the script
   (`{{tool}} stats report --day` gives today's, every session of the day included), and what
   the next session holds. Any pending question goes at the end.
9. **Offer to advance, decided by the tool.** If `advance_offer.allowed` is true, the very last
   line of the message is its `text`, word for word: one line, not a question to wait on, never
   repeated. If it is false, say nothing about it (`reason` is for you). Never decide it yourself
   from an impression of how the day went. If the learner accepts, it is a new session: go back to
   section 1 (`plan propose --write` plans it for today, without the once-a-day steps, and its
   records get their own session id).

## 5. Incidents: report, never repair

You never fix the system during a study session (`CLAUDE.md`). Whenever something is wrong or
awkward (an unclear rule, wrong data in the index or a key, a tool failure, a prompt of yours
that induced an error, friction for the learner, a lock, anything you worked around silently),
write a JSON file and run `{{tool}} incident add --from FILE`:

```json
{"category": "wrong_data", "severity": "normal",
 "summary": "one line",
 "evidence": "file and literal text involved; what the session said; the learner's own words",
 "suggestion": "optional proposed fix"}
```

Categories: `rule_unclear`, `wrong_data`, `tool_failure`, `missing_feature`,
`prompt_induced_error`, `learner_friction`, `sync_or_lock`, `silent_workaround`, `other`.
Severity: `blocking`, `normal`, `minor`.

If it blocks the session, tell the learner in one line to open the maintenance session
`{{fix_session}}` and re-plan with what can still be done. If a maintenance session is open
and a messaging tool is available, a one-line notice to it is welcome; the file is what counts.
