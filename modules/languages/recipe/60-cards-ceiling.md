# Cards and the ceiling in a language course

## The ceiling: what may be asked

Each prepared unit records its `ceiling`: the grammar and the vocabulary fields taught up to
that unit. For a language course make it finer:

- `ceiling: {grammar: [...], vocab_note: "..."}`: the structures, and a short note of the
  vocabulary fields;
- outside sources (a grammar, a dictionary, the learner's own reading) enable **comprehension**,
  never **production**: the learner is not asked to produce what only an outside source taught;
- exemptions, said in the guide: entry tests, literal text from the unit (a dictation of the
  unit's own sentences) and pronunciation items with a gloss.

## Cards born from errors

Before creating a card, check:

1. it is a full sentence in the target language, under the ceiling, with a gap (`___`) where the
   error was;
2. it has exactly one defensible answer (if two forms fit, add context until one does);
3. the gloss or hint does not give the answer away;
4. it trains the error that happened, not a neighbouring one;
5. it does not give away another **active** card, not only one of today's batch: tomorrow's
   batch exists too, and the tool checks it against all of them.

**One sentence, one card.** When an error spans several words (an agreement, a verb with its
pronoun), that is **one** card with a gap at each of them, not one card per word: the learner
rebuilds the structure instead of filling isolated slots, and two cards made from one sentence
would show each other's answers for as long as they both live. The answer names one part per
gap, in order, separated by commas.

Batch order is the tool's job: `uv run --script tools/study.py cards due` orders the batch so
that as few cards as possible are reached after their answer has been shown, defers to another
day the cards that share an answer, and names in `exposed` the pairs no order could separate. A
hit on one of those is reviewed as `conditioned`. Take the order as given; it is computed.

How a give-away is judged is the kit's rule, not this module's, and it is the same in every
course: the whole word that fills the gap, marks and all (`skills/grader`). For a language course
the consequence worth naming is that **the stored text carries its own marks** -- a sentence
saved without its accents or its long marks hides a real give-away, and the card that asks for
the mark is exactly the card that pays for it.
