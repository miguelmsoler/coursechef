# Getting uv ready (read by the course-generator skill, step 2)

The learner does not type commands and may never have heard of Python. The only thing the kit
ever installs is **uv**, a small, widely used program that runs Python scripts. Everything the
kit and a generated course run goes through it, and uv fetches Python 3.12 and the packages by
itself when they are missing. You do all of it; the learner only answers yes or no.

## 1. Is uv there?

Run `uv --version`. If it prints a version, go to section 3. If the command is not found, also
try the full paths in section 2 before concluding that uv is missing.

## 2. uv is missing: install it, after asking

Ask once, in plain words, at the end of a message. For example: "To build the course I need uv,
a small free program that runs the course's tools and fetches what they need. It is not
installed on this computer. May I install it? It goes into your user folder, needs no
administrator password and takes under a minute." Do not install anything before a yes.

Then, on the learner's system:

- Windows: the official installer,
  `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`;
  if it is blocked, `winget install --id=astral-sh.uv -e --accept-source-agreements --accept-package-agreements`.
  Not the `sh` installer, even where a POSIX shell is at hand: it unpacks the download with
  `unzip`, which it does not check for before starting and Git for Windows does not carry, so it
  fails after downloading.
- macOS: the official installer, `curl -LsSf https://astral.sh/uv/install.sh | sh`
  (`brew install uv` when Homebrew is installed and the installer is blocked).
- Linux: the official installer, `curl -LsSf https://astral.sh/uv/install.sh | sh`
  (or `wget -qO- https://astral.sh/uv/install.sh | sh` when curl is missing).

This session may not see the new `uv` on its PATH yet; call it by its full path. The official
installer puts it in `~/.local/bin/uv` (`~/.local/bin/uv.exe` on Windows); winget links it in
`%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe`; Homebrew in `/opt/homebrew/bin/uv` or
`/usr/local/bin/uv`; cargo in `~/.cargo/bin/uv`; Linuxbrew in
`/home/linuxbrew/.linuxbrew/bin/uv`. Wherever it lands, use that full path (in quotes when it
has spaces) in place of `uv` for the rest of the generation.

There is no second route. If uv cannot be installed (no network access to its site, a policy
that blocks it), stop and tell the learner plainly what failed, with the last lines of the
error; do not continue, and do not try to install Python another way.

## 3. Everything runs through uv

During generation and maintenance, every kit command is

`uv run --script "KIT/core/study.py" <command>`

and inside a generated course it is `uv run --script tools/study.py <command>`. The script's
own header pins the Python it needs (`requires-python = "==3.12.*"`, an exact version and not
a floor: a floor makes uv fetch the newest CPython instead) and declares its packages, so uv
resolves them
per run from its cache: nothing is created inside the course folder, no environment is
managed, and the first run on a machine with no Python installs one by itself (it may take a
minute and needs network access once).

1. `uv run --script "KIT/core/study.py" doctor` once, to confirm the machine is ready.
2. If it reports a problem, say in plain words what it is and what you will do about it before
   doing it; do not install anything beyond what `doctor` names (no other runtimes, no system
   programs, no browser plugins).
3. Run `doctor` again until it reports that all is ready.
