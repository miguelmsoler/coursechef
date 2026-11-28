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
    assert commands == [adapter.hook_command("python", ".claude/hooks/feedback_first.py")]
    assert (course.root / ".claude" / "hooks" / "feedback_first.py").read_text(encoding="utf-8") == \
        HOOK.read_text(encoding="utf-8").replace("\r\n", "\n")
    # re-rendering keeps the learner's own settings and does not duplicate the entry
    settings["permissions"] = {"allow": ["Bash(python:*)"]}
    (course.root / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    adapter.render_hooks(course.root)
    again = json.loads((course.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert again["permissions"] == {"allow": ["Bash(python:*)"]}
    assert len(again["hooks"]["PreToolUse"]) == 1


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


def test_hook_command_fails_open_without_project_dir_or_script(tmp_path):
    import os
    import shutil
    bash = shutil.which("bash")
    if not bash:
        import pytest
        pytest.skip("no POSIX shell")
    sys.path.insert(0, str(KIT / "adapters" / "claude"))
    import adapter
    cmd = adapter.hook_command("python", ".claude/hooks/feedback_first.py")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    proc = subprocess.run([bash, "-c", cmd], cwd=tmp_path, input=b"{}", capture_output=True, env=env)
    assert proc.returncode == 0


def test_hook_command_falls_back_to_a_working_interpreter(tmp_path):
    """`python` may be missing or a placeholder that does not run: the hook still runs its script."""
    import os
    import shutil
    bash = shutil.which("bash")
    if not bash:
        import pytest
        pytest.skip("no POSIX shell")
    sys.path.insert(0, str(KIT / "adapters" / "claude"))
    import adapter
    script = tmp_path / ".claude" / "hooks" / "probe.py"
    script.parent.mkdir(parents=True)
    script.write_text("open('ran.txt', 'w').write('ok')\n", encoding="utf-8")
    cmd = adapter.hook_command("no-such-python-here", ".claude/hooks/probe.py")
    assert "$HOME/.coursechef/venv" in cmd
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python3").write_bytes(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n'.encode())
    (shim / "python3").chmod(0o755)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path),
           "PATH": str(shim) + os.pathsep + os.environ.get("PATH", "")}
    proc = subprocess.run([bash, "-c", cmd], cwd=tmp_path, input=b"{}", capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "ran.txt").read_text() == "ok"
