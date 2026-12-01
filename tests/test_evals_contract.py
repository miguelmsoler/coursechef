"""The eval layer agrees with the core it evaluates (docs/e2e.md, docs/evals.md).

The behaviour evals and the end-to-end test are paid and run on demand, so nothing notices when
a change to the core leaves them asking the model for something they then forbid. Both findings
below cost a whole paid run each and said nothing about the course under test, which is why they
are guarded here, for free: the command the templates hand the model must be permitted by the
relay's tool list, and a file the course's own machinery may create must be expected by the
end-to-end allowlist. Each assertion reads the single source of the value instead of repeating
it, so the test fails on the drift rather than on a stale copy of its own.
"""
import sys

from conftest import EXAMPLE, KIT
from coursechef import deps, scaffold
from coursechef.config import normalize_config
from coursechef.io import load_yaml

sys.path.insert(0, str(KIT / "evals"))
sys.path.insert(0, str(KIT / "evals" / "e2e"))
import checks  # noqa: E402
import relay  # noqa: E402


def study_command() -> str:
    """The command every rendered template tells the model to run (`{{tool}}`)."""
    cfg = normalize_config(load_yaml(EXAMPLE / "proposal" / "course.yaml"))
    return scaffold.build_context(cfg, [])["tool"]


def bash_permissions() -> set[str]:
    return {t[len("Bash("):-len(":*)")] for t in relay.STUDY_TOOLS
            if t.startswith("Bash(") and t.endswith(":*)")}


def test_the_study_command_is_permitted_by_the_relay():
    """A study or generator turn runs under `--allowedTools` with no bypass, so a command the
    templates give the model but the list does not cover is denied on every single call: the run
    then fails on permissions instead of on behaviour, and the report blames the course. The
    executable the templates name and the Bash permission the relay grants have to stay in step,
    whichever of the two somebody changes next."""
    program = study_command().split()[0]
    assert program in bash_permissions(), (
        f"the templates run `{study_command()}` but evals/relay.py allows only "
        f"{sorted(bash_permissions())}: every call of that turn would be denied")


def test_the_relay_permits_no_bare_interpreter():
    """No documented path invokes a Python interpreter directly any more -- courses and the kit
    both run through uv -- and the kit forbids it. Permitting one anyway would let a turn that
    sidesteps the documented command succeed quietly, which is exactly the drift these paid runs
    exist to catch, so such a call must be denied and recorded in the turn's `denials`."""
    assert not bash_permissions() & {"python", "python3", "py"}, (
        "re-allowing a bare interpreter hides a turn that ignores the documented uv command")


def test_the_end_to_end_allowlist_expects_the_guard_record():
    """A generation on a machine with a cold uv cache can leave the guard record in the course
    root: the hook appends a line there when it could not run at all. That file is a legitimate
    outcome of the run, but it used to fail two unrelated stage-1 checks at once -- the top-level
    file tree, and `doctor`, which exits 1 on any line in that record -- in a paid run, for a
    reason that has nothing to do with the generated course."""
    assert deps.GUARD_LOG in checks.ALLOWED_TOP


def test_the_allowlist_reads_the_core_instead_of_copying_it():
    """The check above holds just as well for a hand-written copy of the name, and a copy is what
    broke the run in the first place: the next rename in the core would leave the test green and
    the paid run red. So the literal must not appear in the eval file at all."""
    text = (KIT / "evals" / "e2e" / "checks.py").read_text(encoding="utf-8")
    assert f'"{deps.GUARD_LOG}"' not in text and f"'{deps.GUARD_LOG}'" not in text, (
        f"evals/e2e/checks.py spells out {deps.GUARD_LOG!r}: read deps.GUARD_LOG instead")
