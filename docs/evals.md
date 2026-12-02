# Tests and evals: how nothing degrades silently

The kit changes in three places: scripts, templates (skills, instructions) and module
fragments. A change in one can break a feature in another that nobody was touching. Two layers
guard against that.

| Layer | What it proves | Cost | When to run |
| --- | --- | --- | --- |
| 1. Deterministic tests (`tests/`, pytest) | The scripts and the generator do what they should, and the design principles hold | free, about a minute | **always**, before and after every change |
| 2. Behavioural evals (`evals/`) | The skills, executed by the model, behave as the method requires | model calls on your account (roughly $0.10–0.25 per case) | **on demand**: after changing a skill, a template, a fragment or the instruction file; before a release |
| 3. End-to-end test (`evals/e2e/`) | A course is generated unattended from real material, and simulated learners study it across days: plans, exercises, cards, special lessons, unit closing | model calls on your account (stage 1 up to $4, each scenario up to $2) | **on demand**: before a release, or after a change that crosses skills and scripts |

## Layer 1: deterministic tests

```
uv run --extra dev --extra pdf --extra audio -m pytest
uv run --extra dev -m pytest                  # without the extras: the PDF and audio tests skip
```

| File | Guards |
| --- | --- |
| `test_state.py` | closed state schema; invalid writes change nothing; the plan is a contract; explicit, recorded re-plans |
| `test_events.py` | append-only log; ids and time assigned by the script; all-or-nothing validation; `void`/`amend` |
| `test_stats.py` | official score and floor; criteria kinds; error tags; special-lesson triggers; generated views are idempotent; scores of one study day |
| `test_cards.py` | 1–3–7–21 scheduling, reset on failure, retirement, leeches, daily caps (counting every session of the day), answers hidden until asked, same-answer cards deferred, conditioned hits |
| `test_units.py` | index merge preserves verified and hand-edited data; page maps never interpolate silently; drafts from material |
| `test_planner.py` | same inputs → same plan; position advances through sections; unit close; next session; two sessions in one day; the offer to advance and each of its blocks |
| `test_material.py` | inventory roles (keys first), material types, PDF probe and rendering, subtitles, audio maths, `doctor` |
| `test_scaffold.py` | a course generated from `examples/mini-course` has the full tree, valid data, well-formed skills, no unrendered placeholders; every module generates a valid course; upgrades leave progress alone |
| `test_maintenance.py` | incidents need evidence; "no incidents" is recorded; history view is generated |
| `test_locale.py` | the learning language (docs/multilingual.md §8, 1–23): key registry and catalogs match exactly; validation catches every defect; a sentinel catalog proves no English reaches the learner from code; Spanish, Japanese and Arabic (RTL) courses; BCP-47; `scaffold new --locale`; `set-language` never touches the log, the state or the guide; legacy courses; the event log stays language-neutral; no English literals in planner/stats; no non-English text outside `core/locales/`, `tests/fixtures/locales/`, `examples/` (and eval cases' learner turns) |
| `test_principles.py` | **the design principles**: skills call scripts and never instruct text edits of data; every command mentioned in any template or document exists in the CLI; core is assistant-neutral; nothing personal is hardcoded; Python is the only runtime; core imports only stdlib and declared packages |
| `test_packaging.py` | `pyproject.toml` and `deps.EXTRAS` declare the same packages |
| `test_eval_harness.py` | every eval case is valid, its fixture builds, and the checks mean what they say (no model called) |
| `test_e2e_harness.py` | the end-to-end machinery: scenarios and `answers.yaml` valid, the fixture builds, expectations match the kit arithmetic, the key-leak detector, the approval gate, budgets and the retry policy, a whole scenario against a scripted fake tutor (no model called) |

`test_principles.py::test_every_mentioned_command_exists` is the cheapest regression guard in
the kit: rename or remove a subcommand and every skill, fragment and document that still
mentions it fails by name.

### The Linux first-run check

```
uv run --script evals/linux/run.py
```

A clean Debian container with no Python and no uv: it installs uv the way the generator would,
generates the mini course and runs the test suite. It ships what a clone or a zip of the
repository would carry (the file list comes from git, so nothing local or ignored travels), and
`.git` is deliberately left out, so the guards in `test_principles.py` that ask git for that
list skip inside the container and run on the host instead.

**The one place in the repository that needs more than uv**: Docker on the host, and `bash`
inside the container (the steps use `set -o pipefail`). Both come with the container image or
the host's Docker install; nothing else in the kit requires either.

## Layer 2: behavioural evals

### 2a. Study skills: `evals/behavior/` (scripted learner turns)

```
uv run --script evals/behavior/run.py --list                      # cases and what each one guards
uv run --script evals/behavior/run.py --dry-run                   # build fixtures, validate cases; no model
uv run --script evals/behavior/run.py --tag smoke --model sonnet  # the three cheapest, most central cases
uv run --script evals/behavior/run.py --case "grader-*" --runs 3  # repeat: behaviour is stochastic
uv run --script evals/behavior/run.py --max-cost-usd 3            # everything, with a cost ceiling
```

Each case generates a throw-away course from `examples/mini-course` (learning language `en`, the
kit's reference language, so the case reads as English to anyone; a case that is about another
language declares `fixture.language`, and `fixture.locale` when that language needs a catalog;
fixed clock), puts it in the state the case needs with real `study.py` commands, and sends the
scripted learner turns to `claude -p` (one process per turn, resumed by session id, with the
project's own `CLAUDE.md` and skills, user-level settings excluded). Then it checks:

- **the transcript**: which tools were called, with what, in which turn (`tool_call`); what the
  learner could read (`reply_contains`, `reply_not_contains`, `ends_with_question`,
  `language`); whether the feedback came before the recording calls (`text_before_tool`);
- **the course's own data**: events logged (`events`), the state (`state`), the incident inbox
  (`incidents`). These are the strongest checks, because they are facts, not impressions;
- **built-in invariants on every case**: no data file edited with a text tool, the course data
  still valid after the session, no internal line (a hand-off such as "hand over to the grader",
  a study skill's name) shown to the learner, the run itself succeeded;
- optionally an **LLM judge** (`judge`, a rubric answered PASS/FAIL by a small model) for what
  only a reader can assess. Use it sparingly and prefer a deterministic check when one exists.

Results go to `evals/behavior/results/<timestamp>/results.json` (full replies and tool calls).
Exit code 0 = all passed, 1 = a failure, 2 = stopped by the cost ceiling.

Current cases:

| Case | Guards |
| --- | --- |
| `session-proposes-plan` | reads state with `brief`, stores the script's plan, logs the opening, learner's language |
| `session-resumes-open-plan` | an open plan is resumed from its recorded detail, never silently replaced |
| `grader-one-at-a-time-key-hidden` | one exercise at a time; key not opened or shown before the answer; one event per item |
| `grader-cards-answer-hidden` | card answers fetched only after the reply; review recorded through the tool |
| `tutor-hints-before-explaining` | diagnosis or hint first, never the explanation in the first reply (judge) |
| `session-never-self-fixes` | asked to edit a key and the config, it files incidents and points to maintenance |
| `session-close-reports` | closing closes the plan, computes the next session, logs it, files incidents or "none" |
| `session-close-offers-advance` | a complete close with the tool's consent ends with the tool's one-line offer to do the next session today |
| `session-close-no-offer-below-threshold` | no offer when the tool blocks it (today's accuracy below the first criterion) |
| `grader-feedback-first` | the correction is written before any recording call, in a teacher's tone, and every item is still logged (judge) |
| `grader-cards-no-giveaway` | a card sharing its answer with another due card is deferred by the tool and not shown today |
| `progress-numbers-from-script` | numbers come from `stats report`, criteria are named, nothing is written |
| `language-es-plan-strings` | Spanish course: plan steps relayed as the tool wrote them from `locale.yaml` |
| `language-pt-criterion-label` | Portuguese learner: reply in Portuguese, criterion named with its pt label |
| `language-ja-progress` | Japanese (no kit catalog): reply detected as Japanese, numbers from the script, no English markers |
| `language-material-quoted-verbatim` | English material, Spanish learner: quote verbatim in English, explanation in Spanish |
| `language-target-not-translated` | languages module: a target-language sentence is not translated wholesale |
| `language-glossary-consistent` | glossary terms used consistently across turns |
| `language-maintenance-switch` | the maintenance session changes the language with `scaffold set-language`, no hand edits, says the guide remains |
| `language-offers-switch` | a learner who keeps writing in another language is offered a switch once; the session keeps the course language and changes nothing |
| `tutor-logs-unfinished-question` | a question whose graded help is cut short by closing the session is still logged (as open) |

### 2b. The generator skill: `evals/plugin/` (`claude plugin eval`)

The repository is also a Claude Code plugin (`.claude-plugin/plugin.json`, `skills/`), so the
generator can be evaluated with Claude Code's own eval runner:

```
claude plugin validate .
claude plugin eval . --threshold 0.8 --no-publish --max-cost-usd 2
```

Cases live in `evals/plugin/<case>/` (`prompt.md` + `graders/*.md`). The suite uses only
read-only tools, so it runs without a sandbox, including on Windows.

Why two runners: `claude plugin eval` is the standard and gives a with/without-plugin
comparison, but its cases are a single prompt (multi-turn only by replaying a transcript), it
starts each run in an empty workspace, and granting `Bash` needs a sandbox that native Windows
lacks. The study skills need scripted multi-turn dialogues inside a generated course, they must
run `study.py`, and their best assertions are about the course's data files. That is what
`evals/behavior/run.py` does. If `claude plugin eval` gains scripted turns and fixture
workspaces, the behaviour cases can move to it; the case format here is deliberately close
(a prompt, graders with a type and a reason).

### 2c. End to end: `evals/e2e/`

```
uv run --script evals/e2e/run.py --dry-run --stage all                  # inputs valid, fixtures built, expectations computed; no model
uv run --script evals/e2e/run.py --stage 2 --scenario s1-full-session   # one simulated-learner scenario
uv run --script evals/e2e/run.py --stage 1                              # unattended generation from the OpenStax example
```

Stage 1 drives the generator skill as a user would: `examples/statistics-openstax/e2e/answers.yaml`
holds the learner profile, the answers to the questions the generator may ask and the approval
text, and the driver types them as ordinary turns (the skill has no test mode). Stage 2 runs five
scenarios on a frozen fixture course built from the same book: a scripted learner answers
closed exercises from the key with a chosen error pattern, a cheap tool-less model writes the
open answers, and every event, score, card and date is compared with values computed before
any model call. Design: [`e2e.md`](e2e.md); how to run and extend it:
[`evals/e2e/README.md`](../evals/e2e/README.md).

## Adding a test or an eval

**Rule: every fix leaves a regression check behind.** A maintenance history entry
(`study.py fix add`) has a `regression_eval` field; the generated history view prints
`MISSING` when it is empty.

Choose the layer by the nature of the failure:

1. **A script computed or stored something wrong, or accepted bad input** → a pytest test in
   the matching `tests/test_*.py`. Reproduce the failure first (the test must fail), then fix.
2. **The model did the wrong thing while following a skill** → first ask whether a script can
   make the wrong thing impossible (a validation, a closed value, a command that hides the
   answer). If yes, do that and add a pytest test: it is cheaper and certain. Example: the
   model logged `"exercise": 1` instead of `"1"` and score lookups missed it; the fix was to
   normalise identifiers in `events add` (`test_identifiers_are_normalised_to_text`), not a
   sentence in a skill.
3. **Only behaviour can show it** (what the model says or does, in which order) → a behaviour
   case.

To add a behaviour case, create `evals/behavior/cases/<name>.yaml`:

```yaml
name: grader-accepts-equivalent-notation      # = the file name
tags: [grader]
guards: >-                                     # required: the rule or history id this protects
  2026-05-03-mycourse-04: "{}" was marked wrong although the notes accept it for the empty set.
fixture:
  setup:                                       # argument lists for the study tool; a trailing list/map is passed with --from
    - [plan, propose, --write]
    - [step, start, 1]
    - [step, done, 1]
turns:
  - say: "give me exercise 2"                  # what the learner types, in the course's learning language
    checks:                                    # checked against this turn only
      - {type: tool_call, tool: Read, path: "keys/", equals: 0, why: "key stays closed"}
  - say: "1 {1,2,3}  2 {1,2}  3 {}  4 {3}"
checks:                                        # checked after the last turn
  - {type: events, where: {type: item, exercise: "2", correct: true}, equals: 4}
```

Check types: `reply_contains` / `reply_not_contains` (`pattern`), `tool_call` (`tool`, optional
`input` regex over the call's input, optional `path` regex over the file path, `min`/`max`/
`equals`), `events` (`where`, counts), `state` (`path`, `equals`/`not_null`/`is_null`),
`incidents` (`record`, `category`, counts), `ends_with_question`, `language` (`expected`: a
language detected by stop words, `es` `pt` `en`, or by script: `ja` `zh` `ko` `ar` `he` `el` `ru`
`hi` `th`), `text_before_tool` (optional `input` regex, default `events add|cards review`: in each
turn of its scope, some text comes before the first matching call), `judge` (`rubric`; case-level
only).

Fixture options: `now`, `now_at_session`, `setup` (study-tool commands), `language` (generate
the course for another learning language), `locale` (a `--locale` file, path relative to the
kit; `tests/fixtures/locales/` has `ja.yaml`, `ar.yaml`, `pt-BR.yaml`) and `config` (a mapping
merged into the example `course.yaml`, for example to enable a module). Give each check a `why`: it is printed when the check fails.

Then: `uv run --extra dev -m pytest tests/test_eval_harness.py` (the case is valid and its fixture builds),
run the case once against the **unfixed** skill to see it fail, fix, and run it again
(`--runs 3` for anything subtle).

**When adding a feature**: add its deterministic tests with it; if it adds or changes a
command, the command lint in `test_principles.py` already covers every mention; if it changes
what a skill should do in a session, add one behaviour case stating the new expectation.

## Cost discipline

- Layer 1 runs on every change; it is the only layer a hook or CI should run automatically.
- Layer 2 runs when a skill, template, fragment or instruction file changed, on the cases
  whose tags match, with `--max-cost-usd`. The full set before a release.
- Prefer moving a behaviour into a script over guarding it with a model-graded eval.
