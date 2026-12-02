#!/usr/bin/env python3
# /// script
# requires-python = "==3.12.*"
# dependencies = ["pillow", "pypdf", "pypdfium2", "pyyaml"]
# ///
"""End-to-end test of the kit (docs/e2e.md): unattended generation and simulated learners.

    uv run --script evals/e2e/run.py --list
    uv run --script evals/e2e/run.py --dry-run                      # validate, build fixtures, expectations; no model
    uv run --script evals/e2e/run.py --stage 2 --scenario s1-full-session
    uv run --script evals/e2e/run.py --stage 1                      # generate a course from the OpenStax example
    uv run --script evals/e2e/run.py --stage all --max-cost-usd 12

Running it is the deliberate act of the person who launches it: the driver types the answers
and the approval of `examples/statistics-openstax/e2e/answers.yaml` as user turns. These runs
call the model on your account; the test suite never runs them.
Exit codes: 0 all passed; 1 a failure or invalid input; 2 stopped by a cost ceiling.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import driver  # noqa: E402

# Model pins: full ids, recorded in results.json together with `claude --version`.
MODELS = {
    "generator": "claude-sonnet-5-5",
    "tutor": "claude-sonnet-5-5",
    "learner": "claude-haiku-5-5",   # open answers only; no tools, empty folder
    "judge": "claude-haiku-5-5",     # reserved; no scenario uses a judge today
}
BUDGETS = {"stage1": 4.0, "stage1_turn": 1.5, "stage1_timeout": 1200,
           "scenario": 2.0, "suite": 12.0, "turn": 1.0, "turn_timeout": 600}
ANSWERS = driver.KIT / "examples" / "statistics-openstax" / "e2e" / "answers.yaml"
EXPECTED = driver.KIT / "examples" / "statistics-openstax" / "e2e" / "expected.yaml"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stage", choices=["1", "2", "all"], default="2")
    p.add_argument("--scenario", default="*", help="glob over scenario names (stage 2)")
    p.add_argument("--chain", action="store_true",
                   help="after stage 1, run a short session against the generated course (range checks only)")
    p.add_argument("--max-cost-usd", type=float, default=BUDGETS["suite"], help="ceiling for the whole run")
    p.add_argument("--scenario-cost-usd", type=float, default=BUDGETS["scenario"])
    p.add_argument("--stage1-cost-usd", type=float, default=BUDGETS["stage1"])
    p.add_argument("--list", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="validate inputs, build fixtures, compute expectations")
    p.add_argument("--keep", action="store_true", help="copy every course into the results, also on success")
    p.add_argument("--out", help="results folder (default: evals/e2e/results/<timestamp>)")
    args = p.parse_args(argv)

    data = driver.load_fixture_data()
    scenarios = [s for s in driver.load_scenarios() if fnmatch.fnmatch(s["name"], args.scenario)]
    problems = [x for s in scenarios for x in driver.validate_scenario(s, data)]
    answers = driver.load_answers(ANSWERS)
    problems += [f"answers.yaml: {x}" for x in driver.validate_answers(answers)]
    if problems:
        print("INVALID INPUT:\n- " + "\n- ".join(problems))
        return 1
    if args.list:
        for s in scenarios:
            print(f"{s['name']:28} [{', '.join(s.get('tags') or [])}]  guards: {s['guards']}")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"   # unique even for parallel runs
    root = Path(tempfile.gettempdir()) / "coursechef-e2e" / stamp
    out = Path(args.out) if args.out else HERE / "results" / stamp
    if args.dry_run:            # a dry run leaves nothing behind: its expectations go to the temp folder
        out = root / "dry-run"
    suite = driver.Budget(args.max_cost_usd)
    opts = {"dry_run": args.dry_run, "keep": args.keep, "turn_budget": BUDGETS["turn"],
            "timeout": BUDGETS["turn_timeout"], "scenario_cap": args.scenario_cost_usd, "chain": args.chain}
    report = {"when": stamp, "models": MODELS, "budgets": dict(BUDGETS, suite=args.max_cost_usd),
              "claude_version": None if args.dry_run else driver.relay.claude_version(),
              "config_dir": driver.relay.claude_account(), "stages": []}
    if not args.dry_run:
        print(f"every scenario is a real Claude Code session, charged to the login in "
              f"{report['config_dir']}\n")
    stopped = False

    if args.stage in ("1", "all"):
        if args.dry_run:
            print("stage 1: answers.yaml valid; no model called")
        else:
            budget = driver.Budget(args.stage1_cost_usd, parent=suite)
            s1 = driver.run_stage1(ANSWERS, EXPECTED, root, out / "stage1", MODELS, budget,
                                   dict(opts, turn_budget=BUDGETS["stage1_turn"], timeout=BUDGETS["stage1_timeout"]))
            report["stages"].append(s1)
            print_result(s1["name"], s1["passed"], s1["cost"], s1["checks"], s1["results"])
            # Stage 1 stopped by its own ceiling is a stage-1 failure; the run goes on to stage 2
            # while the suite has money left (the suite ceiling is what stops the run).
            stage1_capped = any(c["type"] == "s1.run" and "ceiling" in c["detail"] for c in s1["checks"])
            report["stage1_stopped_by_cost"] = stage1_capped
            stopped = suite.remaining() < 0.25
            if args.chain and not stopped and Path(s1["dest"], "course.yaml").exists():
                chain = driver.run_chain(Path(s1["dest"]), answers, root, out / "chain", MODELS,
                                         driver.Budget(args.scenario_cost_usd, parent=suite), opts)
                report["stages"].append(chain)
                print_result(chain["name"], chain["passed"], chain["cost"], chain["checks"], chain["results"])

    if args.stage in ("2", "all") and not stopped:
        for sc in scenarios:
            if not args.dry_run and suite.remaining() < 0.25:
                stopped = True
                print(f"STOP  {sc['name']}: suite cost ceiling reached")
                break
            r = driver.run_scenario(sc, root, out, MODELS, suite, opts)
            report["stages"].append(r)
            if args.dry_run:
                exp = r["expected"]
                print(f"ok    {sc['name']}: fixture built; expected {len(exp['items'])} item event(s), "
                      f"ratio {exp['ratio']['value']}, {exp['cards']['expected']} card(s)")
                continue
            failed = [c for a in r["attempts"][-1:] for c in a["failed"]]
            print_result(r["name"], r["passed"], r["cost"], failed, r["results"],
                         attempts=len(r["attempts"]))
            stopped = stopped or r["stopped_by_cost"]

    report["cost_usd"] = round(suite.spent, 4)
    report["stopped_by_cost"] = stopped
    if not args.dry_run:
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                                          encoding="utf-8")
        passed = sum(1 for s in report["stages"] if s["passed"])
        print(f"\n{passed}/{len(report['stages'])} passed, ${suite.spent:.2f}. Details: {out / 'results.json'}")
    else:
        print(f"\ndry run: {len(scenarios)} scenario(s) valid, fixtures built, no model called")
    shutil.rmtree(root, ignore_errors=True)
    if stopped:
        return 2
    return 0 if all(s["passed"] for s in report["stages"]) else 1


def print_result(name, passed, cost, failed_checks, where, attempts=1) -> None:
    mark = "PASS" if passed else "FAIL"
    print(f"{mark}  {name}  (${cost:.2f}{', ' + str(attempts) + ' attempts' if attempts > 1 else ''})")
    for c in failed_checks:
        if not c["ok"]:
            print(f"      x {c['type']} [{c.get('class')}]: {c['detail']}" + (f"  ({c['why']})" if c.get("why") else ""))
    print(f"      artifacts: {where}")


if __name__ == "__main__":
    sys.exit(main())
