# Evals

Two layers (details and how to add a case: `docs/evals.md`).

| Layer | Where | Calls a model | When |
| --- | --- | --- | --- |
| Deterministic tests | `tests/` | no | always: `uv run --extra dev -m pytest` |
| Behavioural evals of the generated study skills | `evals/behavior/` | yes | on demand: `uv run --script evals/behavior/run.py` |
| Plugin evals of the generator skill | `evals/plugin/` | yes | on demand: `claude plugin eval . --threshold 0.8` |

`evals/behavior/results/` and `evals/plugin/results/` hold run outputs and are not source.
