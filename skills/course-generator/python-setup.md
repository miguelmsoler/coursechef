# Getting Python ready (read by the course-generator skill, step 2)

The learner does not type commands and may never have heard of Python. You find a working
Python, install one if there is none (only after asking), and then let the kit install its
packages. Everything below is done by you; the learner only answers yes or no.

## 1. Find a working Python 3.9 or newer

Try these in order and keep the **first that prints `Python 3.x` with x ≥ 9**:

1. `python --version`
2. `python3 --version`
3. `py -3 --version` (Windows launcher)
4. the kit's shared environment, if an earlier course created it:
   `~/.coursechef/venv/Scripts/python.exe --version` (Windows) or
   `~/.coursechef/venv/bin/python --version` (macOS, Linux)
5. a Python installed earlier with uv: `uv python find 3.12`, calling uv by one of the places
   listed in section 2 when `uv` alone is not found

Existing on the PATH is not enough: on Windows, `python` can be a placeholder that only opens
the Microsoft Store and prints "Python was not found". Call the one that works **PY** and use it as
`PY -I "KIT/core/study.py" ...` for the rest of the generation (a full path goes in quotes when
it contains spaces).

If one is found, go to section 3.

## 2. None found: install one, after asking

Ask once, in plain words, at the end of a message. For example: "To build the course I need
Python, a free program that runs the course's tools. It is not installed on this computer. May
I install it? It goes into your user folder, needs no administrator password and takes a
couple of minutes." Do not install anything before a yes.

**Primary path: uv**, the same on every system. uv is a small, widely used installer that
downloads an official Python build into the user's own folder: no administrator rights, no
password prompt (which you could not type), and that Python always includes everything the
kit's setup needs. Steps:

1. Get uv, unless `uv --version` already works (also try the full paths below):
   - Windows: the official installer,
     `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`;
     if it is blocked, `winget install --id=astral-sh.uv -e --accept-source-agreements --accept-package-agreements`.
   - macOS: `brew install uv` when Homebrew is installed; otherwise the official installer:
     `curl -LsSf https://astral.sh/uv/install.sh | sh`.
   - Linux: the official installer, `curl -LsSf https://astral.sh/uv/install.sh | sh`
     (or `wget -qO- https://astral.sh/uv/install.sh | sh` when curl is missing).
   This session may not see the new `uv` on its PATH yet; call it by its full path: the official
   installer puts it in `~/.local/bin/uv` (`~/.local/bin/uv.exe` on Windows); winget links it in
   `%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe`; Homebrew in `/opt/homebrew/bin/uv` or
   `/usr/local/bin/uv`.
2. `uv python install 3.12` (a version every package the kit uses has ready-made builds for).
   Then also `uv python install 3.12 --default`, which adds `python` and `python3` commands for
   future sessions; if this uv refuses the flag, skip it: courses find the shared environment
   by themselves.
3. `uv python find 3.12` prints the interpreter's full path: that is **PY**.

**Fallbacks**, only when uv cannot be installed (no network access to its site, a policy that
blocks it). Tell the learner which one you are trying and why:

- Windows: `winget install --id=Python.Python.3.12 -e --scope user --accept-source-agreements --accept-package-agreements`.
  The new `python` is not on this session's PATH: find it with `py -3 --version` or under
  `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`.
- macOS: `brew install python@3.12` when Homebrew is installed. Otherwise the official
  installer from python.org: download the macOS package and open it; the learner clicks
  through the installer window (it may ask for their Mac password, which they type in that
  window, not to you).
- Linux: the system package manager (`apt install python3 python3-venv`, `dnf install python3`,
  `pacman -S python`, …) needs an administrator password, which you cannot type. On a desktop,
  run it through `pkexec` (for example `pkexec apt install -y python3 python3-venv`): a
  password window opens and the learner types their password there, not to you; say so before
  running it. Only if there is no such window (a server, no desktop), as the very last resort,
  explain in plain words that this one step needs their password and offer them the exact line
  to paste into this chat after an exclamation mark, which runs it in their own terminal.

After installing, search again as in section 1 (by full path if needed). If nothing works,
stop and tell the learner plainly what failed, with the error's last lines; do not continue
without Python.

## 3. The kit's packages

1. `PY -I "KIT/core/study.py" doctor --extras <extras>` (`pdf` when the material has PDFs,
   plus `audio` when it has recordings to listen to).
2. If it reports something missing, ask once in plain words ("the course needs a few free
   add-ons for reading PDFs; may I install them? They go into one folder in your user folder,
   `~/.coursechef`, shared by all your courses"), then run the `setup` command `doctor` printed,
   with **PY** in place of `python`. If setup says this Python cannot create a virtual
   environment, install one with uv (section 2) and use that.
3. Run `doctor` again until it says everything needed is installed.

From then on the shared environment holds a working Python: `~/.coursechef/venv/Scripts/python.exe`
(Windows) or `~/.coursechef/venv/bin/python`. Generated courses fall back to it when `python`
is not found, so nothing else needs to be on the PATH.
