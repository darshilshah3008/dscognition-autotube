"""The Short written from the whole script (research.story_short, run.make_short). No network, no model."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run  # noqa: E402
from autotube import research  # noqa: E402

CFG = {"models": {"writer": "x"}, "video": {}, "channel": {"name": "C"}}
SEGS = [{"heading": "Hook", "narration": "India has 2 carriers."},
        {"heading": "Payoff", "narration": "A third would keep 2 at sea, and costs Rs 45,000 crore."}]
WORDS = " ".join(["word"] * 60)


def model(reply, seen=None):
    def ask(m, sys_, user, max_tokens=0, need=(), check=None, **k):
        if seen is not None:
            seen.append(user)
        check(reply)          # the real ask_json retries and then raises
        return reply
    return ask


def test_sees_whole_script(monkeypatch):
    seen = []
    monkeypatch.setattr(research, "ask_json", model({"narration": f"{WORDS} 45,000", "title": "2 carriers"}, seen))
    out = research.story_short(CFG, SEGS)
    assert "45,000 crore" in seen[0] and out.title == "2 carriers"


@pytest.mark.parametrize("reply", [{"narration": f"{WORDS} 99", "title": "t"}, {"narration": WORDS, "title": "7 ships"},
                                   {"narration": "too short", "title": "t"}])
def test_rejects(monkeypatch, reply):
    monkeypatch.setattr(research, "ask_json", model(reply))
    with pytest.raises(ValueError):
        research.story_short(CFG, SEGS)


def make(monkeypatch, tmp_path, story):
    said = []
    monkeypatch.setattr(research, "loop_short", lambda *a, **k: research.LoopText("loop", "L"))
    monkeypatch.setattr(run.tts, "speak", lambda text, *a, **k: (said.append(str(text)), (25.0, []))[1])
    monkeypatch.setattr(run.render, "short", lambda *a, **k: tmp_path / "s.mp4")
    run.make_short(CFG, {"code": "en", "voice": "v"}, SEGS[0], [], None, 20, None, "h", "m", tmp_path, "s", None, True,
                   story=story)
    return said


def test_story_then_loop(monkeypatch, tmp_path):
    monkeypatch.setattr(research, "story_short", lambda *a, **k: research.LoopText("story", "S"))
    assert make(monkeypatch, tmp_path, SEGS) == ["story"]
    assert make(monkeypatch, tmp_path, None) == ["loop"]          # switched off: as before

    def boom(*a, **k):
        raise ValueError("no")
    monkeypatch.setattr(research, "story_short", boom)
    assert make(monkeypatch, tmp_path, SEGS) == ["loop"]          # a failure never costs the day its Short
