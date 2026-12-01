# Pronunciation

Optional. Offer it when the learner wants to work on their accent or when the material has a
pronunciation section; the default is shadowing (repeating over the audio) without scores.

## What it costs, in numbers (say them to the learner)

| Level | What it does | Download |
| --- | --- | --- |
| Shadowing only | repeat over the material's audio, self-assessed | nothing |
| Base check | speech recognition of the learner's recording: intelligibility, word-by-word diff, minimal pairs by transcription; also the quality check of synthesised audio | `faster-whisper` (no heavy runtime) + one multilingual model (`small`) ≈ 480 MB, shared by every language: **about 0.5 GB in all** |
| Diagnosis per sound (later, optional) | which sound of a word was off, with colours per phoneme | + a phoneme model of about **1.3 GB per language** + a deep-learning runtime (CPU build **1–2 GB**; a graphics-card build can reach **5 GB**) |

The base check is what this recipe sets up. Diagnosis per sound is a later phase: describe it,
do not install it unless the learner asks and accepts the size.

## Data: `data/phonetics.yaml`

Schema: `../schemas/phonetics.md`. Seed it from the book's own pronunciation section when it has
one; otherwise from the language pair (the sounds of the target language that the first language
lacks or merges), with every pair `verified: false` until checked. Validate after every change:
`uv run --script scripts/phonetics_validate.py`. Unverified pairs are for listening practice only; they
never score.

## The policy (defaults in `policy:`)

- Up to 3 attempts per item; a failed item comes back once at the end of the round.
- Before each attempt, the model is played in up to 3 different voices.
- Each item ends as **achieved**, **achieved with reservation** or **not achieved**; a reservation
  neither adds nor subtracts in the pair queue.
- Automatic scores are **hints and trends, never verdicts**: say "the evaluator flags X as
  doubtful", compare only results of the same model, and never let them block a unit. The
  learner's and the tutor's ear decide.

## The pair queue (`pair_queue.py`)

After each check, write the results (`[{feature, outcome: clean|reservation|fail, word?}]`, with
`word` = a word the learner really got wrong) to a file and run
`uv run --script scripts/pair_queue.py update --results FILE`. Rules: a feature leaves after 2 clean checks;
it is "weak" only after failing in 2 checks; a real failed word displaces the generic pair.
`uv run --script scripts/pair_queue.py next` says what to practise. When a session has nothing else due and
the last check is 2 or more days old (`practice_due`), offer a 5-minute pair practice.

## The base check today (no program needed)

1. The learner reads a sentence or a word in a carrier phrase (never isolated words: speech
   engines fail on them) and records it with any recorder they have, then gives the file path.
2. Transcribe it (`tts_build.FasterWhisper().transcribe(path, language)`), then
   `wer.intelligibility(reference, transcript)`, `wer.word_diff(...)` and, for a minimal pair,
   `wer.pair_heard(transcript, word, other)`.
3. Report as a hint, with the diff; log nothing as a score unless the course's guide defines a
   pronunciation criterion (and then only from verified pairs).

## The check program (to build inside a course that wants it)

When a course wants a full practice window, build it in the course (`scripts/`), with this
architecture, proven in real courses:

- **A runner without content.** All content comes from a session file, `session.json`:
  `{title, language, policy, thresholds, sections: [{kind, items: [{id, prompt, gloss, hints,
  model_audio: [files], words, pair}]}]}`. The runner never contains words of any language.
- **Results saved after every item**, atomically, to `result.json`:
  `{session, complete: false|true, items: [{id, section, attempts: [{audio, transcript, scores,
  outcome}], outcome}]}`. A session cut halfway keeps `complete: false` and everything done so
  far. One audio file per attempt in the session folder.
- **Sections**: perception (a pair inside a carrier phrase, two options to choose from; a
  homograph read in context), practice with repetition (model in rotating voices, record, scores,
  the hint ladder, failed items re-queued once), production (read a text aloud: intelligibility,
  word-by-word diff, the discriminating pairs).
- **In the browser, on the core's local server.** `core/coursechef/media.py` already serves a page
  and files from `127.0.0.1` with a token, reports page events to a status file and stops by
  itself when the page is closed. The course's copy adds what it needs:
  - recording in the page with the browser's recorder (`MediaRecorder`), sent to the server, which
    stores it and, if the evaluator wants WAV mono 16 kHz, converts it with the audio decoder
    that `faster-whisper` already installs (no system program);
  - the same keyboard shortcuts as the player, scores and diagnosis shown after each attempt,
    results saved on the server side;
  - closing the tab means "finished": the server writes `complete` and the assistant, waiting in
    the background on the status file, is told. The window never closes itself silently.
- **The assistant prepares and reads, the learner practises.** The assistant writes
  `session.json`, launches the page, waits in the background, then reads `result.json` and updates
  the pair queue and the cards. An evaluation server that stopped is simply started again.

No template of this program ships with the kit yet; build it only when a course asks for it,
and record it in that course's maintenance history.
