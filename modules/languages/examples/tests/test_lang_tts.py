"""tts_build.py and dictation_build.py with a fake engine and a fake recogniser: no network, no models."""
import json
import subprocess
import sys

import pytest
from lang_examples_support import SCRIPTS, crlf_files, make_course

import dictation_build as db
import tts_build as tb


class FakeEngine:
    """'Audio' is the voice and the text; voices listed in `garbled` produce noise."""
    name = "fake"

    def __init__(self, garbled=()):
        self.garbled, self.calls = set(garbled), []

    def synthesize(self, text, voice, rate=1.0):
        self.calls.append(voice)
        spoken = "zzz qqq" if voice in self.garbled else text
        return f"{voice}|{spoken}".encode("utf-8"), ".mp3"


class FakeRecogniser:
    def transcribe(self, path, language):
        return path.read_bytes().decode("utf-8").split("|", 1)[1]


VOICES = ["v1", "v2", "v3", "v4", "v5"]


def test_without_a_recogniser_every_item_is_kept_unchecked(tmp_path):
    m = tb.build([{"text": "one"}, {"text": "two"}], tmp_path, FakeEngine(), VOICES, seed=1)
    assert [r["status"] for r in m["items"]] == ["unchecked", "unchecked"] and m["qc"] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["01.mp3", "02.mp3", "manifest.json"]


def test_a_failed_check_is_regenerated_with_another_voice(tmp_path):
    engine = FakeEngine(garbled={"v1", "v2", "v3"})
    m = tb.build([{"text": "a clear sentence"}], tmp_path, engine, VOICES, transcriber=FakeRecogniser(), seed=3)
    record = m["items"][0]
    assert record["status"] == "ok" and record["voice"] not in engine.garbled
    assert [t["passed"] for t in record["tries"]][-1] is True and len(set(engine.calls)) == len(engine.calls)
    assert (tmp_path / record["file"]).exists()


def test_when_no_voice_passes_the_item_is_omitted_visibly(tmp_path):
    m = tb.build([{"text": "fine"}, {"text": "lost"}], tmp_path, FakeEngine(garbled=VOICES),
                 VOICES[:4] + [], transcriber=FakeRecogniser(), max_tries=4)
    assert m["omitted"] == [1, 2] and not list(tmp_path.glob("*.mp3"))
    assert all(len(r["tries"]) == 4 for r in m["items"])


def test_pronunciation_items_need_the_word_and_not_its_pair(tmp_path):
    class SaysPair(FakeEngine):
        def synthesize(self, text, voice, rate=1.0):
            return f"{voice}|{text.replace('ship', 'sheep') if voice == 'v1' else text}".encode(), ".mp3"
    m = tb.build([{"text": "say ship again", "must_hear": "ship", "must_not_hear": "sheep"}], tmp_path,
                 SaysPair(), ["v1", "v2"], transcriber=FakeRecogniser(), seed=0, characters=None)
    tries = m["items"][0]["tries"]
    assert m["items"][0]["voice"] == "v2" and all(t["heard"] in ("word", "other") for t in tries)


def test_a_character_keeps_its_voice(tmp_path):
    items = [{"text": "hello", "character": "A"}, {"text": "hi", "character": "B"},
             {"text": "bye", "character": "A"}]
    m = tb.build(items, tmp_path, FakeEngine(), VOICES, seed=7, characters={"B": "v5"})
    voices = [r["voice"] for r in m["items"]]
    assert voices[0] == voices[2] and voices[1] == "v5" and m["characters"]["A"] == voices[0] != "v5"


def test_hidden_text_stays_out_of_the_manifest(tmp_path):
    secret = "s\u00e9cret sentence"
    tb.build([{"text": secret}], tmp_path, FakeEngine(), VOICES, transcriber=FakeRecogniser(), hide_text=True)
    assert "cret sentence" not in (tmp_path / "manifest.json").read_text(encoding="utf-8")


def test_no_voices_is_a_clear_error(tmp_path):
    with pytest.raises(ValueError, match="voices"):
        tb.build([{"text": "x"}], tmp_path, FakeEngine(), [])


def test_dictation_from_the_key(tmp_path):
    root = make_course(tmp_path / "course \u00e9", [("03", False)])
    key = root / "keys" / "03" / "dictation-20260302.txt"
    key.parent.mkdir(parents=True)
    key.write_bytes("first one\nthe second\nthird here\n".encode("utf-8"))

    class LosesSecond(FakeEngine):
        def synthesize(self, text, voice, rate=1.0):
            return f"{voice}|{'noise' if text == 'the second' else text}".encode(), ".mp3"
    result = db.build(root, "03", "dictation-20260302", LosesSecond(), VOICES, transcriber=FakeRecogniser(), seed=2)
    assert (result["sentences"], result["omitted"]) == (2, 1)
    assert key.read_text(encoding="utf-8") == "first one\nthird here\n"          # key N = playlist N
    playlist = json.loads((root / "media/dictation/03/dictation-20260302/playlist.json").read_text(encoding="utf-8"))
    assert [i["label"] for i in playlist] == ["1", "2"]
    assert "first one" not in json.dumps(result) and "first one" not in json.dumps(playlist)

    redone = db.redo(root, "03", "dictation-20260302", 2, FakeEngine(), VOICES, transcriber=FakeRecogniser(), seed=5)
    assert redone["ok"] and redone["attempt"] == 2 and redone["voice"] != result["voices"][1]
    single = json.loads((root / "media/dictation/03/dictation-20260302/retry-02.json").read_text(encoding="utf-8"))
    assert (root / "media/dictation/03/dictation-20260302" / single[0]["file"]).exists()
    assert db.redo(root, "03", "dictation-20260302", 2, FakeEngine(), VOICES, seed=6)["attempt"] == 3
    with pytest.raises(ValueError, match="three times"):
        db.redo(root, "03", "dictation-20260302", 2, FakeEngine(), VOICES, seed=7)
    with pytest.raises(ValueError):
        db.redo(root, "03", "dictation-20260302", 9, FakeEngine(), VOICES)
    assert crlf_files(root) == []


def test_examples_import_without_any_speech_package():
    """The scripts load, and say what is missing, without edge-tts, faster-whisper or piper."""
    code = ("import sys\n"
            "for name in ('edge_tts', 'faster_whisper', 'piper'):\n"
            "    sys.modules[name] = None\n"
            f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
            "import tts_build, dictation_build, wer, pair_queue, audio_review_queue, phonetics_validate\n"
            "assert tts_build.default_transcriber('auto') is None\n"
            "try:\n"
            "    tts_build.make_engine('edge-tts').synthesize('x', 'v')\n"
            "except tts_build.MissingPackage as e:\n"
            "    print('missing:', e)\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    # edge-tts is in this script's own header, so under uv it can never be missing: reaching the
    # message means the script was run with a bare python, and the fix is to run it through uv
    assert "missing: edge-tts is declared in this script's header but is not importable" in done.stdout
    assert "uv run --script scripts/tts_build.py" in done.stdout and "--with" not in done.stdout


def test_missing_package_advice_depends_on_the_header():
    """`uv run --with X` only makes sense for a package the header does not declare (faster-whisper,
    piper-tts); for one it does declare the cause is not running through uv, and `--with` would be
    advice that cannot be the fix. An earlier version gave `--with edge-tts` for the declared package
    and this file protected it."""
    code = ("import sys\n"
            "for name in ('edge_tts', 'faster_whisper', 'piper'):\n"
            "    sys.modules[name] = None\n"
            f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
            "import tts_build\n"
            "for module in ('faster_whisper', 'piper'):\n"
            "    try:\n"
            "        tts_build._need(module)\n"
            "    except tts_build.MissingPackage as e:\n"
            "        print('missing:', e)\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert "uv run --with faster-whisper --script scripts/tts_build.py" in done.stdout
    assert "uv run --with piper-tts --script scripts/tts_build.py" in done.stdout
