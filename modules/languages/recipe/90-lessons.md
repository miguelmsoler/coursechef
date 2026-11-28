# Lessons learned in real language courses

Each line is a problem that happened, in general terms, and the rule that prevents it. They are
already folded into the other recipe files; this list says why.

1. **A defective synthesised sentence was scored as the learner's error.** The audio had
   swallowed a word. Rule: say it again with another voice before showing the key; the first
   attempt does not score (`media_defect`), only the highest attempt counts (`30-dictation.md`).
2. **One agreement error was counted as one wrong word out of three.** Rule: an error spanning
   several words makes every word involved wrong and is tagged once (`30-dictation.md`).
3. **A hyphenated word was always "wrong" for the recogniser.** It wrote the two parts apart.
   Rule: hyphens and dashes are separators on both sides of every comparison (`wer.py`).
4. **The recogniser and the key disagreed on accented letters that looked identical.** One
   used a combining mark. Rule: Unicode-normalise both texts before comparing (`wer.py`).
5. **Speech synthesis mispronounced isolated words.** Rule: practice words are always said inside
   a carrier phrase (`frames` in `data/phonetics.yaml`).
6. **A synthesised minimal pair said the wrong word.** Rule: check every pronunciation item by
   recognition (the requested word heard, its pair not); regenerate with another voice, up to
   four; omit visibly if none passes (`20-tts.md`).
7. **An automatic score was read as a verdict and discouraged the learner.** Rule: scores are
   hints and trends, compared only within the same model; they never block a unit
   (`40-pronunciation.md`).
8. **A long check was lost when the window closed.** Rule: results are saved after every item and
   a session cut halfway is marked incomplete, not discarded (`40-pronunciation.md`).
9. **The learner's keyboard could not type long-vowel marks.** Rule: agreed input substitutions
   are never errors (`50-notation.md`).
10. **The listening step started a word late.** Rule: verified segments start about 2 seconds
    early; unknown boundaries stay unknown instead of being guessed (`10-listening.md`).
11. **External players differed on every system** (window placement, page numbers, segments). Rule:
    audio and PDF pages always go through the core's browser player.
12. **A generic textbook pair kept being practised while the learner kept failing a real word.**
    Rule: a real failed word displaces the generic pair of its feature (`pair_queue.py`).
13. **The learner was asked to install a package in the middle of a session.** Rule: never; file
    an incident and fall back to what is installed.
