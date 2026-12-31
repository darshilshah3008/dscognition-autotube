"""The hiss is taken out of the cloned voice (autotube/cleanvoice.py). Needs ffmpeg, no network, no model."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from autotube import cleanvoice, tts  # noqa: E402
from autotube.common import ROOT, load_config  # noqa: E402

PRESENTER = ROOT / "assets" / "presenter"
VC = load_config()["voice_clone"]


def save(path: Path, x) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(cleanvoice.RATE), "-ac", "1", "-i", "-",
                    str(path)], input=np.asarray(x, np.float32).tobytes(), check=True)
    return path


def likeness(got, true) -> float:
    """How close a recording is to the clean original, in dB (SI-SNR): higher is closer."""
    n = min(len(got), len(true))
    a, b = got[:n] - got[:n].mean(), true[:n] - true[:n].mean()
    s = (a @ b) / (b @ b) * b
    return float(10 * np.log10((s @ s) / ((a - s) @ (a - s))))


def noisy(clip: str):
    """A clean recording of the owner, with a steady hiss 21 dB under the speech, as in his voice sample."""
    true = cleanvoice.read(PRESENTER / clip)
    speech = np.percentile(cleanvoice.levels(true), 90)
    hiss = np.random.default_rng(1).standard_normal(len(true)).astype(np.float32)
    return true, true + hiss * 10 ** ((speech - 21) / 20)


def test_the_real_sample_is_cleaned(tmp_path):
    ref = ROOT / VC["reference"]
    before, after = cleanvoice.clean(ref, tmp_path / "c.wav", VC["reference_seconds"])
    assert before < 25 and after > 45, (before, after)
    assert len(cleanvoice.read(tmp_path / "c.wav")) / cleanvoice.RATE == pytest.approx(VC["reference_seconds"], abs=0.05)


@pytest.mark.parametrize("clip", ["01_welcome.mp4", "edge_welcome.mp4"])
def test_hiss_goes_and_the_voice_stays(tmp_path, clip):
    true, x = noisy(clip)
    before, after = cleanvoice.clean(save(tmp_path / "n.wav", x), tmp_path / "c.wav")
    out = cleanvoice.read(tmp_path / "c.wav")
    assert after > before + 20, (before, after)
    assert likeness(out, true) > likeness(x, true) - 0.5                    # not further from the original than before
    n = min(len(out), len(true))
    loud = (lv := cleanvoice.levels(true[:n])) > np.percentile(lv, 60)
    assert abs((cleanvoice.levels(out[:n]) - lv)[loud].mean()) < 2.5         # the words keep their loudness


def test_length_is_kept_and_a_clean_voice_is_not_harmed(tmp_path):
    src = PRESENTER / "01_welcome.mp4"
    true = cleanvoice.read(src)
    cleanvoice.clean(src, tmp_path / "c.wav")
    out = cleanvoice.read(tmp_path / "c.wav")
    assert abs(len(out) - len(true)) <= cleanvoice.FRAME                     # captions are timed to the original
    assert likeness(out, true) > 20


def test_failure_leaves_the_voice_as_it_was(tmp_path):
    p = save(tmp_path / "short.wav", np.zeros(200))
    data = p.read_bytes()
    assert cleanvoice.clean(p, p) is None and p.read_bytes() == data
    assert cleanvoice.clean(tmp_path / "missing.wav", tmp_path / "x.wav") is None


def test_every_sentence_is_cleaned(tmp_path, monkeypatch):
    """The whole path with a stand-in for the model that speaks with a hiss."""
    _, x = noisy("01_welcome.mp4")
    asked = []

    class Worker:
        class stdin:
            write = staticmethod(asked.append)
            flush = staticmethod(lambda: None)

    def reply(proc, timeout):
        import json
        save(Path(json.loads(asked[-1])["out"]), x)
        return {"ok": True, "secs": len(x) / cleanvoice.RATE}

    monkeypatch.setattr(tts, "_start_worker", lambda: Worker)
    monkeypatch.setattr(tts, "_reply", reply)
    text = "This is one sentence that is long enough to be spoken alone, all by itself. " * 2
    sep = {}
    for clean in (False, True):
        monkeypatch.setattr(tts, "CLONE", {"language": "en", "tempo": 1.0, "clean": clean})
        secs, cues = tts._clone_speak(text, tmp_path / f"{clean}.mp3")
        assert len(cues) == 2 and secs == pytest.approx(cues[-1]["end"] + 0.18, abs=0.15)
        inside = cleanvoice.read(tmp_path / f"{clean}.mp3")[int(0.1 * 24000):int(3.6 * 24000)]
        sep[clean] = cleanvoice.separation(inside)
    assert sep[False] < 26 and sep[True] > sep[False] + 15, sep


def test_both_channels_clean_the_sample(monkeypatch, tmp_path):
    monkeypatch.setenv("VOICE_PYTHON", sys.executable)
    monkeypatch.setattr(tts, "CLONE", None)
    tts.configure({"voice_clone": VC})
    assert VC["clean"] and Path(tts.CLONE["reference"]).name == "voice_reference_clean.wav"
