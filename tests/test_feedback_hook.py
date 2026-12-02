"""The feedback-first guard (adapters/claude/templates/hooks/feedback_first.py): once a key was read
in the turn, nothing is written or recorded until reply text has reached the learner."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from conftest import KIT

HOOK = KIT / "adapters" / "claude" / "templates" / "hooks" / "feedback_first.py"
spec = importlib.util.spec_from_file_location("feedback_first", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def prompt(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def call(command=None, name="Bash", **inp):
    if command is not None:
        inp["command"] = command
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


def result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}


def text(t):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}


def thinking(t):
    return {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": t}]}}


def lines(*entries):
    return [json.dumps(e) + "\n" for e in entries]


KEY = 'cd "C:/x/course" && python tools/study.py unit key 01 --exercise 1'
WRITE = {"tool_name": "Write", "tool_input": {"file_path": "/tmp/events.json", "content": "[]"}}
RECORD = {"tool_name": "Bash", "tool_input": {"command": "python tools/study.py events add --from /tmp/e.json"}}


def test_key_read_without_reply_text_blocks_writes_and_recording():
    turn = lines(prompt("1 true, 2 true"), call(KEY), result(), thinking("Three of four are right..."))
    for c in (WRITE, RECORD, {"tool_name": "Bash", "tool_input": {"command": "python tools/study.py step done 2"}}):
        code, message = hook.decide(c, turn)
        assert code == 2 and "thinking" in message.lower() and "end your reply there" in message and "1 true, 2 true" in message


def test_reply_text_after_the_key_lets_everything_through():
    turn = lines(prompt("1 true, 2 true"), call(KEY), result(), text("You got 1 right; 2 is false because..."))
    assert hook.decide(WRITE, turn) == (0, "")
    assert hook.decide(RECORD, turn) == (0, "")


def test_reads_and_turns_without_a_key_are_never_blocked():
    turn = lines(prompt("1 true"), call(KEY), result())
    for command in ("python tools/study.py brief", "python tools/study.py events query --unit 01",
                    "python tools/study.py step --help"):
        assert hook.decide({"tool_name": "Bash", "tool_input": {"command": command}}, turn)[0] == 0
    assert hook.decide({"tool_name": "Read", "tool_input": {"file_path": "x"}}, turn)[0] == 0
    no_key = lines(prompt("let's start"), call("python tools/study.py brief"), result())
    assert hook.decide(WRITE, no_key)[0] == 0 and hook.decide(RECORD, no_key)[0] == 0


def test_only_the_current_turn_counts():
    earlier = lines(prompt("1 true"), call(KEY), result(), text("Well done..."), prompt("ok, next"))
    assert hook.decide(WRITE, earlier)[0] == 0
    # text written in an earlier turn does not cover a key read in this one
    later = lines(prompt("1 true"), text("Here is exercise 2"), prompt("2 false"), call(KEY), result())
    assert hook.decide(RECORD, later)[0] == 2
    # a skill's inserted text or a tool result is not the learner's message
    skill = {"type": "user", "isMeta": True, "message": {"content": [{"type": "text", "text": "Base directory"}]}}
    assert hook.decide(RECORD, lines(prompt("2 false"), call(KEY), result(), skill))[0] == 2


def test_card_review_answers_count_as_a_key():
    turn = lines(prompt("conjunto vacio"), call("python tools/study.py cards answer C001"), result())
    review = {"tool_name": "Bash", "tool_input": {"command": "python tools/study.py cards review C001 pass"}}
    assert hook.decide(review, turn)[0] == 2
    assert hook.decide(review, turn + lines(text("Right: the empty set...")))[0] == 0


def test_the_script_fails_open_and_blocks_with_exit_2(tmp_path):
    def run(stdin):
        return subprocess.run([sys.executable, str(HOOK)], input=stdin.encode("utf-8"), capture_output=True)
    assert run("not json").returncode == 0
    assert run(json.dumps({**WRITE, "transcript_path": str(tmp_path / "missing.jsonl")})).returncode == 0
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("".join(lines(prompt("1 true"), call(KEY), result())), encoding="utf-8")
    blocked = run(json.dumps({**WRITE, "transcript_path": str(transcript)}))
    assert blocked.returncode == 2 and b"correction" in blocked.stderr


def test_a_course_registers_the_guard_and_keeps_other_settings(course):
    sys.path.insert(0, str(KIT / "adapters" / "claude"))
    import adapter
    settings = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for e in settings["hooks"]["PreToolUse"] for h in e["hooks"]]
    assert commands == [adapter.hook_command(".claude/hooks/feedback_first.py")]
    assert (course.root / ".claude" / "hooks" / "feedback_first.py").read_text(encoding="utf-8") == \
        HOOK.read_text(encoding="utf-8").replace("\r\n", "\n")
    # re-rendering keeps the learner's own settings and does not duplicate the entry
    settings["permissions"] = {"allow": ["Bash(python:*)"]}
    (course.root / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    adapter.render_hooks(course.root)
    again = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert again["permissions"] == {"allow": ["Bash(python:*)"]}
    assert len(again["hooks"]["PreToolUse"]) == 1


def test_a_course_turns_off_the_prompt_suggestion_that_would_give_a_card_away(course):
    """The suggestion completes from what this person typed before, so on the second review of a
    card it offers them their own earlier answer and one key accepts it. The hit is recorded as
    clean, so the deck draws the opposite conclusion and nothing in the data shows it happened.
    It is turned off in the course's own folder, never in a machine-wide configuration."""
    sys.path.insert(0, str(KIT / "adapters" / "claude"))
    import adapter
    settings = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["promptSuggestionEnabled"] is False
    adapter.render_hooks(course.root)       # and it survives a re-render
    again = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert again["promptSuggestionEnabled"] is False


def test_the_entry_keeps_the_two_fields_that_stop_a_silent_guard(course):
    """Both fields on the hook entry exist so that a guard which cannot run is not a quiet one, and
    both are the kind of thing a later edit drops without noticing: a cancelled hook never reaches
    the line that writes the guard log, and a shell-form command meets PowerShell on a Windows
    machine with no Git Bash. Nothing else in the suite would fail if either disappeared."""
    sys.path.insert(0, str(KIT / "adapters" / "claude"))
    import adapter
    settings = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    entries = [h for e in settings["hooks"]["PreToolUse"] for h in e["hooks"]]
    assert [h.get("shell") for h in entries] == ["bash"]
    # a cold `uv run` downloads CPython: 12.2 s measured, so the limit has to be far above it
    assert all(h.get("timeout", 0) >= 30 for h in entries)


def test_blocks_a_bounded_number_of_times_so_the_record_is_never_lost():
    turn = lines(prompt("1 true"), call(KEY), result())
    code, message = hook.decide(WRITE, turn)
    assert code == 2
    blocked = {"type": "user", "message": {"content": [
        {"type": "tool_result", "is_error": True, "content": "PreToolUse:Write hook error: " + message}]}}
    attempt = lines(call(name="Write", file_path="/tmp/e.json"), blocked)
    assert hook.decide(WRITE, turn + attempt * (hook.MAX_BLOCKS - 1))[0] == 2
    assert hook.decide(WRITE, turn + attempt * hook.MAX_BLOCKS) == (0, "")
    # a new key read (next exercise) arms it again
    again = turn + attempt * hook.MAX_BLOCKS + lines(text("Well done"), call(KEY), result())
    assert hook.decide(RECORD, again)[0] == 2


def test_stop_is_blocked_once_until_the_correction_is_recorded():
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    corrected = lines(prompt("1 true"), call(KEY), result(), text("You got 1 right; 2 is false because..."))
    code, message = hook.decide(stop, corrected)
    assert code == 2 and "events add" in message and "Do not repeat the correction" in message
    assert hook.decide({**stop, "stop_hook_active": True}, corrected) == (0, "")
    recorded = corrected + lines(call("python tools/study.py events add --from e.json"), result(), text("75 %"))
    assert hook.decide(stop, recorded) == (0, "")
    # a denied or failed recording call recorded nothing
    denied_call = call("python tools/study.py events add --from e.json; echo done")
    denied_call["message"]["content"][0]["id"] = "toolu_1"
    denial = {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True, "content": "requires approval"}]}}
    assert hook.decide(stop, corrected + lines(denied_call, denial))[0] == 2
    review = lines(prompt("cualquier"), call("python tools/study.py cards answer C001"), result(), text("Right"),
                   call("python tools/study.py cards review C001 pass"), result())
    assert hook.decide(stop, review) == (0, "")
    assert hook.decide(stop, lines(prompt("hi"), call("python tools/study.py brief"), result(), text("Hi"))) == (0, "")


def test_the_stop_hook_is_registered(course):
    settings = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    stop = settings["hooks"]["Stop"]
    assert len(stop) == 1 and "matcher" not in stop[0] and "feedback_first.py" in stop[0]["hooks"][0]["command"]


def test_block_message_is_utf8_even_with_non_latin_prompt(tmp_path):
    transcript = tmp_path / "t.jsonl"
    words = "\u7a7a\u96c6\u5408\u306f\u90e8\u5206\u96c6\u5408"  # a learner prompt in Japanese
    transcript.write_text("".join(lines(prompt(words), call(KEY), result())), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(HOOK)], capture_output=True,
                          input=json.dumps({**WRITE, "transcript_path": str(transcript)}).encode("utf-8"),
                          env={**__import__("os").environ, "PYTHONIOENCODING": "cp1252"})
    assert proc.returncode == 2
    assert words.encode("utf-8") in proc.stderr


def _shell():
    import shutil
    found = shutil.which("bash") or shutil.which("sh")
    if not found:
        import pytest
        pytest.skip("no POSIX shell")
    return found


def _hook_command(script=".claude/hooks/feedback_first.py"):
    sys.path.insert(0, str(KIT / "adapters" / "claude"))
    import adapter
    return adapter, adapter.hook_command(script)


def _no_uv_anywhere(monkeypatch, tmp_path):
    """A machine with no uv at all, for the failure path: the places the hook tries are the ones
    in core's list, so emptying that list is what "uv is nowhere" means."""
    from coursechef import deps
    monkeypatch.setattr(deps, "UV_PLACES", ((str(tmp_path / "nowhere" / "uv"), "nothing here"),))


def _env_without_uv(**extra) -> dict:
    """The environment for a hook subprocess that must not find the real uv.

    Emptying core's list and cutting the PATH is not enough: uv exports `UV` with its own full
    path, and this suite is itself run through uv, so that variable leaks into the child and the
    hook finds the real uv -- which then runs for real (and, with HOME redirected, starts
    downloading a Python, because uv's cache lives under HOME). One helper, so a test that means
    "no uv" cannot neutralise some of the ways of finding it and forget another."""
    import os
    env = {**os.environ, "PATH": "/usr/bin:/bin", **extra}
    for leak in ("UV", "LOCALAPPDATA"):
        env.pop(leak, None)
    return env


def test_hook_command_never_blocks_without_project_dir_or_script(tmp_path):
    """No CLAUDE_PROJECT_DIR and no script: the call goes through (not exit 2, which Claude Code
    reads as "block every call"), and the hook still says the guard did not run."""
    import os
    _, cmd = _hook_command(".claude/hooks/not-there.py")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    proc = subprocess.run([_shell(), "-c", cmd], cwd=tmp_path, input=b"{}", capture_output=True, env=env)
    assert proc.returncode != 2
    assert b"did NOT run" in proc.stderr


def test_hook_finds_uv_where_an_install_leaves_it(tmp_path):
    """uv is not on the PATH of a session that started before it was installed: the hook also
    looks everywhere an install puts it, from one list that lives in core."""
    import os
    from coursechef import deps
    adapter, cmd = _hook_command(".claude/hooks/probe.py")
    # Two runtime shortcuts first -- "$UV" is the full path uv exports for itself, "uv" is the
    # PATH -- and after them the install locations, which come from core and are never copied.
    assert adapter.hook_uvs() == ["$UV", "uv", *deps.uv_shell_candidates()], "one list, read from core"
    assert adapter.hook_uvs()[:2] == ["$UV", "uv"], "the exact answer is asked for before any search"
    for place in ("$HOME/.local/bin/uv", "$HOME/.local/bin/uv.exe", "/opt/homebrew/bin/uv",
                  "/usr/local/bin/uv", "$HOME/.cargo/bin/uv", "/home/linuxbrew/.linuxbrew/bin/uv",
                  "$LOCALAPPDATA/Microsoft/WinGet/Links/uv.exe"):
        assert f'"{place}"' in cmd, place
    script = tmp_path / ".claude" / "hooks" / "probe.py"
    script.parent.mkdir(parents=True)
    script.write_text("open('ran.txt', 'w').write('ok')\n", encoding="utf-8")
    home = tmp_path / "home"
    shim = home / ".local" / "bin"                       # a uv only reachable by its full path
    shim.mkdir(parents=True)
    (shim / "uv").write_bytes(f'#!/bin/sh\nshift 2\nexec "{Path(sys.executable).as_posix()}" "$@"\n'.encode())
    (shim / "uv").chmod(0o755)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path), "HOME": str(home),
           "PATH": "/usr/bin:/bin"}
    env.pop("LOCALAPPDATA", None)
    proc = subprocess.run([_shell(), "-c", cmd], cwd=tmp_path, input=b"{}", capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "ran.txt").read_text() == "ok"


def test_the_guards_stdout_reaches_claude_code_untouched(tmp_path):
    """The command captures the guard's stderr, because only an exit 2 carrying the guard's marker
    may block; that capture must not take stdout with it. A JSON object on stdout is the
    documented way for a PreToolUse hook to allow or deny with a reason, or to add context, so a
    guard that ever prints one would have it disappear without a trace. Written because the first
    version put its `3>&1` inside the command substitution, where fd 3 is the capture pipe itself:
    both streams landed in the captured text and nothing reached Claude Code. The rest of the
    suite only ever looks at exit codes and stderr, so nothing caught it."""
    _, cmd = _hook_command(".claude/hooks/probe.py")
    script = tmp_path / ".claude" / "hooks" / "probe.py"
    script.parent.mkdir(parents=True)
    script.write_text('import sys\n'
                      'print(\'{"continue": true}\')\n'
                      'print("a line for whoever reads the debug output", file=sys.stderr)\n',
                      encoding="utf-8")
    home = tmp_path / "home"
    shim = home / ".local" / "bin"                       # a uv that just runs the script
    shim.mkdir(parents=True)
    (shim / "uv").write_bytes(f'#!/bin/sh\nshift 2\nexec "{Path(sys.executable).as_posix()}" "$@"\n'.encode())
    (shim / "uv").chmod(0o755)
    proc = subprocess.run([_shell(), "-c", cmd], cwd=tmp_path, input=b"{}", capture_output=True,
                          env=_env_without_uv(CLAUDE_PROJECT_DIR=str(tmp_path), HOME=str(home)))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b'{"continue": true}\n', "stdout arrives as the guard wrote it"
    assert b"whoever reads the debug output" in proc.stderr
    assert b"continue" not in proc.stderr, "and is not duplicated into the captured stderr"


def _hook_event(transcript, event="PreToolUse"):
    return json.dumps({"hook_event_name": event, "tool_name": "Write",
                       "tool_input": {"file_path": "/tmp/e.json", "content": "[]"},
                       "transcript_path": str(transcript)}).encode("utf-8")


def _armed(tmp_path):
    """A transcript where the guard must block: the key was read and no reply text followed."""
    path = tmp_path / "armed.jsonl"
    path.write_text("".join(lines(prompt("1 true"), call(KEY), result())), encoding="utf-8")
    return path


def test_the_command_blocks_only_on_the_guards_own_exit_2(tmp_path, monkeypatch):
    """`uv run` answers 2 for its own usage errors as well -- an unresolved script path, a flag a
    future uv renames, no arguments -- and 2 from a PreToolUse hook blocks the tool call. Passed
    through, a plumbing mistake would reject every Write, Edit and Bash call with no way to work.
    So the command translates: only an exit 2 carrying the guard's marker blocks; everything else
    lets the call through and is recorded in the guard log instead."""
    import os
    import stat
    from coursechef import deps
    adapter, cmd = _hook_command()
    hook = tmp_path / ".claude" / "hooks" / "feedback_first.py"
    hook.parent.mkdir(parents=True)
    hook.write_bytes(HOOK.read_bytes())
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    armed = _hook_event(_armed(tmp_path))

    blocked = subprocess.run([_shell(), "-c", cmd], input=armed, capture_output=True, env=env)
    assert blocked.returncode == 2, blocked.stderr                       # the real thing still blocks
    assert blocked.stderr.decode("utf-8").startswith(adapter.guard_mark())
    assert adapter.guard_mark() in cmd, "the command greps for what the script actually prints"

    calm = tmp_path / "calm.jsonl"
    calm.write_text("".join(lines(prompt("hi"), text("hello"))), encoding="utf-8")
    through = subprocess.run([_shell(), "-c", cmd], input=_hook_event(calm), capture_output=True, env=env)
    assert through.returncode == 0 and not through.stderr                # nothing to block, nothing said

    # a uv that fails on its own usage, which is exactly what a renamed flag or an unresolved
    # script path looks like: exit 2, with uv's error text instead of the guard's message
    shim = tmp_path / "shim"
    shim.mkdir()
    fake = shim / "uv"
    fake.write_text("#!/bin/sh\necho \"error: unexpected argument '--script' found\" >&2\nexit 2\n",
                    encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(deps, "UV_PLACES", ((str(fake), "a uv that rejects its own command line"),))
    usage = subprocess.run([_shell(), "-c", adapter.hook_command(".claude/hooks/feedback_first.py")],
                           input=armed, capture_output=True,
                           env=_env_without_uv(CLAUDE_PROJECT_DIR=str(tmp_path)))
    assert usage.returncode == 0, "a usage error of uv's own must never block a tool call"
    assert b"unexpected argument" in usage.stderr                        # and it is not swallowed

    # the script itself failing (a crash, exit 1) is plumbing too: let the call through
    fake.write_text("#!/bin/sh\necho 'Traceback (most recent call last):' >&2\nexit 1\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    crash = subprocess.run([_shell(), "-c", adapter.hook_command(".claude/hooks/feedback_first.py")],
                           input=armed, capture_output=True,
                           env=_env_without_uv(CLAUDE_PROJECT_DIR=str(tmp_path)))
    assert crash.returncode == 0
    # each of those left a line for `doctor`, and none of them blocked
    assert len(deps.guard_report(tmp_path)[0:1]) == 1
    log = (tmp_path / deps.GUARD_LOG).read_text(encoding="utf-8").splitlines()
    assert len(log) == 2 and all("did NOT run" in line for line in log)


def test_uv_is_found_off_the_path_where_this_machine_keeps_it(monkeypatch):
    """The list is worth nothing if it misses real installs. A hook-launched process gets a
    reduced PATH (`/usr/bin:/bin` and little else), so uv has to be findable by full path where
    it actually is on this machine -- on an Apple-silicon Mac with Homebrew, `uv` alone finds
    nothing and `/opt/homebrew/bin/uv` is the one that answers."""
    import shutil
    from coursechef import deps
    on_path = deps.find_uv()
    if on_path is None:
        import pytest
        pytest.skip("no uv on this machine at all")
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)      # as if the PATH held nothing
    off_path = deps.find_uv()
    assert off_path is not None, (f"uv is at {on_path}, which is in none of the places the hook "
                                 f"tries ({deps.uv_prose_places()}): with a reduced PATH the guard "
                                 f"would not run and would report itself off")


def test_a_guard_that_cannot_run_says_so_and_the_tools_report_it(course, monkeypatch, tmp_path, capsys):
    """The failure this is for: a course's hook was invoked with an interpreter the machine did
    not have, so it failed on every tool call for days and nobody noticed, with the rule it
    enforces simply gone. With no uv the hook lets the call through (exit 0: blocking every call
    over a plumbing problem is worse) and is not silent about it either -- it appends to the
    course's guard log, which `doctor` reports and fails on. Blocking is the exit code's job,
    being noticed is the log's, and neither does both."""
    from coursechef import cli, deps
    _no_uv_anywhere(monkeypatch, tmp_path)
    _, cmd = _hook_command()
    env = _env_without_uv(CLAUDE_PROJECT_DIR=str(course.root), HOME=str(course.root / "nohome"))
    proc = subprocess.run([_shell(), "-c", cmd], cwd=course.root, input=b"{}", capture_output=True, env=env)
    assert proc.returncode == 0, "a plumbing failure never blocks a tool call"
    assert b"did NOT run" in proc.stderr and b"unguarded" in proc.stderr

    log = course.root / deps.GUARD_LOG
    assert log.exists() and "did NOT run" in log.read_text(encoding="utf-8")
    guards = deps.guard_report(course.root)
    assert len(guards) == 1 and guards[0]["ok"] is False and "delete" in guards[0]["fix"]
    report = deps.with_guards(deps.doctor([]), guards)
    assert report["ok"] is False and "did NOT run" in deps.format_doctor(report)
    assert cli.main(["doctor", "--extras", "", "--json", "--course", str(course.root)]) == 1

    # and the session sees it without anyone running `doctor`: `brief` opens every session
    capsys.readouterr()
    assert cli.main(["brief", "--course", str(course.root)]) == 0
    brief = json.loads(capsys.readouterr().out)
    assert len(brief["guards_off"]) == 1 and "did NOT run" in brief["guards_off"][0]

    log.unlink()                                      # cleared: nothing to report any more
    assert deps.guard_report(course.root) == []
    capsys.readouterr()
    cli.main(["brief", "--course", str(course.root)])
    assert json.loads(capsys.readouterr().out)["guards_off"] == []
