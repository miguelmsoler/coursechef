# End-to-end test: unattended generation and simulated learners

The design and its reasons are in [`docs/e2e.md`](../../docs/e2e.md). This folder runs it.

```
uv run --script evals/e2e/run.py --list                                # scenarios and what each one guards
uv run --script evals/e2e/run.py --dry-run --stage all                 # validate inputs, build fixtures, compute expectations; no model
uv run --script evals/e2e/run.py --stage 2 --scenario s1-full-session  # one scenario (about $1-2)
uv run --script evals/e2e/run.py --stage 2                             # every scenario, $12 ceiling
uv run --script evals/e2e/run.py --stage 1                             # generate a course from the OpenStax example ($4 ceiling)
uv run --script evals/e2e/run.py --stage 1 --chain                     # ... then a short session on the generated course
uv run --extra dev -m pytest tests/test_e2e_harness.py                 # the machinery, with a scripted fake tutor; free
```

These runs call the model on your account; `uv run --extra dev -m pytest` never does. Exit
codes: 0 all passed, 1 a failure or invalid input, 2 stopped by a cost ceiling (partial
results are kept).

## What runs

| File | Role |
| --- | --- |
| `run.py` | command line; the `MODELS` pins and the `BUDGETS` ceilings live at its top |
| `driver.py` | plays the user: builds fixtures, relays turns (`evals/relay.py`), reads the course between turns, enforces budgets |
| `learner.py` | pure: parses the frozen key, composes closed answers from an error pattern, maps the cursor from state, key-leak detector, the open-answer learner's prompt |
| `expectations.py` | pure: expected item events, official ratio, cards and dates, computed before any model call |
| `checks.py` | stage-1 post-checks and stage-2 checks, each tagged `data` or `conduct` |
| `scenarios/*.yaml` | stage-2 scenarios S1–S5 (learner turns in the learner's language) |
| `phrasing/<lang>.yaml` | fixed phrasing of the scripted learner per language |

Inputs that belong to the example live with it: `examples/statistics-openstax/e2e/answers.yaml`
(stage 1: the learner profile, decisions and the approval text the driver types),
`expected.yaml` (stage-1 constants) and `fixture/` (the frozen stage-2 course: proposal,
extracted unit 1, keys, and `fixture.yaml` with the exercises' fingerprints).

Generated courses and the neutral working folders go to the system temp directory and are
deleted at the end. Results go to `evals/e2e/results/<timestamp>-<pid>/` (not versioned):
`results.json` with models, `claude --version`, costs and every failed check; per scenario
attempt `turns.json`, `expected.json`, `checks.json`, `learner_decisions.json`, the raw
stream-json of every turn under `transcripts/`, and a copy of the course when it failed (or
with `--keep`).

## Budgets and pins

Stage 1: $4 (at most $1.5 and 1200 s per turn, at most 12 turns). Stage 2: $2 per scenario,
including its retry; $12 for the whole run. A ceiling is checked before every process and the
remainder is passed to it as `--max-budget-usd`, so no process can spend past it. Models are
pinned by full id in `run.py`: the generator and the tutor run on a mid-tier model, the
open-answer learner on the cheapest one.

## Failure classes and the retry

`data` failures (events, protected files, key opened early, invalid state, approval violated,
a ceiling) are never retried: they are kit bugs or contract violations. `conduct` failures
(wording, language, a fingerprint mismatch, an unusable open answer, a timeout) give the
scenario one more attempt; both attempts are recorded.

## Adding a scenario

1. Copy a file in `scenarios/`, give it a new `sN-slug` name and a `guards:` sentence.
2. Reach the preconditions with `fixture.setup` (tool argument lists, with a trailing
   mapping or list passed with `--from`; `{now: ...}`, `{complete_protocol: true}`,
   `{log_items: {pattern, exercises}}`), so that only the turns under test cost money.
3. Define error patterns against the frozen key: `"<exercise>|<item>": {wrong: "<literal>",
   expected_tag: <tag>}`, `"*": correct`.
4. Script the sessions (`say`, `expect_step`, `answer_exercises`, `answer_cards`,
   `open_answer`, `driver_check`) and the checks.
5. `uv run --extra dev -m pytest tests/test_e2e_harness.py`, then
   `uv run --script evals/e2e/run.py --stage 2 --scenario <name> --dry-run`, then one paid run.
