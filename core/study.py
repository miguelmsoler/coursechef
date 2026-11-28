#!/usr/bin/env python3
"""Entry point of the study tools.

    python tools/study.py <command> [...]        (inside a generated course)
    python core/study.py scaffold ...            (inside the kit)

Run `python tools/study.py --help` for the command list. Works with `python -I`
(isolated mode): the package folder is added to the import path explicitly.
If the shared environment created by `study.py setup` exists, the command is
re-run inside it, so callers never need to activate anything.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from coursechef import deps  # noqa: E402

if __name__ == "__main__":
    deps.reexec_in_venv(str(Path(__file__).resolve()), sys.argv[1:])
    from coursechef import cli  # noqa: E402  (after the re-exec: cli needs PyYAML)
    from coursechef.io import run  # noqa: E402
    run(cli.main)
