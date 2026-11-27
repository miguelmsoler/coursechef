"""pyproject.toml and deps.EXTRAS declare the same packages (one place, kept honest)."""
import re

from conftest import KIT
from studykit import deps


def test_extras_match_pyproject():
    text = (KIT / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib
        data = tomllib.loads(text)
        declared = {k: {re.split(r"[<>=]", p)[0] for p in v}
                    for k, v in data["project"]["optional-dependencies"].items()}
        declared["core"] = {re.split(r"[<>=]", p)[0] for p in data["project"]["dependencies"]}
    except ImportError:  # Python < 3.11
        return
    for extra, items in deps.EXTRAS.items():
        assert declared[extra] == {pip for _, pip, _ in items}, extra
