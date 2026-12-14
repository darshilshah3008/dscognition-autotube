"""The named person on the thumbnail (autotube/person.py): every rule must pass, with no network and no model."""
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from autotube import person, render, visuals  # noqa: E402

CFG = {"video": {"thumbnail_person": ["news"]}, "models": {"picker": "x"}}
SCRIPT = {"title": "NVIDIA Claims 2x AI Speed", "thumbnail_text": "JETSON 2X?",
          "segments": [{"narration": "A new board is here."},
                       {"narration": "NVIDIA chief executive Jensen Huang said the board is twice as fast."}]}
EVIDENCE = [{"claim": "Jensen Huang announced the board at GTC.", "quotes": ["twice the performance"]}]
PHOTO = {"url": "u", "page": "p", "title": "Jensen Huang at Computex", "desc": "", "credit": "X / Wikimedia Commons, CC BY 4.0"}


def portrait(path: Path) -> bool:
    """Stand-in portrait: one of the founder's own cut-outs on a plain background."""
    src = sorted((render.ASSETS / "presenter").glob("*.png"))[0]
    cut = Image.open(src).convert("RGBA")
    bg = Image.new("RGB", (cut.width + 400, cut.height + 100), (120, 130, 140))
    bg.paste(cut, (200, 100), cut)
    bg.save(path, "JPEG")
    return True


def test_names():
    assert person.named_in("Jensen Huang", "CEO Jensen Huang said so")
    assert not person.named_in("Jensen Huang", "Huang said so")            # the surname alone is not enough
    assert not person.named_in("Huang", "Jensen Huang said so")            # the model must give a full name
    assert person.spoken_segment("Jensen Huang", SCRIPT) == 1
    assert person.in_evidence("Jensen Huang", EVIDENCE)


def run(tmp_path, monkeypatch, cfg=CFG, script=SCRIPT, evidence=EVIDENCE, fmt="news", name="Jensen Huang", photos=(PHOTO,)):
    pytest.importorskip("cv2")
    pytest.importorskip("rembg")
    monkeypatch.setattr(visuals, "commons", lambda q, n=12, landscape=True: list(photos))
    monkeypatch.setattr(person, "_download", lambda url, path: portrait(path))
    return person.find(cfg, script, evidence, tmp_path, fmt, ask=lambda s, u: {"person": name, "reason": "r"})


def test_passes_and_makes_a_card(tmp_path, monkeypatch):
    who = run(tmp_path, monkeypatch)
    assert who and who["name"] == "Jensen Huang" and who["segment"] == 1
    cut = Image.open(who["card"])
    assert cut.mode == "RGBA" and cut.height == 754 and cut.getchannel("A").getextrema() == (0, 255)
    out = render.thumbnail("JETSON 2X?", None, "Edge Cognition", tmp_path / "t.jpg", presenter=Path(who["card"]),
                           inset=True, tricolour=False, presenter_scale=0.72)
    assert Image.open(out).size == (1280, 720)


def test_rules(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, fmt="run_local") is None                           # guides never get a person
    assert run(tmp_path, monkeypatch, name=None) is None                                 # the model says nobody
    assert run(tmp_path, monkeypatch, name="Sam Altman") is None                         # not named in the script
    assert run(tmp_path, monkeypatch, evidence=[{"claim": "A board.", "quotes": []}]) is None   # not in the evidence
    assert run(tmp_path, monkeypatch, photos=({**PHOTO, "title": "NVIDIA headquarters"},)) is None   # photo not of them
    assert run(tmp_path, monkeypatch, cfg={"video": {}, "models": {}}) is None           # switched off


def test_no_face_is_rejected(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    monkeypatch.setattr(visuals, "commons", lambda q, n=12, landscape=True: [PHOTO])
    monkeypatch.setattr(person, "_download", lambda url, path: Image.new("RGB", (1200, 800), (30, 60, 90)).save(path) or True)
    assert person.find(CFG, SCRIPT, EVIDENCE, tmp_path, "news", ask=lambda s, u: {"person": "Jensen Huang"}) is None


def test_channel_rule_reaches_the_model(tmp_path, monkeypatch):
    seen = {}
    cfg = {"video": {"thumbnail_person": ["news"], "thumbnail_person_rule": "never a serving politician"}, "models": {}}
    person.find(cfg, SCRIPT, EVIDENCE, tmp_path, "news", ask=lambda s, u: seen.update(sys=s) or {"person": None})
    assert "never a serving politician" in seen["sys"] and "ONLY when the video is about" in seen["sys"]
