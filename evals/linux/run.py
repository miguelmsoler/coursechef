#!/usr/bin/env python3
# /// script
# requires-python = "==3.12.*"
# dependencies = []
# ///
"""Linux first-run check: a clean Debian container with no Python and no uv.

    uv run --script evals/linux/run.py              # build the image, run every step, print a summary
    uv run --script evals/linux/run.py --keep       # leave the container running for inspection
    uv run --script evals/linux/run.py --no-cache   # rebuild the image from scratch

Needs only Docker on the host. Exit code 0 when every step passed, 1 otherwise.
The steps are plain commands run with `docker exec`, because the container has no Python to run a
script of ours: that absence is the point of the test.
"""
from __future__ import annotations

import argparse
import io
import subprocess
import sys
import tarfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
IMAGE = "coursechef-linux-check"
BARE = "coursechef-linux-bare"
NAME = "coursechef-linux-check-run"
COURSE = "/work/course dir with spaces ñ"
EXAMPLE = "/kit/examples/mini-course/proposal"
UV = 'export PATH="$HOME/.local/bin:$PATH"; '

# (name, shell command, working directory)
STEPS = [
    ("python and uv are really absent",
     "! command -v python3 && ! command -v python && ! command -v uv && ! command -v pdftoppm "
     "&& ! command -v ffmpeg && ! command -v xdg-open && echo 'nothing installed'", "/work"),
    ("install uv (curl)", "curl -LsSf https://astral.sh/uv/install.sh | sh", "/work"),
    ("uv run --script core/study.py doctor",
     UV + "uv run --script /kit/core/study.py doctor", "/work"),
    ("generate the mini course (path with spaces and non-ASCII)",
     UV + f'uv run --script /kit/core/study.py scaffold new --config {EXAMPLE}/course.yaml '
          f'--guide {EXAMPLE}/guide.md --index {EXAMPLE}/units.yaml --locale {EXAMPLE}/locale.yaml '
          f'--dest "{COURSE}"', "/work"),
    ("course: doctor", UV + "uv run --script tools/study.py doctor", COURSE),
    ("course: brief", UV + "uv run --script tools/study.py brief", COURSE),
    ("course: check", UV + "uv run --script tools/study.py check", COURSE),
    # The guards that check what the repository publishes ask git for the file list, and .git is
    # deliberately not shipped here, so those tests skip inside the container. They are
    # maintainer-time checks and run on the host instead.
    ("test suite (pytest -q, no locale set)",
     UV + "env | grep -E '^(LANG|LC_)' ; echo 'locale vars above (none = unset)'; "
          "uv run --extra dev --extra pdf --extra audio -m pytest -q", "/kit"),
]


def sh(args, **kw):
    return subprocess.run(args, text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)


def published_files() -> list[str]:
    """What a clone or a zip of this repository would carry: the tracked files plus the new ones
    that are not ignored, asked of git itself. That is exactly what this check simulates --
    somebody who downloads the repository and starts from nothing -- and it needs no hand-kept
    list of local folders to stay in step with the ignore rules: caches, generated eval results,
    the maintainer's own local folder and, above all, the virtual environment that a plain
    `uv run` from the root leaves behind (tens of megabytes of macOS binaries, which have no
    business inside a Debian container) are ignored, so they are not published and do not travel.

    `.git` itself is never listed, so it is not shipped: that is deliberate, see the test step.
    Nothing the steps need is ignored (checked: the entry point, the mini-course example,
    `pyproject.toml`, the tests and this folder are all published); `uv.lock` is ignored, so the
    test step resolves its packages from `pyproject.toml`, which is what a fresh download does.
    If the eval ever needs a file that is ignored, add it here by name, on purpose."""
    try:
        done = subprocess.run(["git", "-C", str(KIT), "ls-files", "-z", "--cached", "--others",
                               "--exclude-standard"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise SystemExit(f"this check ships what git says the repository publishes, and git did not run: {e}")
    if done.returncode:
        raise SystemExit(f"this check ships what git says the repository publishes, and {KIT} is not a git "
                         f"repository: {done.stderr.decode('utf-8', 'replace').strip()}")
    names = sorted(n for n in done.stdout.decode("utf-8", "replace").split("\0") if n)
    if not names:
        raise SystemExit(f"git lists no published file under {KIT}: there would be nothing to check")
    return names


def ship_kit() -> None:
    """Copy into the container, at /kit, exactly what a clone or a zip of the repository carries."""
    names = published_files()
    folders = sorted({p.as_posix() for name in names for p in Path(name).parents if p.as_posix() != "."})
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        tar.add(KIT, arcname="kit", recursive=False)              # the folders first, so tar carries their modes
        for folder in folders:
            tar.add(KIT / folder, arcname=f"kit/{folder}", recursive=False)
        for name in names:
            path = KIT / name
            if path.is_file():                                    # a deleted-but-still-listed file is not shipped
                tar.add(path, arcname=f"kit/{name}", recursive=False)
    print(f"shipping {len(names)} files, {len(buf.getvalue()) / 1e6:.1f} MB (what git publishes)")
    p = subprocess.run(["docker", "cp", "-", f"{NAME}:/"], input=buf.getvalue(), stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    if p.returncode:
        raise SystemExit(f"cannot copy the kit into the container: {p.stdout.decode(errors='replace')}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep", action="store_true", help="leave the container running")
    ap.add_argument("--no-cache", action="store_true", help="rebuild the image from scratch")
    a = ap.parse_args()
    if sh(["docker", "info"]).returncode:
        print("Docker is not available.")
        return 1
    t0 = time.time()
    ctx = str(KIT / "evals" / "linux")
    for target, tag in (("bare", BARE), ("base", IMAGE)):
        build = ["docker", "build", "-q", "-f", str(KIT / "evals" / "linux" / "Dockerfile"),
                 "--target", target, "-t", tag] + (["--no-cache"] if a.no_cache else []) + [ctx]
        b = sh(build)
        if b.returncode:
            print(b.stdout)
            return 1
    print(f"image build: {time.time() - t0:.0f}s")
    fmt = "{{.Size}} {{.Architecture}}"
    size, arch = sh(["docker", "image", "inspect", IMAGE, "--format", fmt]).stdout.split()
    print(f"image size: {int(size) / 1e6:.0f} MB, arch: {arch}")

    # The bare machine: record what the documented install line does when curl is missing.
    bare = sh(["docker", "run", "--rm", BARE, "bash", "-c", "curl -LsSf https://astral.sh/uv/install.sh | sh"])
    print("\nbare image (no curl), install line says:", bare.stdout.strip().splitlines()[-1:] or bare.returncode)

    sh(["docker", "rm", "-f", NAME])
    sh(["docker", "run", "-d", "--name", NAME, IMAGE, "sleep", "infinity"])
    results, start = [], time.time()
    try:
        ship_kit()
        for name, cmd, cwd in STEPS:
            t = time.time()
            p = sh(["docker", "exec", "-w", cwd, NAME, "bash", "-c", "set -o pipefail; " + cmd])
            ok = p.returncode == 0
            results.append((name, ok, time.time() - t))
            print(f"\n=== {'PASS' if ok else 'FAIL'}  {name}  ({time.time() - t:.1f}s)")
            lines = p.stdout.rstrip().splitlines()
            print("\n".join(lines[-12:] if ok else lines[-60:]))
    finally:
        if not a.keep:
            sh(["docker", "rm", "-f", NAME])
    print(f"\n--- summary (checks took {time.time() - start:.0f}s) ---")
    for name, ok, secs in results:
        print(f"{'PASS' if ok else 'FAIL'}  {secs:6.1f}s  {name}")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
