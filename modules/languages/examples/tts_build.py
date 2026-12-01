# /// script
# requires-python = "==3.12.*"
# dependencies = ["edge-tts", "pyyaml"]
# ///
"""Synthesise sentences with a text-to-speech engine, check each by speech recognition, log it all.

Copied into a language course's scripts/ (recipe/20-tts.md), with wer.py and course_link.py,
only when the course's audio comes from speech synthesis. No language content: the engine,
the approved voices and the target language come from course.yaml
(module_config.languages.audio and target_language).

- Engines (lazy imports, so this file loads without them): `edge-tts` (online, nothing to
  download) and `piper` (a voice model downloaded once, works offline). Any object with
  `synthesize(text, voice, rate) -> (bytes, extension)` can be passed instead (tests use a fake).
- Voices: a random approved voice per sentence; a character keeps one voice for the whole unit.
- Quality check (when a recogniser is installed, `faster-whisper`): the audio is transcribed and
  must be intelligible (or, for a pronunciation item, the requested word heard and not its pair).
  A failure is regenerated with another voice, up to `max_tries`; when no voice passes, the item
  is omitted and the result says so.
- Log: `manifest.json` next to the audio (which voice read what, every try and its transcript).

    uv run --script scripts/tts_build.py --items ITEMS.json --out media/tts/05/scene --unit 05
    uv run --script scripts/tts_build.py --list-voices
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import wave
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wer  # noqa: E402

MODELS = Path(os.environ.get("COURSECHEF_MODELS") or Path.home() / ".coursechef" / "models")
INSTALL = {"edge_tts": "edge-tts", "faster_whisper": "faster-whisper", "piper": "piper-tts"}


class MissingPackage(RuntimeError):
    pass


def _declared() -> set[str]:
    """The packages this file's own PEP 723 header declares (empty when it is run without one)."""
    import re
    try:
        text = Path(__file__).read_text(encoding="utf-8")
    except OSError:
        return set()
    found = re.search(r"(?m)^#\s*dependencies\s*=\s*\[([^\]]*)\]", text)
    return {p.strip().strip("\"'") for p in found.group(1).split(",") if p.strip()} if found else set()


def _need(module: str):
    import importlib
    try:
        return importlib.import_module(module)
    except ImportError as e:
        name = INSTALL.get(module, module)
        if name in _declared():
            # the header brings it, so uv would have: the only way here is not running through uv
            raise MissingPackage(f"{name} is declared in this script's header but is not importable: it was "
                                 f"not run through uv. Run it as `uv run --script scripts/tts_build.py ...` "
                                 f"(not with a bare python)") from e
        raise MissingPackage(f"{name} is not among the packages this script's header declares. With the "
                             f"learner's approval, run the command again with it added: "
                             f"`uv run --with {name} --script scripts/tts_build.py ...` (recipe/20-tts.md "
                             f"has the sizes and what each package is for)") from e


# --------------------------------------------------------------------------- engines

class EdgeTTS:
    """Online neural voices (needs internet; nothing downloaded). Output: MP3."""
    name = "edge-tts"

    def synthesize(self, text: str, voice: str, rate: float = 1.0) -> tuple[bytes, str]:
        edge_tts = _need("edge_tts")

        async def run() -> bytes:
            chunks = []
            speed = f"{round((rate - 1) * 100):+d}%"
            async for chunk in edge_tts.Communicate(text, voice, rate=speed).stream():
                if chunk.get("type") == "audio":
                    chunks.append(chunk["data"])
            return b"".join(chunks)
        data = asyncio.run(run())
        if not data:
            raise RuntimeError(f"edge-tts returned no audio for voice {voice}")
        return data, ".mp3"

    def voices(self, language: str | None) -> list[str]:
        edge_tts = _need("edge_tts")
        found = asyncio.run(edge_tts.list_voices())
        prefix = (language or "").lower()
        return sorted(v["ShortName"] for v in found if not prefix or v["Locale"].lower().startswith(prefix))


class Piper:
    """A local voice model (`<voice>.onnx` + `<voice>.onnx.json` under MODELS/piper). Output: WAV."""
    name = "piper"

    def __init__(self, folder: Path | None = None):
        self.folder = Path(folder or MODELS / "piper")
        self._loaded: dict[str, object] = {}

    def synthesize(self, text: str, voice: str, rate: float = 1.0) -> tuple[bytes, str]:
        piper = _need("piper")
        model = self.folder / f"{voice}.onnx"
        if not model.exists():
            raise FileNotFoundError(f"voice model {model} not found (recipe/20-tts.md: downloading a voice)")
        if voice not in self._loaded:
            self._loaded[voice] = piper.PiperVoice.load(str(model))
        engine = self._loaded[voice]
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav:
            if hasattr(engine, "synthesize_wav"):          # piper-tts 1.3 and later
                config = piper.SynthesisConfig(length_scale=1 / rate) if hasattr(piper, "SynthesisConfig") else None
                engine.synthesize_wav(text, wav, syn_config=config)
            else:                                          # earlier versions
                engine.synthesize(text, wav, length_scale=1 / rate)
        return buffer.getvalue(), ".wav"

    def voices(self, language: str | None) -> list[str]:
        prefix = (language or "").replace("-", "_").lower()
        return sorted(p.stem for p in self.folder.glob("*.onnx") if p.stem.lower().startswith(prefix))


ENGINES = {"edge-tts": EdgeTTS, "piper": Piper}


def make_engine(name: str | None):
    if name not in ENGINES:
        raise ValueError(f"unknown engine {name!r}; known: {sorted(ENGINES)}")
    return ENGINES[name]()


class FasterWhisper:
    """Speech recognition for the quality check: one multilingual model (~480 MB) for every language,
    downloaded once to MODELS/whisper."""

    def __init__(self, model: str = "small"):
        self.model_name, self._model = model, None

    def transcribe(self, path: Path, language: str | None) -> str:
        if self._model is None:
            fw = _need("faster_whisper")
            self._model = fw.WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                          download_root=str(MODELS / "whisper"))
        lang = (language or "").split("-")[0].lower() or None
        segments, _ = self._model.transcribe(str(path), language=lang, beam_size=5)
        return " ".join(s.text.strip() for s in segments)


def default_transcriber(qc: str = "auto"):
    """The recogniser when qc is on (auto: only if faster-whisper is installed), else None."""
    if qc == "off":
        return None
    try:
        _need("faster_whisper")
    except MissingPackage:
        if qc == "on":
            raise
        return None
    return FasterWhisper()


# --------------------------------------------------------------------------- the build

def check(item: dict, transcript: str, min_intelligibility: float = 0.8) -> dict:
    """Pronunciation items (`must_hear`) need the word heard and not its pair; others, intelligibility."""
    if item.get("must_hear"):
        heard = wer.pair_heard(transcript, item["must_hear"], item.get("must_not_hear"))
        return {"passed": heard == "word", "heard": heard}
    score = wer.intelligibility(item["text"], transcript)
    return {"passed": score >= min_intelligibility, "intelligibility": score}


def _voice_order(voices: list[str], rng: random.Random, first: str | None, exclude: set[str]) -> list[str]:
    pool = [v for v in voices if v not in exclude]
    rng.shuffle(pool)
    if first and first in pool:
        pool.remove(first)
        pool.insert(0, first)
    return pool


def build(items: list[dict], out_dir, engine, voices: list[str], *, transcriber=None, language: str | None = None,
          seed: int | None = None, max_tries: int = 4, rate: float = 1.0, characters: dict | None = None,
          hide_text: bool = False, min_intelligibility: float = 0.8, stem: str = "") -> dict:
    """Synthesise every item into out_dir (NN.ext) and write manifest.json. Returns the manifest.

    items: [{text, id?, character?, must_hear?, must_not_hear?, exclude_voices?}]
    characters: character -> voice already fixed for this unit (completed and returned).
    hide_text: leave the texts out of the manifest (a dictation's key lives only in keys/).
    """
    if not voices:
        raise ValueError("no approved voices: set module_config.languages.audio.voices in course.yaml")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    characters = dict(characters or {})
    records = []
    for n, item in enumerate(items, 1):
        if not str(item.get("text") or "").strip():
            raise ValueError(f"item {n} has no text")
        who = item.get("character")
        if who and who not in characters:
            unused = [v for v in voices if v not in characters.values()] or list(voices)
            characters[who] = rng.choice(unused)
        order = _voice_order(voices, rng, characters.get(who) if who else None, set(item.get("exclude_voices") or []))
        record = {"n": n, "id": str(item.get("id", n)), "voice": None, "file": None, "status": "omitted", "tries": []}
        if who:
            record["character"] = who
        if not hide_text:
            record["text"] = item["text"]
        for voice in order[:max_tries]:
            data, ext = engine.synthesize(item["text"], voice, rate)
            path = out_dir / f"{stem}{n:02d}{ext}"
            path.write_bytes(data)
            attempt = {"voice": voice}
            if transcriber is None:
                record.update(voice=voice, file=path.name, status="unchecked")
                record["tries"].append(attempt)
                break
            transcript = transcriber.transcribe(path, language)
            verdict = check(item, transcript, min_intelligibility)
            attempt.update(verdict)
            if not hide_text:
                attempt["transcript"] = transcript
            record["tries"].append(attempt)
            if verdict["passed"]:
                record.update(voice=voice, file=path.name, status="ok")
                break
            path.unlink()
        records.append(record)
    manifest = {"engine": getattr(engine, "name", type(engine).__name__), "language": language,
                "qc": transcriber is not None, "characters": characters, "items": records,
                "omitted": [r["n"] for r in records if r["status"] == "omitted"]}
    write_json(out_dir / "manifest.json", manifest)
    return manifest


def write_json(path: Path, data) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def audio_settings(root: Path) -> dict:
    import course_link as link
    cfg = link.language_config(root)
    audio = cfg.get("audio") or {}
    return {"engine": audio.get("tts_engine"), "voices": list(audio.get("voices") or []),
            "language": cfg.get("target_language")}


def main(argv: list[str] | None = None) -> int:
    import course_link as link
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--items", help="JSON: [{text, character?, must_hear?, must_not_hear?}]")
    p.add_argument("--out", help="folder for the audio and manifest.json (inside the course's media/)")
    p.add_argument("--unit", help="keeps each character's voice for this unit (state)")
    p.add_argument("--qc", choices=["auto", "on", "off"], default="auto")
    p.add_argument("--rate", type=float, default=1.0)
    p.add_argument("--seed", type=int)
    p.add_argument("--list-voices", action="store_true", help="the engine's voices for the target language")
    p.add_argument("--course")
    a = p.parse_args(argv)
    root = link.course_root(a.course)
    settings = audio_settings(root)
    engine = make_engine(settings["engine"])
    if a.list_voices:
        link.emit({"engine": engine.name, "voices": engine.voices(settings["language"])})
        return 0
    if not (a.items and a.out):
        p.error("--items and --out are needed")
    per_unit = (link.read_namespace(root, "voices_per_character") or {}) if a.unit else {}
    manifest = build(link.read_structured(a.items), root / a.out, engine, settings["voices"],
                     transcriber=default_transcriber(a.qc), language=settings["language"], seed=a.seed,
                     rate=a.rate, characters=per_unit.get(str(a.unit), {}) if a.unit else None)
    if a.unit and manifest["characters"]:
        per_unit[str(a.unit)] = manifest["characters"]
        link.write_namespace(root, "voices_per_character", per_unit)
    link.emit({"out": str(root / a.out), "qc": manifest["qc"], "omitted": manifest["omitted"],
               "files": [r["file"] for r in manifest["items"] if r["file"]]})
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
