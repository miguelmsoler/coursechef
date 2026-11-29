"""phonetics_validate.py: the schema rules of data/phonetics.yaml (invented placeholder data)."""
import copy

import lang_examples_support  # noqa: F401
import phonetics_validate as pv

GOOD = {
    "schema_version": 1,
    "features": [
        {"id": "f1", "label": "feature one", "has_pair": True, "contrast": "how it differs", "hints": ["h1", "h2"]},
        {"id": "f2", "label": "feature two", "has_pair": False, "contrast": "how it differs", "hints": ["h1", "h2"]},
    ],
    "pairs": [
        {"feature": "f1", "words": ["sh\u00edp", "ship"], "glosses": ["g1", "g2"], "from_unit": "02",
         "verified": True},
        {"feature": "f1", "words": ["aa", "ab"], "glosses": ["g1", "g2"], "verified": False},
    ],
    "frames": ["say {word} again"],
    "word_lists": {"f2": ["w1", "w2"]},
    "homophones": [["cc", "cd"]],
    "policy": {"max_attempts": 3, "leave_after_clean": 2},
}


def test_a_good_file_passes_and_counts_scoring_pairs():
    r = pv.validate(GOOD, ["01", "02"])
    assert r["ok"], r["problems"]
    assert (r["scoring_pairs"], r["perception_only"]) == (1, 1)
    assert any("never score" in w for w in r["warnings"])


def broken(change):
    data = copy.deepcopy(GOOD)
    change(data)
    return " | ".join(pv.validate(data, ["01", "02"])["problems"])


def test_each_rule():
    assert "exactly two" in broken(lambda d: d["features"][0].update(hints=["only one"]))
    assert "not in features" in broken(lambda d: d["pairs"][0].update(feature="nope"))
    assert "same" in broken(lambda d: d["pairs"][0].update(words=["ab", "ab"]))
    assert "homophones" in broken(lambda d: d["pairs"][1].update(words=["cc", "cd"]))
    assert "gloss" in broken(lambda d: d["pairs"][0].update(glosses=["g1"]))
    assert "from_unit" in broken(lambda d: d["pairs"][0].update(from_unit="99"))
    assert "{word}" in broken(lambda d: d["frames"].append("no slot here"))
    assert "policy" in broken(lambda d: d["policy"].update(speed=2))
    assert "duplicate" in broken(lambda d: d["features"].append(copy.deepcopy(d["features"][0])))
    assert "schema_version" in broken(lambda d: d.pop("schema_version"))
    assert "unknown top-level" in broken(lambda d: d.update(extra=1))


def test_warnings_for_features_with_nothing_to_practise():
    data = copy.deepcopy(GOOD)
    data["word_lists"] = {}
    data["pairs"] = []
    warnings = " | ".join(pv.validate(data)["warnings"])
    assert "no pair uses it" in warnings and "nothing to practise" in warnings
