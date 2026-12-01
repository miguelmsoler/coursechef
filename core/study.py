#!/usr/bin/env python3
# /// script
# requires-python = "==3.12.*"
# dependencies = ["pillow", "pypdf", "pypdfium2", "pyyaml"]
# ///
"""Entry point of the study tools.

    uv run --script tools/study.py <command> [...]      (inside a generated course)
    uv run --script core/study.py scaffold ...          (inside the kit)

uv is the only thing that has to be installed: the header above tells it which Python and which
packages this script needs, and it resolves them per run from its own cache, writing nothing
into the course folder. Run `uv run --script tools/study.py --help` for the command list.

The header is the single place that decides a run's packages. This one, the kit's, carries the
`core` and `pdf` extras (generation reads the material's PDFs); the generator writes a course's
own header from the extras that course declares in `course.yaml` (`requires:`).

Works with `python -I` (isolated mode) too: the package folder is added to the import path
explicitly, so the tools can also be run by an interpreter that already has the packages.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if __name__ == "__main__":
    from coursechef import cli
    from coursechef.io import run
    run(cli.main)
