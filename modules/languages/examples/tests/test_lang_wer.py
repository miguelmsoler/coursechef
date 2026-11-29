"""wer.py: normalisation, alignment, intelligibility, pair check. Invented sentences only."""
import lang_examples_support  # noqa: F401  (puts the scripts on the path)
import wer


def test_hyphen_is_a_separator_on_both_sides():
    assert wer.wer("good-day to you", "good day to you") == 0.0
    assert wer.wer("good day to you", "good\u2013day to you") == 0.0      # an en dash too


def test_case_punctuation_and_unicode_form_do_not_count():
    precomposed = "caf\u00e9 au lait."
    combining = "Cafe\u0301 au LAIT"                                    # e + combining acute
    assert wer.wer(precomposed, combining) == 0.0


def test_diacritics_are_kept():
    assert wer.wer("caf\u00e9", "cafe") == 1.0
    assert wer.intelligibility("a caf\u00e9 here", "a cafe here") == round(1 - 1 / 3, 4)


def test_alignment_counts_each_kind_of_error():
    diff = wer.word_diff("the cat sat on the mat", "the cat sit on mat today")
    kinds = [o["op"] for o in diff["ops"]]
    assert kinds.count("sub") == 1 and kinds.count("del") == 1 and kinds.count("ins") == 1
    assert (diff["correct"], diff["total"]) == (4, 6)
    assert wer.wer("the cat sat on the mat", "the cat sit on mat today") == 0.5
    assert wer.intelligibility("one two", "nine eight seven six") == 0.0     # never below zero


def test_character_unit_for_scripts_without_spaces():
    ref = "\u65e5\u672c\u8a9e\u3067\u3059"
    hyp = "\u65e5\u672c\u8a9e\u3060"
    assert wer.wer(ref, hyp, unit="char") == 0.4
    assert wer.wer(ref, hyp) == 1.0                                     # one "word" for the word unit


def test_empty_reference():
    assert wer.wer("", "") == 0.0 and wer.wer("", "noise") == 1.0


def test_pair_heard():
    assert wer.pair_heard("I said ship again", "ship", "sheep") == "word"
    assert wer.pair_heard("I said sheep again", "ship", "sheep") == "other"
    assert wer.pair_heard("ship or sheep", "ship", "sheep") == "both"
    assert wer.pair_heard("nothing like it", "ship", "sheep") == "neither"
    assert wer.pair_heard("a well known word", "well-known") == "word"


def test_command_line(capsys):
    import json
    assert wer.main(["--ref", "one two three", "--hyp", "one too three"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["wer"] == round(1 / 3, 4) and out["correct"] == 2 and out["wrong"][0]["hyp"] == "too"
