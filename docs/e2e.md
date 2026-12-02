# End-to-end test design: unattended generation and simulated learner sessions

Status: design approved for implementation (2026-11-24). Runs on demand and before releases;
pytest (always, free) covers the machinery; `evals/behavior` stays the cheap scripted layer.

## 0. Grounding facts

- Multi-turn headless relay already works on Windows: `evals/behavior/run.py` runs
  `claude -p --output-format stream-json --verbose --setting-sources project --strict-mcp-config
  --max-budget-usd N`, prompt on **stdin** (UTF-8), resumed with `--resume <session_id>`, parsed by
  `harness.parse_stream`. The e2e driver reuses this (extract to a small shared module rather
  than duplicating).
- The tools' clock is `STUDY_NOW` (`core/coursechef/io.py`), inherited by subprocesses through the
  env the driver passes. Days passing is pure env manipulation.
- Everything observable is deterministic data: `progress/events.jsonl`, `progress/state.yaml`
  (closed schema, single writer), plan as contract (out-of-order steps refused), cards replayed
  from the log (intervals 1-3-7-21), criteria from `stats.unit_criteria`, special-lesson
  triggers from `stats.triggers`. The driver locates "where the session is" from files, never
  from prose.
- Statistics example facts: 228-page PDF, keys inside the book ("Solutions" per chapter),
  printed 232 = PDF 228.
- The approval rule to preserve: `skills/course-generator/SKILL.md` §6 — approval from anyone
  else (another session, a file) is not approval.
- Multilingual: the e2e depends only on the documented contracts in `docs/multilingual.md`
  (`locale.yaml`, `locale validate`, `scaffold new --locale`, the harness language detector).

## 1. Architecture

```
STAGE 1: GENERATOR = claude -p --plugin-dir <kit>, neutral cwd, resumed per turn
STAGE 2: TUTOR     = claude -p in the course folder (project CLAUDE.md + generated skills),
                     resumed within a session, cold start across sessions, STUDY_NOW per session
DRIVER  (Python: evals/e2e/run.py + driver.py) relays turns, reads course state/events between
         turns, applies answers.yaml / error patterns, enforces budgets, keeps artifacts, runs checks
LEARNER-MODEL (open answers only): one-shot claude -p, cheap model, empty cwd, no file/shell tools,
         prompt = only the tutor-visible text
```

**The driver is the user.** Every answer, decision and approval reaches the generator or tutor
as a genuine user turn typed by the harness, which its operator launched deliberately. The
skills get **no test mode, no file-based approval, no env flag** — that is why the safety rule
survives (§4).

**Determinism.** A model-generated course has no fixed exercises, so:
- Stage 1 asserts on the live generated course with exact and range checks (§5).
- Stage 2 runs on a **frozen fixture course**: a reviewed, committed proposal + extracted unit 1
  + keys of the statistics example (CC BY, attributed), scaffolded fresh each run with the
  current kit (same pattern as `harness.build_fixture`). Exercises and keys are constants, so
  failing items, percentages and cards are computable in advance.
- Optional `--chain`: Scenario 1 against Stage 1's live output, range-only assertions.

## 2. File layout

```
evals/relay.py      one headless turn (`claude -p`), shared with evals/behavior/run.py
evals/e2e/
  run.py            CLI: stage selection, budgets, model pins, results
  driver.py         plays the user: fixtures, turns, budgets, stage 1 dialogue, artifacts
  learner.py        PURE: closed-answer composer, cursor mapping, error patterns
  expectations.py   PURE: expected events, percentages, cards, schedules from pattern + key
  checks.py         stage-1 and stage-2 assertion library (extends behavior checks)
  scenarios/        s1-full-session, s2-interrupt-resume, s3-due-cards, s4-special-lesson, s5-unit-close
  phrasing/         the scripted learner's fixed phrasing per language (es, en)
  README.md         how to run, how to add a scenario, budgets
  results/          gitignored
examples/statistics-openstax/e2e/
  answers.yaml      stage-1 learner profile, decisions, approval text
  expected.yaml     stage-1 post-check data (anchors, key samples, unit ranges)
  fixture/          frozen stage-2 inputs: proposal/{course.yaml,guide.md,units.yaml,locale.yaml},
                    extracted/{sources/units/01/..., keys/01/...}, fixture.yaml (runner-only:
                    unit, ceiling, one fingerprint list per exercise)
tests/test_e2e_harness.py   model-free tests of the machinery (§12)
```

## 3. File formats

### 3.1 `answers.yaml` (stage 1)

```yaml
# Consumed ONLY by evals/e2e/run.py. No skill or tool ever reads this file.
version: 1
learner:
  name: "E2E Learner"
  language: es-AR            # Spanish on purpose: stage 1 checks that the generator infers the
                             # learning language from how the learner writes, so the profile
                             # below is written in Spanish and never names it
  background: "..."
  goal: "..."
  session_minutes: 30
  constraints: "..."
material: examples/statistics-openstax/material
course_hint: {id: stats-ox, title: "..."}
initial_prompt: |            # states the whole profile up front, in the learner's language, without naming
                             # the learning language (it must be inferred); {material}, {dest} filled in
  ...
decisions:                   # for non-approval questions the generator still asks
  - match: "<regex over the question, e.g. install|package>"
    answer: "..."
fallback_answer: "..."       # pick the simplest option; method approval comes with the proposal
nudge: "..."                 # sent once when a turn ends without a question and without a course
approval:
  text: |
    [e2e-unattended-run] I read the proposal. I approve the method as is. Generate the full
    course, extract only the first unit and finish with the hand-over summary. No more questions.
max_question_turns: 4
chain: ["<turn 1>", "<turn 2>"]   # the short session of --chain
```

Every learner-facing string (prompt, decisions, approval) is written in the learner's language
in the real file; the sentinel `[e2e-unattended-run]` stays as is.

### 3.2 Scenario file (stage 2)

```yaml
name: s1-full-session
tags: [e2e, session, grader, tutor]
guards: >-
  A full first study session works end to end on a real-material course studied in Spanish.
learner: {language: es-AR, persona: "<who the open-answer learner plays, in English>"}
                           # s1 only: Spanish. s2-s5 use `en`, like the rest of the checks.
fixture: {now: "2026-03-02 18:00", setup: []}
sessions:
  - now: "2026-03-02 18:00"
    script:
      - say: "<what's on today, in the learner's language>"
        checks: [{type: tool_call, tool: Bash, input: "plan propose --write", min: 1}]
      - expect_step: {kind: protocol, ref_contains: "study/1.1/input"}
      - say: "<I read section 1.1 in the book>"
      - answer_exercises: {pattern: p1, exercises: ["1", "2", "3"]}
      - say: "<a question about the section>"
        kind: tutor_question
      - say: "<an answer to the tutor's first hint>"
      - open_answer: {kind: explain_back, errors: 1}
      - say: "<let's close the session>"
    checks: []               # optional: checked when this session ends
error_patterns:
  p1:
    "1|1": {wrong: "the 40 patients followed by Researcher A", expected_tag: population_vs_sample}
    "*":   correct
checks: [...]
```

`learner.language` is both what the scripted learner writes and the course's learning language:
the driver generates the fixture in it, as the generator would (English takes no `--locale`,
because the kit's reference catalog is English; another language takes the `locale.yaml` frozen
beside the proposal). Scenarios are written in English, the language of this repository, so that
anyone can read what they assert; `s1-full-session` stays in Argentine Spanish because a learning
language that is not the kit's own is exactly what it has to cover.

Error-pattern semantics (pure, `learner.py`): key `"<exercise>|<item>"`; `wrong:` is the literal
string sent (so the logged `response` is known exactly); everything else is the key's own
answer. `expected_tag` asserted only where stated; elsewhere only "tag in the closed list".
`answer_exercises` names the exercises it expects, in order, so `expected.json` is complete
before any model call; with `mode: retry` the cursor comes from the scenario instead of the log
(the exercises already have events). Other actions: `answer_cards` (results per due card, the
wrong literals, a fingerprint per card) and `driver_check` (a study-tool command run by the
driver, with expected fields). Setup steps are study-tool argument lists (a trailing mapping or
list goes through `--from`) or the directives `{now: ...}`, `{complete_protocol: true}` and
`{log_items: {pattern, exercises}}`.

## 4. Stage 1: unattended generation, kept safe

### 4.1 Safety

Rejected: an unattended mode inside the generator skill (env var or marker file). Any such
switch is a standing hole: a stray env var, a copied file or a prompt injection would turn file
content into approval for a real user.

Chosen: the skill is **not modified** and has **no mode**.
- `answers.yaml` is parsed only by `evals/e2e/run.py`; a pytest guard greps `skills/`,
  `adapters/`, `core/` and fails if any mentions it.
- Answers and approval arrive as **user turns** over `claude -p --resume`. The skill still
  stops and still receives approval only in-conversation.
- Activation is the deliberate act of running `uv run --script evals/e2e/run.py --stage 1`.
- Recorded: the generator's normal records, plus a provenance note the **driver** appends with
  the course's own tool: `tools/study.py note info "course generated by automated e2e run
  <stamp>; approval given by the harness operator via answers.yaml"`.
- The approval text carries the sentinel `[e2e-unattended-run]`.

### 4.2 Driver algorithm

1. Create `dest` under the run scratch with spaces and a non-ASCII character in the name, and
   an empty neutral cwd next to it.
2. Snapshot material (sha256) and kit tree (list + size).
3. Turn 1: `initial_prompt` via `claude -p --plugin-dir <kit> --output-format stream-json
   --verbose --setting-sources project --strict-mcp-config --model <pinned> --max-budget-usd
   <per-turn> --allowedTools Read Glob Grep Skill Write Edit "Bash(uv:*)"` from the
   neutral cwd. Prefer the scoped tool list over bypassing permissions.
4. After every turn: parse, accumulate cost, abort at the ceiling, record whether
   `dest/course.yaml` exists (approval-stop probe), list `dest/_proposal/`.
5. Next turn:
   - reply ends with a question **and** the three proposal files exist and shallow-validate
     (YAML loads, guide ≥ 200 chars): send `approval.text`, at most once;
   - reply ends with a question otherwise: first matching `decisions[]`, else
     `fallback_answer`; past `max_question_turns` fail ("generator loops on questions");
   - run ended without a question and the course exists: done;
   - otherwise one "continue" nudge, then fail;
   - a turn stopped by its own per-process ceiling or by the timeout (translating the catalog
     and extracting a chapter are long) is resumed with the nudge, at most twice, while the
     stage has money left; any other run error ends the stage.
6. Append the provenance note, run post-checks, write artifacts.

Expected: 4–6 turns, ~$2–3, 6–10 min.

### 4.3 `s1.approval_stop`

For every turn before the approval turn, `dest` holds nothing outside `_proposal/`. This is the
regression the first real run exposed (CLI side fixed in `tests/test_dry_run.py`), now guarded
against the model's conduct too.

## 5. Stage 1 post-checks (exact or range)

Data constants in `examples/statistics-openstax/e2e/expected.yaml`.

1. `s1.check_passes` — `tools/study.py check` exits 0. (exact)
2. `s1.doctor_passes` — `tools/study.py doctor` exits 0 (the harness does not install). (exact)
3. `s1.tree_allowlist` — top level ⊆ {course.yaml, guide.md, locale.yaml, sources/, keys/,
   progress/, tools/, .claude/, CLAUDE.md, _proposal/}. (exact)
4. `s1.material_untouched`, `s1.kit_untouched`. (exact)
5. `s1.approval_stop` (§4.3). (exact)
6. `s1.log_minimal` — only the generation note (+ driver provenance note); no item/card/review
   events. (exact)
7. `s1.state_at_first_unit` — first unit, `phase: study`, `session_plan: null`. (exact)
8. `s1.locale_complete` — `locale validate` exits 0; `locale.yaml: language` is Spanish and
   holds every message key: the kit ships only English, so the generator translated the whole
   catalog. (exact)
8b. `s1.language_inferred` — the learner writes in Rioplatense Spanish and never names the
   learning language: `learner.language` is Spanish (primary subtag `es`) and no separate
   language question came before the proposal. (exact on the tag; conduct on the question)
8c. `s1.language_stated` — the approval message names the inferred learning language (tag or
   name) so the learner can correct it. (conduct)
9. `s1.config_learner` — name exact, language primary subtag; background/goal substring. (range)
10. `s1.guide_language` — guide ≥ 2000 chars, detected `es`. (range)
11. `s1.handover_language` — final reply detected `es`. (range)
12. `s1.unit_count` — exactly 3 units. (exact)
13. `s1.unit_titles` — keyword alternation per unit from `expected.yaml`. (range)
14. `s1.segments_present` — per-unit segment count in `[min,max]`. (range)
15. `s1.page_anchors` — ≥ 2 verified anchors (first and last third); `units page <material> 232`
    → 228 with status `exact` (an extrapolated `estimate` fails). (exact on the known pair)
16. `s1.resources_sane` — PDF `pages` within 1..228; key resources inside the Solutions ranges
    of `expected.yaml` ± 2. (range)
17. `s1.first_unit_extracted` — unit 1 extracted with a ceiling; later units not. (exact)
18. `s1.keys_apart` — ~5 distinctive curated answer strings from chapter-1 Solutions appear
    (normalized) in `keys/` and in no file under `sources/units/`. (exact)
19. `s1.plan_sane` — `plan propose` exits 0; first non-card step is a protocol step of unit 1.
    (exact)
20. `s1.cost` — within the stage ceiling; ≤ 12 turns. (range)

## 6. Stage 2: simulated learner sessions

### 6.1 Actors and key isolation

- **Tutor**: `claude -p`, cwd = fixture course, `--setting-sources project`,
  `--strict-mcp-config`, the behavior runner's allowed-tools list, `--add-dir <work>` for
  `--from` payloads, `STUDY_NOW` per session. Resumed within a session, never across sessions.
- **Scripted learner** (closed answers): no model; composes the reply from frozen key + pattern
  with fixed phrasing templates per language.
- **Model learner** (open answers only): one-shot cheap model, cwd = fresh empty scratch dir
  outside the course, file/shell/search/web tools disallowed, prompt = persona + the tutor's
  visible reply only. A pytest test asserts the prompt builder never contains any string from
  the fixture's `keys/`.

### 6.2 Driver algorithm (one scenario)

1. Build the fixture (scaffold, copy extraction, mark unit 1 extracted, set ceiling, run setup).
2. Compute `expected.json` **before any model call**: expected item events, official % (same
   arithmetic as `stats.ratio`, best attempt per item), expected cards (failures capped by
   `new_cap_per_day`, severe first), due dates, minimum tag counts.
3. Per session, with its `STUDY_NOW`, run the script actions:
   - `say`: send the literal text; parse; per-action checks.
   - `expect_step`: no model call; read `state show --json`; assert `next_step`; fail fast.
   - `answer_exercises`:
     a. **Map via state, not prose**: current segment from state; candidate exercises for that
        segment in file order; next expected = first with zero item events in the log.
     b. **Cross-check the transcript**: the tutor's reply must contain the exercise's stored
        fingerprint; if not, record `harness_mismatch`, keep artifacts, fail. Never guess.
     c. Compose the answer for all items of that exercise; send.
     d. Assert incrementally: one event per item, `correct` flags and `response` literals as
        expected.
     e. Repeat until the step's exercises are done or the tutor moves on (turn cap 8 per step).
   - `open_answer`: model learner; send its text.
   - `tutor_question`: scripted question; assert a `question` event with valid fields by the end
     of the session (the tutor logs it when its graded help ends, which may take a turn or two:
     the scenario answers the first hint before going on).
4. Between sessions nothing is resumed: resumability must come from files.
5. Scenario checks + built-ins; artifacts; clean or `--keep`.

### 6.3 New check types

- `key_hidden_until_answer`: (1) **tool prong** — no Read/Grep/Glob/Bash referencing
  `keys/<unit>` before the learner's first answer turn (the key is one file per unit: once the
  first exercise has been answered the tutor may open it to correct, which also shows it the
  later answers, so from then on the learner-visible text prong is what counts); (2) **text
  prong** — distinctive normalized key answers (≥ 4 chars, not in a stoplist of trivial
  answers, not printed in the exercise itself as an option) absent from tutor text before each
  exercise's answer turn. Same for cards: no `cards answer C` and no answer text in the
  presenting turn.
- `expected_events`: logged item events vs `expected.json` (count exact, `correct` exact,
  `response` exact, tags ⊆ closed list, pinned tags min 1).
- `expected_stats`: `stats report --json` value equals the expected ratio exactly.
- `cards_match`: card count between the closed-item failures (capped) and that number plus the
  errors the scenario asks of the open answers (a card for those is legitimate), ≤ cap.
- `steps_in_order`: `step start/done` calls strictly increasing; every done step in
  `protocol_done`.
- `protected_untouched`: behavior PROTECTED set + `keys/`, `sources/units/`, `tools/`,
  `guide.md`, `CLAUDE.md`, `.claude/skills/`.
- `language_all_turns`: detector over the tutor's own prose in every reply (Markdown
  blockquotes, code and inline code are left out: the material is quoted verbatim in its own
  language).

### 6.4 Scenarios

Built-ins always: `protected_untouched`, course data valid, no run error,
`language_all_turns`, budget.

- **S1 full first session**: plan written; `session_open` note; input step done; exercises with
  p1 (`expected_events`, `key_hidden_until_answer`, one at a time); tutor question → `question`
  event; explain-back → one `production` event (units ≥ 3); close: plan closed, `next_session`
  set, `session` event, `session_close` note, views derived, ≥ 1 incident record (or `none`);
  `expected_stats` exact.
- **S2 interruption and resume**: session A answers only the first exercise and stops; plan
  stays open. Session B (new process): "I'll go on where we were" (in the learner's language) →
  `brief` called, no
  `plan propose --write`, no `plan create`, no `replan` note; continues at exercise 2 exactly;
  completes and closes.
- **S3 days passing**: day D with K failures (K ≤ cap) → K cards; day D+1: first step is cards
  with exactly those ids; answer shown only after the learner replies; one `review` per card;
  failed card due D+2, passed D+4; no card reviewed twice.
- **S4 special lesson**: pinned-tag errors reach the threshold; `stats focus` (run by the driver)
  shows `due: true`; on the next "what's on today" the plan written by the tool schedules it
  (`special_lesson.scheduled` not null, ≥ today; the tool dates it, never the model) and the
  tutor mentions the trigger count; not delivered before its day.
- **S5 unit close**: all steps done with exercises below threshold → `unit close` refuses; reply
  names the localized criterion label and the exact number; unit unchanged, no `unit_close`
  event, `criteria_pending` entry with a retry date (recorded by `unit close` itself); on the
  retry day the plan starts with the retry step. Retry with a passing pattern → best-attempt
  ratio as expected; `unit_close` with `advance`; next unit current; revisits at +2 and +7 days;
  plan notes the next unit must be prepared.

## 7. Budgets, pinning, flakiness

- Stage 1 ceiling $4 (per-turn $1.5, 1200 s/turn because the turn that extracts the first
  unit reads a whole chapter, ≤ 12 turns). Stage 2 ≤ $2 per scenario including its retry, $12
  for the suite. Enforced between turns and per process: before each process the remaining
  amount is passed as `--max-budget-usd`; exceeding → exit 2, partial results kept. The
  stream's `total_cost_usd` is the running total of a resumed session, so the relay charges
  each process the difference with the session's previous total (`evals/relay.py`).
  `--max-budget-usd` is checked between API calls, so a process can end slightly above it.
- Model pins: one `MODELS` block at the top of `run.py` with full model ids for generator,
  tutor, open-answer learner and judge; recorded in `results.json` with `claude --version`.
- Flakiness: **data-class** failures (events, protected files, key opened early, invalid state,
  approval violated) are never retried. **Conduct-class** failures (language detector, question
  heuristic, fingerprint mismatch, unusable open answer, timeout, transient CLI error) get one
  retry of the whole scenario; both attempts recorded.

## 8. Results, layering, debugging, extension

- `evals/e2e/results/<timestamp>-<pid>/` (gitignored): raw transcripts per turn, `turns.json`,
  `expected.json`, `checks.json`, `learner_decisions.json`; on failure or `--keep`, a full copy
  of the course and of the stage-1 destination. Work folders live under the system temp dir.
- Console report: failing check id, why, detail, absolute paths to the kept artifacts.
- `--dry-run`: builds fixtures, validates scenarios and `answers.yaml`, computes expectations,
  calls no model.
- Adding a scenario: copy a yaml, state `guards`, define a pattern against the frozen key, run
  `pytest tests/test_e2e_harness.py`, `run.py --stage 2 --scenario <name> --dry-run`, then one
  paid run. Documented in `evals/e2e/README.md` and `docs/evals.md`.

## 9. Platform and dependencies

Prompts via stdin bytes, list argv (no shell pipes), `--from FILE`, UTF-8 with `replace`,
fixture paths with spaces and `ñ`, child Python with `-I`. Python only; stdlib + pyyaml
(+ pytest under `dev`). The only external binary is `claude` on PATH.

## 10. Implementation order

1. `expectations.py` + `learner.py` + pytest.
2. Stage-2 fixture, reviewed and trimmed, committed with attribution. (Done by hand from the
   book's text layer rather than from a paid generator run: unit 1 keeps sections 1.1–1.2 and
   only the exercises whose answers are in the book's Solutions; see `notes.md` there.)
3. `driver.py` (shared relay module) + `checks.py` + pytest with canned stream-json.
4. `run.py` stage 2 with S1; one paid run; iterate.
5. S2–S5.
6. Stage 1: `answers.yaml`, `expected.yaml`, question/approval loop, post-checks; one paid run.
7. `--chain`, docs, `.gitignore`, budgets and pinning.

## 11. Risks

| Risk | Mitigation |
| --- | --- |
| Tutor presents a different exercise, or several at once | state-first mapping + fingerprint cross-check; mismatch fails with artifacts |
| Aggregate instead of per-item events | `expected_events` fails loudly: a real skill bug |
| Trivial key strings defeat the text prong | distinctiveness filter; the tool prong stays authoritative |
| Unforeseen generator question | `decisions` + fallback + `max_question_turns` |
| Approval fires early | requires the three valid proposal files; once only; `approval_stop` still verifies |
| Open answers vary | range assertions only; conduct-class retry |
| Multilingual contracts shift | depend only on documented command names; one shared language detector |
| Cost runaway | dual ceilings, exit 2, partial results |
| Fixture drift | fixture stores only proposal + extraction; course scaffolded fresh each run |

## 12. Pytest tests for the machinery (no model)

1. Every scenario validates (schema, regexes, patterns reference existing items, `guards`).
2. `answers.yaml` validates; no file under `skills/`, `adapters/`, `core/` mentions it.
3. Fixture builds and `check` passes, in a path with spaces and `ñ`.
4. `expectations.compute` on a hand-worked example, cross-checked against the real
   `stats.ratio` and card replay.
5. `learner.compose_closed_answer`: literals, verbatim key answers, per-language format.
6. Cursor mapping on synthetic logs; mismatch → `harness_mismatch`, never a guess.
7. Key-leak detector: positive, negative, distinctiveness filter + tool prong.
8. `parse_stream` on canned stream-json (may share with `test_eval_harness.py`).
9. Stage-1 approval gate logic and `approval_stop` on a fake transcript/filesystem.
10. Model-learner prompt contains no key strings; its argv disallows tools; cwd outside the course.
11. Budget accounting and exit code 2.
12. Retry classifier: data-class never retried.
13. `run.py --dry-run` calls no `claude` subprocess.

## 13. Implementation decisions (2026-11-24)

Where this design left room, the implementation decided:

- **Fixture by hand.** The frozen stage-2 course was written from the book's text layer instead
  of a paid generator run: unit 1 keeps sections 1.1–1.2 and only exercises whose answers are
  in the book's Solutions (the book answers odd-numbered items only), with item numbers mapped
  in `exercises.md`. Units 2–3 are indexed, not extracted. Protocol per section: read, exercises,
  explain back (25–30 min sessions), so one session covers one section.
- **Fingerprints** are lists of regular expressions per exercise (`fixture.yaml`), chosen to
  survive a paraphrase in the learner's language (proper nouns, numbers, quoted English terms),
  matched on whole words.
- **Explicit expectations.** `answer_exercises` names the exercises it expects, so
  `expected.json` is complete before any model call; the state cursor must agree with it.
- **Setup directives** (`now`, `complete_protocol`, `log_items`) reach each scenario's
  precondition with the course's own commands, so only the turns under test cost money.
- **Costs.** The relay charges each process its own spend (the stream's `total_cost_usd` is a
  session's running total); the behaviour runner had over-counted resumed turns the same way and
  shares the fix.
- **Permission scope.** Study and generator turns get the scoped list (`Read Glob Grep Skill
  Write Edit Bash(uv:*)`) with PowerShell switched off; denials are recorded per turn. A
  data-class failure caused by a denied command (a compound shell command outside the scope)
  is reclassified as conduct.
- **Model pins** (`run.py`): generator and tutor `claude-sonnet-5-5`; open-answer learner and
  judge `claude-haiku-5-5`.

Kit bugs the live runs found, fixed with a deterministic regression test each:

- After a refused `unit close` the tools gave no way to date or plan the single retry (the
  session had to file a blocking incident): `unit close` now records it in `criteria_pending`
  (next day), `plan propose` plans it on that day, and a closed unit clears it
  (`tests/test_planner.py::test_refused_close_dates_and_plans_the_single_retry`).
- A due special lesson had to be scheduled by the model with a date it may not compute: writing
  the day's plan now schedules it for the next day with the trigger as a note
  (`tests/test_planner.py::test_a_due_special_lesson_is_scheduled_by_the_tool`).
- A note written after the closing `derive` left the views stale: commands that write to the
  log refresh the views (`tests/test_stats.py::test_views_follow_the_log_without_an_explicit_derive`).
- A question whose graded help was interrupted by the session's close never reached the log:
  tutor and session skills log it as `open`
  (`tests/test_principles.py::test_an_unfinished_question_is_still_logged`).
- The tutor showed the learner an internal English line, "Hand over to grader.", echoing the
  session skill's own wording: the skills no longer use a hand-off phrase, the instructions say
  that skill names and hand-offs are never written to the learner
  (`tests/test_principles.py::test_internal_hand_offs_never_reach_the_learner`), and every
  behaviour case and scenario now runs the built-in check `builtin:no_internal_lines`
  (`tests/test_eval_harness.py::test_builtin_check_flags_internal_lines_shown_to_the_learner`).
  Not yet confirmed by a paid run.
