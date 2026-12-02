"""Spaced repetition: fixed intervals, failures only, caps, retirement, leeches."""
import itertools
import datetime as dt

from conftest import as_json
from coursechef import cards as cards_mod

SRS = {"intervals_days": [1, 3, 7, 21], "review_cap_per_day": 10, "new_cap_per_day": 10,
       "retire_after_passes_at_last": 2, "leech_lapses": 2}


def card(n, day="2026-03-02", answer=None):
    return {"type": "card", "t": f"{day} 10:00", "card": f"C{n:03d}", "prompt": "a ___ b",
            "answer": answer if answer is not None else f"x{n}",
            "origin": "o", "unit": "01"}


def review(n, day, result):
    return {"type": "review", "t": f"{day} 10:00", "card": f"C{n:03d}", "result": result}


def test_intervals_1_3_7_21_then_retire():
    events = [card(1)]
    assert cards_mod.replay(events, SRS)["C001"]["due"] == "2026-03-03"
    for day, expected in [("2026-03-03", "2026-03-06"), ("2026-03-06", "2026-03-13"),
                          ("2026-03-13", "2026-04-03"), ("2026-04-03", "2026-04-24")]:
        events.append(review(1, day, "pass"))
        assert cards_mod.replay(events, SRS)["C001"]["due"] == expected
    events.append(review(1, "2026-04-24", "pass"))
    c = cards_mod.replay(events, SRS)["C001"]
    assert c["retired"] and c["due"] is None


def test_failure_returns_to_first_interval_and_second_lapse_is_a_leech():
    events = [card(1), review(1, "2026-03-03", "pass"), review(1, "2026-03-06", "fail")]
    c = cards_mod.replay(events, SRS)["C001"]
    assert (c["stage"], c["due"], c["leech"]) == (0, "2026-03-07", False)
    events += [review(1, "2026-03-07", "fail")]
    assert cards_mod.replay(events, SRS)["C001"]["leech"] is True


def test_due_is_capped_most_overdue_first():
    events = [card(n, "2026-03-01" if n % 2 else "2026-03-02") for n in range(1, 15)]
    deck = cards_mod.replay(events, SRS)
    due = cards_mod.due(deck, dt.date(2026, 3, 10), 10)
    assert len(due["today"]) == 10 and len(due["overflow"]) == 4
    assert [c["card"] for c in due["today"]][:3] == ["C001", "C003", "C005"]
    assert cards_mod.due(deck, dt.date(2026, 3, 1), 10)["today"] == []


def test_creation_cap_takes_severe_first():
    cands = [{"prompt": f"p{i} ___", "answer": "a", "origin": "o", "severity": s}
             for i, s in enumerate(["notation", "minor", "severe", "severe"])]
    accepted, skipped = cards_mod.select_new(cands, already_today=8, cap=10)
    assert [c["severity"] for c in accepted] == ["severe", "severe"] and len(skipped) == 2


def test_cli_flow_hides_answers_until_asked(run, clock):
    cands = [{"prompt": f"\u2205 is a subset of ___ set (card {i})", "answer": f"every {i}",
              "origin": "unit 01 ex. 1", "tags": ["empty_set"]} for i in range(12)]
    _, out = run("cards", "add", data=cands)
    r = as_json(out)
    assert len(r["created"]) == 10 and r["skipped_by_daily_cap"] == 2
    _, out = run("cards", "add", data=cands[:2])
    assert as_json(out) == {"created": [], "duplicates": 2, "skipped_by_daily_cap": 0, "cap": 10}
    _, out = run("cards", "due")
    assert as_json(out)["today"] == []
    clock("2026-03-03 09:00")
    _, out = run("cards", "due")
    due = as_json(out)
    assert len(due["today"]) == 10 and all("answer" not in c for c in due["today"])
    assert "every" not in out
    _, out = run("cards", "answer", "C001")
    assert as_json(out)["answer"] == "every 0"
    _, out = run("cards", "review", "C001", "pass")
    assert as_json(out)["next"] == "2026-03-06"
    run("cards", "review", "C999", "pass", expect=2)
    run("derive")


def test_same_answer_twice_in_a_batch_defers_the_second():
    """latin-17: answering one card must not give another away. A card whose answer equals that of
    another card in today's batch (or of one already reviewed today) waits for tomorrow, where it
    is the most overdue and comes first; it does not use the daily cap."""
    events = [card(1, "2026-03-01", "oppidum"), card(2, "2026-03-02", " Oppidum. "), card(3, "2026-03-02", "urbs"),
              card(4, "2026-03-02", "oppid\u014d")]                    # a diacritic makes it a different answer
    deck = cards_mod.replay(events, SRS)
    due = cards_mod.due(deck, dt.date(2026, 3, 3), 2)
    assert [c["card"] for c in due["today"]] == ["C001", "C003"]
    assert [c["card"] for c in due["deferred"]] == ["C002"] and [c["card"] for c in due["overflow"]] == ["C004"]
    events.append(review(1, "2026-03-03", "pass"))
    deck = cards_mod.replay(events, SRS)
    later = cards_mod.due(deck, dt.date(2026, 3, 3), 10)          # a second session the same day
    assert [c["card"] for c in later["deferred"]] == ["C002"]     # still not today: C001 was answered today
    assert [c["card"] for c in later["today"]] == ["C003", "C004"]
    tomorrow = cards_mod.due(deck, dt.date(2026, 3, 4), 10)
    assert [c["card"] for c in tomorrow["today"]][0] == "C002" and tomorrow["deferred"] == []


def test_daily_review_cap_counts_the_reviews_already_done_today():
    events = [card(n, "2026-03-02") for n in range(1, 13)]
    events += [review(n, "2026-03-03", "pass") for n in range(1, 5)]
    due = cards_mod.due(cards_mod.replay(events, SRS), dt.date(2026, 3, 3), 10)
    assert len(due["today"]) == 6 and len(due["overflow"]) == 2 and due["reviewed_today"] == 4


def test_a_conditioned_hit_does_not_count_as_clean():
    """latin-17: a hit after the answer was given away keeps the card's interval, is no lapse and
    brings the card back the next day; it never counts toward retiring it."""
    events = [card(1), review(1, "2026-03-03", "pass"), review(1, "2026-03-06", "conditioned")]
    c = cards_mod.replay(events, SRS)["C001"]
    assert (c["stage"], c["due"], c["lapses"], c["passes_at_last"]) == (1, "2026-03-07", 0, 0)
    events.append(review(1, "2026-03-07", "pass"))
    assert cards_mod.replay(events, SRS)["C001"]["due"] == "2026-03-14"
    last = [card(2), *[review(2, d, "pass") for d in ("2026-03-03", "2026-03-06", "2026-03-13", "2026-04-03")],
            review(2, "2026-04-24", "conditioned")]
    c = cards_mod.replay(last, SRS)["C002"]
    assert not c["retired"] and c["passes_at_last"] == 1 and c["due"] == "2026-04-25"


def test_cli_conditioned_review_and_deferred_cards(course, run, clock):
    from coursechef.locale import Messages
    run("cards", "add", data=[{"prompt": "\u2205 \u2286 ___ set", "answer": "every", "origin": "u1"},
                              {"prompt": "A \u2286 A holds for ___ set A", "answer": "Every", "origin": "u1"}])
    clock("2026-03-03 09:00")
    due = as_json(run("cards", "due")[1])
    assert [c["card"] for c in due["today"]] == ["C001"] and due["deferred"] == ["C002"]
    plan = as_json(run("plan", "propose")[1])
    m = Messages.for_course(course)
    assert plan["steps"][0]["what"] == m.msg("plan.review_cards", n=1, ids="C001")
    assert m.msg("plan.cards_deferred", n=1, ids="C002") in plan["notes"]
    assert as_json(run("brief")[1])["cards_deferred"] == ["C002"]
    r = as_json(run("cards", "review", "C001", "conditioned")[1])
    assert r["next"] == "2026-03-04"
    assert "2026-03-03~" in (course.progress / "cards.md").read_text(encoding="utf-8")
    run("check")


# --------------------------------------------------------------------------- batch order: no give-aways

def c(card_id, prompt, answer):
    return {"card": card_id, "prompt": prompt, "answer": answer}


def ids(cards):
    return [x["card"] for x in cards]


def test_batch_without_conflicts_keeps_its_order():
    batch = [c("C001", "the ___ barks", "dog"), c("C002", "a ___ purrs", "cat"), c("C003", "birds ___", "fly")]
    ordered, conflicts = cards_mod.order_batch(batch)
    assert ids(ordered) == ["C001", "C002", "C003"] and conflicts == []


def test_two_cards_with_one_answer_are_reported_even_when_neither_shows_the_other():
    """`due` keeps the second of them for tomorrow, so they never meet in a batch it built. A
    batch put together by hand does not go through `due`, and then nothing said so at all: no
    card shows the other's answer, the give-away graph is empty, and the batch looked clean."""
    batch = [c("C001", "Sparta est ___ Graecum", "oppidum"), c("C002", "Roma est ___ magnum", "oppidum"),
             c("C003", "birds ___", "fly")]
    ordered, conflicts = cards_mod.order_batch(batch)
    assert ids(ordered) == ["C001", "C002", "C003"]               # no order helps; it is reported
    assert conflicts == [{"kind": "same_answer", "cards": ["C001", "C002"]}]


def test_a_cycle_exposes_one_card_and_says_which():
    batch = [c("C001", "one ___ here", "zeta"), c("C002", "the ___ is near Alpha", "river"),
             c("C003", "the beta ___", "gamma"), c("C004", "a River ___ flows", "alpha")]
    # C002 shows C004's answer "alpha"; C004 shows C002's answer "river": a mutual pair
    ordered, conflicts = cards_mod.order_batch(batch)
    assert ids(ordered) == ["C001", "C002", "C003", "C004"]       # the pair kept apart as well
    assert conflicts == [{"kind": "mutual", "cards": ["C002", "C004"]},
                         {"kind": "exposed", "cards": ["C002", "C004"]}]


def test_two_cycles_expose_one_card_each_and_no_more():
    """No order undoes a cycle, so the batch is judged by how many cards it leaves exposed: one
    per cycle is the floor, and the pair is reported so that one of the two can be rewritten.
    Within that floor the two cycles are interleaved, which is the same separation rule at work:
    the card that shows an answer is not asked immediately after the one it showed it to."""
    batch = [c("C001", "___ meets bravo", "alfa"), c("C002", "___ meets alfa", "bravo"),
             c("C003", "___ meets delta", "charlie"), c("C004", "___ meets charlie", "delta")]
    ordered, conflicts = cards_mod.order_batch(batch)
    assert ids(ordered) == ["C001", "C003", "C002", "C004"]
    assert [x["cards"] for x in conflicts if x["kind"] == "exposed"] == [["C001", "C002"], ["C003", "C004"]]


def test_a_one_way_give_away_is_undone_and_the_two_are_kept_apart():
    """Two things, in this order. No conditioned hit: the given-away card is reached first. And
    not right before the card that shows its answer either, when the batch has room for someone
    in between -- the question would follow the answer with nothing between them, and distance
    between seeing a thing and being asked it is what the whole schedule is made of. Counting
    leaks alone satisfies the first and loses the second: measured against four batches a sibling
    course had ordered by hand, three of its four one-way pairs came back adjacent."""
    batch = [c("C001", "the ___ sat on the mat", "cat"), c("C002", "a ___ sat down", "mat"),
             c("C003", "birds ___", "fly")]
    ordered, conflicts = cards_mod.order_batch(batch)
    assert ids(ordered) == ["C002", "C003", "C001"]
    assert [x["kind"] for x in conflicts] == ["one_way"]          # reported, but not exposed
    assert ids(cards_mod.order_batch(batch[:2])[0]) == ["C002", "C001"]   # no room: right after
    # and whatever order they arrive in: choosing only among the cards free at that instant spent
    # the neutral card first whenever it came before the given-away one, leaving nothing to put
    # in between. A real batch of three did exactly that.
    for base in itertools.permutations(batch):
        assert ids(cards_mod.order_batch(list(base))[0]) == ["C002", "C003", "C001"]


def test_give_away_compares_whole_words_and_keeps_their_marks():
    """Marks are part of the word. Folding them made an accented letter and its bare form the
    same, which invented 12 give-aways out of 81 in a live Portuguese deck and removed none at
    all in a Latin one, whose text always carries its long marks. A name spelled out letter by
    letter is the case that shows it: it holds the bare letter, while the card asks for the mark."""
    a_macron = "\u0101"
    hort = c("C001", "in the hort___ there are roses", "us")      # a gap inside a word: the word is "hortus"
    shows = c("C002", "Hortus magnus est ___", "ibi")
    assert cards_mod.answer_words(hort) == ["hortus"] and cards_mod.gives_away(shows, hort)
    assert not cards_mod.gives_away(c("C003", "horti sunt ___", "multi"), hort)   # a related form is not the same word
    assert not cards_mod.gives_away(c("C006", "the us of it ___", "x"), hort)     # never the bare ending
    marked = c("C004", "she lives in ___", "R" + a_macron + "ma")
    assert cards_mod.gives_away(c("C005", "R" + a_macron + "ma is ___", "big"), marked)
    assert not cards_mod.gives_away(c("C007", "rama is ___", "big"), marked)      # same letters, other word
    accented = c("C008", "ele ___ mec\u00e2nico", "\u00e9")
    spelled = c("C009", "o nome dele se escreve R-E-I-C-H e ___ assim", "sim")
    assert not cards_mod.gives_away(spelled, accented)


def test_the_same_answer_is_what_fills_the_gap_not_the_stored_field():
    """Two cards asking for an ending both store the ending, and deferring one of them to
    tomorrow for "the same answer" is wrong: what the learner answers is the whole word. Compared
    after the gap is filled, not on the raw field, which is where this was passing unnoticed."""
    o = "\u014d"
    assert cards_mod.answer_key(c("C001", "in hort___ ambulo", o)) != \
        cards_mod.answer_key(c("C002", "in voc\u0101bul___ sunt litterae", o))
    assert cards_mod.answer_key(c("C003", "the ___ is near", "oppidum")) == \
        cards_mod.answer_key(c("C004", "a large ___ here", "oppidum"))


def test_several_gaps_take_one_part_of_the_answer_each():
    """One sentence is one card, so a card can have more than one gap. Filling every gap with the
    whole answer built words that exist nowhere and compared those against the deck."""
    card = c("C001", "in Graeci\u0101 mult___ \u012bnsul___ sunt", "ae, ae")
    assert cards_mod.answer_words(card) == ["multae", "\u012bnsulae"]


def test_a_card_is_checked_against_its_own_hint():
    """Nothing else checks a card against itself, and the hint is the part written freely, so it
    is where the answer leaks. Showing it outright is always wrong; showing it without its marks
    is reported as what it is: the card now asks how a word it has named is written."""
    assert cards_mod.hint_shows_answer(c("C001", "the ___ sat [the cat of the house]", "cat")) == "exact"
    assert cards_mod.hint_shows_answer(c("C002", "ele ___ [do verbo ser: e]", "\u00e9")) == "unmarked"
    assert cards_mod.hint_shows_answer(c("C003", "the ___ sat [a small animal]", "cat")) == ""
    assert cards_mod.hint_shows_answer(c("C004", "the cat ___ [a verb]", "sat")) == ""   # the sentence may say it


def test_a_hint_is_found_whichever_way_the_course_writes_it():
    """Which delimiter a course puts its hints in is a habit, not a rule, and a check that reads
    only one of them reports nothing on a deck written the other way -- which looks exactly like
    a clean deck. Run against a real deck of 37 cards, reading only brackets found none of its
    five cards that name their own answer."""
    assert cards_mod.hint_shows_answer(c("C001", "ele e muito ___ (a palavra moderno)", "moderno")) == "exact"
    assert cards_mod.hint_shows_answer(c("C002", "the ___ sat [the cat of the house]", "cat")) == "exact"


def test_a_hint_is_read_whole_even_when_it_holds_marks_of_its_own():
    """Reading too little is this check's failure mode and it never announces itself. Stopping at
    the first closing mark read a hint up to its own parenthesis and dropped the rest, where the
    answer may well be. Quotation marks inside a hint are the common case; a nested parenthesis
    is the one that was silently truncated."""
    quoted = c("C001", "Estne vera? ___! (un \u00absi, seguro\u00bb enf\u00e1tico, con su macr\u00f3n)", "n\u014dn")
    assert cards_mod.hint_shows_answer(quoted) == ""                  # it describes, it does not name
    nested = c("C002", "the ___ sat [a pet (a small one): cat]", "cat")
    assert cards_mod.hint_shows_answer(nested) == "exact"
    assert cards_mod.hints("Sparta est ___ Graecum.") == ""           # a card may have no hint at all


def test_a_hint_that_names_the_answers_of_several_gaps_apart_is_found():
    """With several gaps the hint names them one by one, with words in between: looking for them
    as one unbroken phrase missed the case the check exists for."""
    card = c("C001", "___ e ___ sao brasileiros (os nomes Mario e Julia)", "M\u00e1rio, J\u00falia")
    assert cards_mod.hint_shows_answer(card) == "unmarked"      # named, though without their marks
    assert cards_mod.answer_parts(card) == [["m\u00e1rio"], ["j\u00falia"]]


def test_cli_due_reports_conflicts_and_add_checks_new_cards(course, run, clock):
    run("plan", "propose", "--write")
    _, out = run("cards", "add", data=[{"prompt": "the ___ sat on the mat", "answer": "cat", "origin": "ex 1"},
                                        {"prompt": "a ___ sat down", "answer": "mat", "origin": "ex 2"}])
    result = as_json(out)
    assert result["conflicts"] == {"C002": {"gives_away": [], "given_away_by": ["C001"], "same_answer_as": [],
                                            "hint_shows_answer": ""}}
    clock("2026-03-03 10:00")
    _, out = run("cards", "due")
    due = as_json(out)
    assert [x["card"] for x in due["today"]] == ["C002", "C001"]
    assert due["conflicts"] == [{"kind": "one_way", "cards": ["C001", "C002"]}]


def test_cards_imports_only_the_standard_library():
    """A generated course cannot import from the kit: its folder travels between machines and the
    kit does not. A course that needs this logic therefore keeps a copy of the file and pins it by
    hash, which only works while the copy needs no editing. One import of ours would break that:
    the copy would have to be changed, and a changed copy cannot be compared with anything."""
    import ast
    import pathlib
    source = pathlib.Path(cards_mod.__file__).read_text(encoding="utf-8")
    ours = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and (node.level or (node.module or "").startswith("coursechef")):
            ours.append(node.module or ".")
        if isinstance(node, ast.Import):
            ours += [n.name for n in node.names if n.name.split(".")[0] == "coursechef"]
    assert ours == [], f"cards.py imports from the kit: {ours}"
