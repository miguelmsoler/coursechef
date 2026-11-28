"""pyproject.toml and deps.EXTRAS declare the same packages (one place, kept honest)."""
import re

from conftest import KIT
from coursechef import deps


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


def test_marketplace_manifest_points_at_the_plugin():
    """The kit installs permanently from its own marketplace (docs/pending-decisions.md, item 3)."""
    import json
    folder = KIT / ".claude-plugin"
    market = json.loads((folder / "marketplace.json").read_text(encoding="utf-8"))
    plugin = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    ident = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    assert ident.match(market["name"]) and ".." not in market["name"]
    assert not market["name"].startswith(("claude", "anthropic"))         # reserved prefixes
    assert market["owner"]["name"].strip() and market.get("description")
    assert set(market) <= {"$schema", "name", "description", "owner", "plugins", "version", "metadata"}
    [entry] = market["plugins"]
    assert entry["name"] == plugin["name"] and ident.match(entry["name"])   # install id = manifest name
    source = entry["source"]
    assert isinstance(source, str) and source.startswith("./") and ".." not in source
    root = (KIT / source).resolve()
    assert root == KIT.resolve() and (root / ".claude-plugin" / "plugin.json").exists()
    assert (root / "skills" / "course-generator" / "SKILL.md").exists()
    assert "version" not in entry                                           # plugin.json owns the version


def test_license_is_mpl_2_0():
    text = (KIT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("Mozilla Public License Version 2.0")
    assert "Exhibit B - \"Incompatible With Secondary Licenses\" Notice" in text
    assert re.search(r'^license = "MPL-2\.0"$', (KIT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    try:
        import tomllib
    except ImportError:  # Python < 3.11
        return
    assert tomllib.loads((KIT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["license"] == "MPL-2.0"
