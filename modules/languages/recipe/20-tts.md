# Audio when the material has none: speech synthesis

## The audio chain (decide it with the learner while generating)

Every activity that needs audio (dictation, listening practice, pronunciation models) follows
the same chain. Stop at the first step the learner accepts:

1. **The material's own recordings.** Always first: real voices, the book's own texts.
   `audio.source: material`. Synthesis may still be offered for dictations of sentences that
   have no recording; say so.
2. **Speech synthesis over the internet** (`edge-tts`): neural voices, nothing to download
   (0 MB besides the package), needs an internet connection while the audio is built (not while
   it is played: files are saved in the course). `audio.source: tts`, `audio.tts_engine: edge-tts`.
3. **A downloaded voice that works offline** (`piper`): about 60–65 MB per voice model, one or
   two voices per language, quality below the online voices. `audio.source: local_voice`,
   `audio.tts_engine: piper`. Heavier local engines exist (larger multilingual models, some with
   voice cloning, several GB and often a graphics card); mention them only as an option for a
   learner who asks, never as the default.
4. **No audio.** The proposal says plainly, in the learner's language: *there will be no
   dictation and no listening exercises, because there is no audio*. Remove `dictation` and
   `listening` from the protocol and the criteria; shadowing becomes reading aloud.
   `audio.source: none`.

Describe each option to the learner by what it means for them (internet needed or not, how much
is downloaded, how natural it sounds), not by package names.

## Installing (only with the learner's approval, never during a study session)

- Online synthesis needs `edge-tts`, which the copied `scripts/tts_build.py` already declares in
  its PEP 723 header: uv fetches it on the first run, nothing is installed into the course. Add
  `speech` to `requires:` in `course.yaml` as well, so the course's own tools declare it too
  (`scaffold upgrade-tools --dest .` rewrites the header of `tools/study.py`).
- The quality check (`faster-whisper`, speech recognition, about 300 MB with its runtime) is not
  in that header, because it is a download worth asking about: with the learner's approval, run
  `uv run --with faster-whisper --script scripts/tts_build.py ...` (the script says exactly this
  when the package is missing).
- An offline voice: `uv run --with piper-tts --script scripts/tts_build.py ...` (about 115 MB
  with its runtime), and download one voice model from the engine's published voice list: in
  `~/.coursechef/models/piper/`, run `uv run --with piper-tts -m piper.download_voices <voice>`
  (it writes `<voice>.onnx`, about 63 MB, and `<voice>.onnx.json`). It is not a kit extra: it is
  an option a course chooses.
- Models live outside the course (`~/.coursechef/models/`, or the folder in the environment
  variable `COURSECHEF_MODELS`), so several courses share them and the course folder stays small.
- If something is missing during a study session, do not ask the learner to install it: file an
  incident for the maintenance session and fall back (material audio or reading aloud).

## Voices

- List the voices of the target language: `uv run --script scripts/tts_build.py --list-voices`.
- Choose 3–6 with the learner (or by listening to a sample sentence each) and write them in
  `module_config.languages.audio.voices`. Prefer voices of the variety being learned.
- A voice that keeps failing the quality check for one sound is dropped from that course's list.
- Each sentence gets a random approved voice; a character in a dialogue keeps one voice for the
  whole unit (`state.modules.languages.voices_per_character`).

## The quality check

Speech synthesis sometimes swallows a word, reads a number wrongly or stresses a word on the
wrong syllable. When `faster-whisper` is installed, `tts_build.py` transcribes every file:

- a sentence must be intelligible (at least 80 % of its words recognised, `wer.py`);
- a pronunciation item must be heard as the requested word and **not** as its pair;
- a failure is regenerated with another voice, up to 4 voices; if none passes, the item is
  **omitted and the result says so** (for a dictation, the key is rewritten without it).

The recogniser is one multilingual model, `small`, about 480 MB, downloaded once on first use
to `~/.coursechef/models/whisper/` and shared by every language. Without it the audio is kept
unchecked (the manifest says `qc: false`) and the tutor listens for defects during the session.

## Where things go

- Audio: `<course>/media/tts/<unit>/<name>/NN.mp3` (online voices give MP3, offline ones WAV;
  the browser player plays both, no conversion needed).
- `manifest.json` beside it: engine, which voice read each item, every try and its check.
- Build: `uv run --script scripts/tts_build.py --items ITEMS.json --out media/tts/05/scene --unit 05`,
  where `ITEMS.json` is `[{"text": ..., "character": ...}]`; play it with
  `uv run --script tools/study.py media play --list <playlist>` or one file at a time.
