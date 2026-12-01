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

1. it is a full sentence with one gap (`___`), in the target language, under the ceiling;
2. it has exactly one defensible answer (if two forms fit, add context until one does);
3. the gloss or hint does not give the answer away;
4. it trains the error that happened, not a neighbouring one;
5. it does not give away another card of the same batch.

**Several gaps in one sentence: ask for the whole sentence.** When an error spans several words
(an agreement, a verb with its pronoun), the card's answer is the whole sentence, not a set of
gaps, so the learner rebuilds the structure instead of filling isolated slots.

Batch order is the tool's job (`uv run --script tools/study.py cards due` defers cards with the same
answer to another day; a hit after the answer was given away is reviewed as `conditioned`).
When two cards of a batch give each other away, show the one that is given away first.
