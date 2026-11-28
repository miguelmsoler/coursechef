# Pedagogical principles

These principles are the reason the generated courses work. Each one says what it is, why it
holds, and where the kit enforces it. A course's method guide restates the ones it relies on,
in the learner's language, and adds those of its subject.

The learner this kit is built for studies alone, on an irregular schedule, alongside many other
projects. Three consequences run through everything below: the system must decide what comes
next (so the learner does not have to), it must keep the record (so nothing depends on anyone's
memory), and it must stay honest (numbers come from data, not impressions).

## 1. Exposure before explanation

**What.** The learner first reads, watches or listens to the material; the explanation of what
a unit introduces comes afterwards and explains something already met in use.

**Why.** An explanation given first is a description of something the learner has not seen;
given after, it organises experience. This is the comprehensible-input idea in language
learning and the "worked example, then principle" order in STEM. It also keeps the tutor from
replacing the material.

**In the kit.** The default protocol puts an `input` step (done away from the chat) before any
chat step; the tutor skill refuses to "explain the unit" while study steps are pending and
offers to wait; the instructions carry it as method rule 1.

## 2. Active retrieval over re-reading

**What.** Exercises are answered without looking; units close with production from memory;
re-reading or re-listening with no task does not count as study.

**Why.** Practice testing and distributed practice are the two techniques with the strongest
evidence across ages and materials (Dunlosky et al., 2013, *Improving Students' Learning With
Effective Learning Techniques*); re-reading and highlighting rank low. Retrieval is the
learning event, not only its measurement.

**In the kit.** Exercises go one at a time; answer keys live in a separate `keys/` tree and are
never shown before the answer; `cards due` lists prompts without answers and the answer is a
separate, later call; an item answered after seeing the key is logged with `reason: key_seen`
and does not score.

## 3. Spacing, from failures only

**What.** Every failure becomes a card reviewed at growing fixed intervals (default
1–3–7–21 days). A failure returns the card to the first interval; two passes at the last one
retire it. Daily caps on reviews and on new cards.

**Why.** Spacing beats massing for retention. Cards only from failures keep the deck small and
aimed at what this learner actually gets wrong; a deck of everything grows until it is
abandoned. Fixed intervals are transparent and replayable from the log; a tuned algorithm would
add opacity for little gain at this scale. Caps keep reviews at about ten minutes, so the
session's main block survives a bad day.

**In the kit.** `cards.py` replays the schedule from `card` and `review` events; caps are
enforced by the script (severe errors first; the daily review cap counts every session of the
day); a card that returns to the first interval twice is a "leech" and feeds the special lesson.
Retrieval must stay retrieval inside a batch too: two cards with the same answer are never in
the same day's batch (the script defers the second to the next day), a correction never shows
the answer of a card still to come, and a hit after such a give-away is recorded as
`conditioned`: it does not move the card forward, which comes back the next day.

## 4. Cards are full sentences or problems, answerable without the book

**What.** A card is a complete sentence or problem with a gap, never "term = translation" or a
bare formula. It gives everything that is not the error. If the error was one of form, the
prompt may name the word; if it was one of choice, it must not.

**Why.** Isolated pairs train recognition of the pair; a sentence or problem trains use. A card
that requires remembering the page it came from tests memory of the material, not the skill.

**In the kit.** The event schema rejects a card prompt without a gap marker; the grader skill
states the rule; quotes are checked against the verified extraction first.

## 5. Interleaving

**What.** Review and special lessons mix topics and error types; mixed problem sets include
earlier units.

**Why.** Blocked practice lets the learner know which method applies before reading the
problem. Mixing forces the choice of method, which is the part that fails later.

**In the kit.** The special-lesson skill builds rounds that mix its two or three foci and
orders them recognise → complete → produce; the STEM protocol closes each unit with a mixed
set.

## 6. Production from day one

**What.** The learner produces something every session: sentences, an explanation in their own
words, a derivation, code.

**Why.** Understanding outruns production, most of all between close languages and in subjects
that "make sense while reading". Producing early exposes the gap while it is cheap to fix and
prevents errors from fossilising.

**In the kit.** Protocols have production steps (a daily note in the languages module,
explain-back in STEM); production has its own event type and rubric criterion.

## 7. The level ceiling

**What.** Nothing is asked of the learner, and nothing is generated for them, that uses what
they have not studied yet, unless it is glossed and not scored.

**Why.** A model writes fluent sentences and elegant solutions with machinery the learner has
never seen. Each such item teaches the learner that failing is normal and makes the scores
meaningless.

**In the kit.** Each unit's `ceiling` is recorded in the index at extraction time; the ceiling
is the closed units plus the studied sections of the current one; items above it are logged
with `reason: above_ceiling` and excluded from scores.

## 8. Hints describe the situation; an induced error is the tutor's

**What.** A hint, a warning or a gloss never contains a word, form or value that can be copied
into the answer. If the prompt or a hint induced the error, the error does not score and makes
no card; the item is asked again with a corrected prompt, or voided if the key was shown.

**Why.** A copyable hint turns retrieval into copying, and a misleading prompt measures the
tutor. Counting those against the learner corrupts the data the whole system steers by.

**In the kit.** Method rule 3; the `induced` exclusion reason; `void` events; the "floor" score
that shows what the number would be if excluded items had counted, so exclusions cannot quietly
flatter a result.

## 9. Graded help

**What.** For a doubt: diagnosis, up to two hints, a simpler reformulation, the explanation,
and only then the answer. Stop at the first step that works.

**Why.** The least help that unblocks the learner leaves the most work, and therefore the most
learning, with them. The step reached is also a measure of how hard the point is.

**In the kit.** The tutor skill's ladder; `question` events record the level reached and count
toward the recurring-error triggers.

## 10. Adaptive tutoring by error tag

**What.** Every error gets a tag from a closed list defined per course. When a tag recurs
(default: three times within the last four units), or a criterion fails twice running, or a
card keeps failing, the next session becomes a special lesson on those foci: entry mini-test,
interleaved practice on new items, exit mini-test.

**Why.** A solo learner has no teacher to notice a pattern. Tags make patterns countable; a
closed list keeps counts meaningful (free-text tags fragment into synonyms). The pre/post
mini-tests show whether the lesson worked.

**In the kit.** Tags are validated on every event; `stats focus` computes triggers and foci;
the special-lesson skill consumes them; a focus stays "under watch" until two units pass
without the tag.

## 11. Measurable advancement criteria

**What.** A unit closes when named, numeric criteria are met (for example "closed exercises at
least 90 %"), with a single retry, and a cap on days after which the unit closes "by cap" and
is revisited.

**Why.** Without a criterion a solo learner either rushes or never moves. The cap prevents
stalling on one unit; the deferred list makes sure it is not forgotten.

**In the kit.** Criteria are data in `course.yaml`; `unit close` checks them and refuses or
advances; criteria are always shown by name, never as a bare code.

## 12. The session is a contract

**What.** The plan of the day is computed, stored, followed step by step and changed only by
an explicit, recorded re-plan. At closing, the next session is computed with the same rule.

**Why.** An improvised plan grows ("shall we do one more?"), cannot be resumed after an
interruption and makes time estimates useless. A stored plan lets the learner come back after
an hour or a week and continue exactly where they were. That is a rule about the open plan, not
a cap on progress: once a session is complete and closed, the next one, computed by the same
rule, may start the same day. Leaving it to the learner to ask makes a solo learner stall on
good days; letting the tutor decide by impression makes it unreliable.

**In the kit.** `plan propose` is deterministic; steps cannot start out of order; real minutes
are logged to recalibrate estimates. At the close, `next write` returns `advance_offer`: the
next session is offered for today in one line unless the tool finds a method block (today's
plan not completed, something due (cards left out only by the daily review cap do not count:
they wait for tomorrow), a criterion's retry pending, today's accuracy below the first
criterion, a next step that cannot be brought forward: retries, card reviews, revisits and
once-a-day steps never are). A later session the same day has its own plan and session id.

## 13. Communication that survives an absent, busy learner

**What.** Every method term is glossed where it first appears in a turn. Prompts are
self-sufficient. Decisions are asked with the situation and consequences of each option, in
plain language. Questions go at the end of the message. Minor data is asked once.

**Why.** The learner juggles many projects and reads messages hours later. An unexplained term
("the paradigm") stops a session; a question buried mid-message is never answered; repeated
minor questions bury the important ones.

**In the kit.** The "How to write to the learner" section of the instruction template; the
learner's language is a configuration value used by every skill.

## 14. Facts are verified, not remembered

**What.** Before deciding with a fact (what a unit contains, a page, a count, an etymology),
check the primary source and show the check. What was not verified is an assumption and is
presented as one. Quotes come from the page image, never from an OCR text layer.

**Why.** A fluent, wrong fact from a tutor is worse than none: the learner cannot tell. OCR
layers contain errors that would end up in cards and corrections.

**In the kit.** Lookups are commands (`unit show`, `units page`, `events query`); the PDF probe
labels text layers `native`, `ocr-suspected` or `none`; unknown values stay `null`.

## 15. Feedback first, in a teacher's voice

**What.** When the learner hands something in, the feedback comes first: only what grading
needs (the key, a page) runs before it, and the record is written right after, in the same turn.
The feedback acknowledges concretely what the learner achieved, treats errors as a normal part of
learning and ends with concrete encouragement, without giving up any rigour. What the learner
reads is always written for them: internal instructions, skill names and hand-offs never show.

**Why.** The learner is waiting for the answer to what they just did; minutes of bookkeeping
before it waste their attention and break the exchange. A dry list of verdicts discourages a
learner who studies alone, but softened standards would corrupt the record: warmth and rigour
are separate dimensions.

**In the kit.** The instruction template ("Feedback first, then the record", "A teacher's tone",
"Instructions are for you, never for the learner"); grader and tutor skills; the behaviour case
`grader-feedback-first` and the built-in check against internal lines.
