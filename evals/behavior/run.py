#!/usr/bin/env python3
# /// script
# requires-python = "==3.12.*"
# dependencies = ["pillow", "pypdf", "pypdfium2", "pyyaml"]
# ///
"""Run the behavioural evals of the study skills against Claude Code (headless).

    uv run --script evals/behavior/run.py --list
    uv run --script evals/behavior/run.py --dry-run                 # build fixtures, validate cases, call no model
    uv run --script evals/behavior/run.py --case "grader-*" --model sonnet
    uv run --script evals/behavior/run.py --tag smoke --max-cost-usd 2

These runs call the model on your account: they are run on demand, never by the test suite.
Exit codes: 0 all cases passed; 1 a case failed or was invalid; 2 stopped by the cost ceiling.
See docs/evals.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import relay  # noqa: E402  (the turn relay shared with evals/e2e)

ALLOWED_TOOLS = relay.STUDY_TOOLS


def ask(prompt: str, cwd: Path, model: str | None, session: str | None, extra_dir: Path | None,
        budget: float, timeout: int, tools: list[str] | None) -> dict:
    """One headless turn (see evals/relay.py)."""
    return relay.ask(prompt, cwd, model=model, session=session, budget=budget, timeout=timeout, tools=tools,
                     add_dirs=[extra_dir] if extra_dir else None, scratch=extra_dir)


def run_case(case: dict, root: Path, args, spent: float) -> dict:
    dest = root / case["name"] / "course"
    course = harness.build_fixture(case, dest)
    work = dest.parent / "course-work"
    result = {"name": case["name"], "guards": case["guards"], "checks": [], "turns": [], "cost": 0.0,
              "course": str(dest)}
    if args.dry_run:
        result["passed"] = True
        result["checks"].append({"type": "dry-run", "ok": True, "detail": "fixture built, no model called", "why": ""})
        return result
    turns, says, session = [], [], None
    for spec in case["turns"]:
        if args.max_cost_usd and spent + result["cost"] >= args.max_cost_usd:
            result["stopped"] = "cost ceiling reached"
            break
        turn = ask(spec["say"], dest, args.model or case.get("model"), session, work,
                   args.turn_budget_usd, args.timeout, ALLOWED_TOOLS)
        session = turn["session_id"] or session
        result["cost"] += turn["cost"]
        turns.append(turn)
        says.append(spec["say"])
        result["turns"].append({"say": spec["say"], "reply": harness.reply_of(turn),
                                "tools": [{"name": c["name"], "input": c["input"]} for c in turn["tools"]],
                                "error": turn["error"], "thinking": turn.get("thinking") or [],
                                "tool_results": turn.get("tool_results") or [], "denials": turn.get("denials") or []})
        for check in spec.get("checks") or []:
            if check["type"] != "judge":
                r = harness.run_check(check, turns, course, scope=[turn])
                r["turn"] = len(turns)
                result["checks"].append(r)
        if turn["error"]:
            break
    if turns:
        for check in case.get("checks") or []:
            if check["type"] != "judge":
                result["checks"].append(harness.run_check(check, turns, course))
        result["checks"] += harness.builtin_checks(turns, course)
        judges = [c for c in (case.get("checks") or []) if c["type"] == "judge"]
        for check in judges if not args.no_judge else []:
            verdict = ask(harness.judge_prompt(check["rubric"], turns, says), Path(tempfile.gettempdir()),
                          args.judge_model, None, None, 0.25, 180, [])
            result["cost"] += verdict["cost"]
            text = harness.reply_of(verdict).strip()
            result["checks"].append({"type": "judge", "ok": text.upper().startswith("PASS"),
                                     "detail": text[:300], "why": check.get("why", check["rubric"][:80])})
    result["passed"] = bool(turns) and "stopped" not in result and all(c["ok"] for c in result["checks"])
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--case", default="*", help="glob over case names")
    p.add_argument("--tag", action="append", help="run cases having any of these tags")
    p.add_argument("--model", help="model for the skills under test (default: the case's, else your default)")
    p.add_argument("--judge-model", default="haiku")
    p.add_argument("--no-judge", action="store_true", help="skip LLM-judge checks (deterministic checks only)")
    p.add_argument("--runs", type=int, default=1, help="repetitions per case (behaviour is stochastic)")
    p.add_argument("--max-cost-usd", type=float, default=5.0, help="stop launching turns past this total")
    p.add_argument("--turn-budget-usd", type=float, default=1.0)
    p.add_argument("--timeout", type=int, default=600, help="seconds per turn")
    p.add_argument("--list", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--keep", action="store_true", help="keep the fixture courses for inspection")
    p.add_argument("--out", help="results folder (default: evals/behavior/results/<timestamp>)")
    args = p.parse_args()

    cases = [c for c in harness.load_cases() if fnmatch.fnmatch(c["name"], args.case)
             and (not args.tag or set(args.tag) & set(c.get("tags") or []))]
    problems = [x for c in cases for x in harness.validate_case(c)]
    if problems:
        print("INVALID CASES:\n- " + "\n- ".join(problems))
        return 1
    if args.list:
        for c in cases:
            print(f"{c['name']:40} [{', '.join(c.get('tags') or [])}]  guards: {c['guards']}")
        return 0
    if not cases:
        print("no cases selected")
        return 1

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(tempfile.gettempdir()) / "coursechef-evals" / stamp
    account = relay.claude_account()
    if not args.dry_run:
        print(f"every case is a real Claude Code session, charged to the login in {account}\n")
    results, spent, stopped = [], 0.0, False
    for case in cases:
        for n in range(args.runs):
            r = run_case(case, root / f"run{n + 1}", args, spent)
            spent += r["cost"]
            results.append(r)
            mark = "PASS" if r["passed"] else "FAIL"
            print(f"{mark}  {r['name']}  (${r['cost']:.2f})")
            for c in r["checks"]:
                if not c["ok"]:
                    print(f"      x {c['type']}: {c['detail']}" + (f"  [{c['why']}]" if c.get("why") else ""))
            if r.get("stopped"):
                stopped = True
                break
        if stopped:
            break
    summary = {"when": stamp, "model": args.model, "config_dir": account,
               "passed": sum(r["passed"] for r in results),
               "total": len(results), "cost_usd": round(spent, 4), "stopped_by_cost": stopped, "results": results}
    if not args.dry_run:
        out = Path(args.out) if args.out else Path(__file__).resolve().parent / "results" / stamp
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n{summary['passed']}/{summary['total']} passed, ${spent:.2f}. Details: {out / 'results.json'}")
    else:
        print(f"\ndry run: {len(results)} fixture(s) built and {len(cases)} case(s) valid")
    if not args.keep:
        shutil.rmtree(root, ignore_errors=True)
    else:
        print(f"fixtures kept in {root}")
    if stopped:
        return 2
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
