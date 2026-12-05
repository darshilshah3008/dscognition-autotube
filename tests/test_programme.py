"""Checks for the weekly programme, the value-check loop and the share hashtags. No network and no API calls:
the model steps are replaced by stand-ins.

    python tests/test_programme.py            # DS Cognition Hub settings
    python tests/test_programme.py edge       # Edge Cognition settings
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if len(sys.argv) > 1:
    os.environ["AUTOTUBE_CHANNEL"] = sys.argv[1]
for k in ("YT_REFRESH_TOKEN", "GITHUB_EVENT_NAME", "TELEGRAM_BOT_TOKEN"):
    os.environ.pop(k, None)

import run  # noqa: E402
from autotube import analysis, programme, research, sources, visuals  # noqa: E402
from autotube.common import load_config  # noqa: E402

cfg = load_config()
fm = programme.formats(cfg)


def test_week():
    week = cfg["programme"]["week"]
    assert set(week) == set(programme.DAYS), week
    made = 0
    for i, day in enumerate(programme.DAYS):          # 7 Dec 2026 is a Monday
        got = programme.today(cfg, datetime(2026, 12, 7 + i, 11, 30, tzinfo=timezone.utc))
        if str(week[day]).lower() in ("off", "false"):
            assert got is None, (day, got)
        else:
            assert got and got[0] == week[day] and got[0] in fm, (day, got)
            made += 1
    assert 2 <= made <= 5, made
    # 19:00 UTC on Sunday is already Monday in India
    late = programme.today(cfg, datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc))
    assert (late[0] if late else "off") == str(week["mon"]).lower()
    assert programme.today({**cfg, "programme": {}})[0] == "news"          # no programme: news every day
    assert programme.today(cfg, forced="news")[0] == "news"


def test_formats():
    series = cfg["youtube"]["series"]
    for key, f in fm.items():
        if f.get("source") != "topics":
            continue
        assert len(f["topics"]) >= 12 and len(set(f["topics"])) == len(f["topics"]), key
        assert len(f["parts"]) == 3 and f["series"] in series, key
        block = programme.writer_block(f)
        assert f["name"] in block and "Part 3" in block
        first = programme.next_topic(f, [], lambda t: False)
        assert first == f["topics"][0]
        assert programme.next_topic(f, [first], lambda t: False) == f["topics"][1]
        assert programme.next_topic(f, f["topics"], lambda t: False) is None
    assert programme.writer_block(fm["news"]) == ""


def test_share_tags():
    tags = run.share_tags({"tags": ["Third Aircraft Carrier", "India Third Aircraft Carrier",
                                    "Third Aircraft Carrier Explained", "Navy Chief Swaminathan", "INS Vikrant"]})
    assert tags == "#ThirdAircraftCarrier #NavyChiefSwaminathan #INSVikrant", tags
    assert run.share_tags({"hashtags": ["Ollama", "LocalLLM"], "tags": ["ollama news"]}) == "#Ollama #LocalLLM"


def test_run(fmt_key: str, scores: list[float], fact_ok: list[bool]):
    """One dry run through main() with stand-ins: returns (script written to disk, report)."""
    sample = json.loads((ROOT / "tests" / ("sample_edge.json" if os.environ.get("AUTOTUBE_CHANNEL") else
                                           "sample_script.json")).read_text(encoding="utf-8"))
    calls = {"write": [], "value": 0, "fact": 0}
    hist = {"videos": [], "used_urls": [], "used_evergreen": []}

    def write_script(c, topic, angle, evidence, lessons="", fmt=None):
        calls["write"].append({"topic": topic, "lessons": lessons, "fmt": (fmt or {}).get("name")})
        return {**json.loads(json.dumps(sample["script"])), "title": f"draft {len(calls['write'])}"}

    def fact_check(c, draft, evidence):
        ok = fact_ok[min(calls["fact"], len(fact_ok) - 1)]
        calls["fact"] += 1
        return draft, {"removed_ratio": 0.0 if ok else 0.9, "words": 999, "removed": [], "total": 10}

    def value_check(c, script, recent, fmt=None):
        s = scores[min(calls["value"], len(scores) - 1)]
        calls["value"] += 1
        return {"scores": {"takeaway": s, "opportunity": s, "density": s, "freshness": s, "engagement": s}, "overall": s,
                "fix": "name the company in the first sentence", "best_line": ""}

    class Stop(Exception):
        pass

    def stop(*a, **k):
        raise Stop

    research.research = lambda c, t, a, d: sample["evidence"]
    research.evidence_ok = lambda ev: (True, "stand-in")
    research.pick_topic = lambda *a, **k: None
    research.write_script, research.fact_check, research.value_check = write_script, fact_check, value_check
    research.revise = lambda c, script, notes, ev, fmt=None: write_script(c, "(edit of the first draft)", "", ev, notes, fmt)
    research.fix_opening = lambda c, s, *a, **k: s
    research.package = stop
    sources.load_history = lambda: hist
    sources.fetch_candidates = lambda c: []
    analysis.previous_lessons = lambda: {"lessons": []}
    visuals.find_images = stop                        # the run ends once the script is settled
    sys.argv = ["run.py", "--dry-run", "--format", fmt_key]
    try:
        run.main()
    except Stop:
        pass
    except SystemExit as e:
        return None, str(e), calls
    out = sorted((ROOT / "out").glob("*/script_en.json"))[-1]
    return json.loads(out.read_text(encoding="utf-8")), None, calls


def test_value_loop():
    series = next(k for k, f in fm.items() if f.get("source") == "topics")
    # good first draft: one write, kept
    script, err, calls = test_run(series, [4.5], [True])
    assert not err and len(calls["write"]) == 1 and script["title"] == "draft 1", (err, calls)
    assert calls["write"][0]["fmt"] == fm[series]["name"] and calls["write"][0]["topic"] == fm[series]["topics"][0]
    assert script["value"]["overall"] == 4.5
    # weak first draft, better rewrite: the rewrite is told the reviewer's notes and is kept
    script, err, calls = test_run(series, [2.0, 4.0], [True])
    assert len(calls["write"]) == 2 and "REVIEWER" in calls["write"][1]["lessons"] and script["title"] == "draft 2"
    assert calls["write"][1]["topic"] == "(edit of the first draft)"      # the second pass edits, it does not rewrite
    # weak first draft, rewrite even weaker: the first draft is kept
    script, err, calls = test_run(series, [3.0, 2.0], [True])
    assert script["title"] == "draft 1" and script["value"]["overall"] == 3.0
    # weak first draft, rewrite fails the fact-check: the checked first draft is still published
    script, err, calls = test_run(series, [2.0], [True, False])
    assert not err and script["title"] == "draft 1"
    # both drafts fail the fact-check: nothing is published, as before
    script, err, calls = test_run("news", [5.0], [False])
    assert script is None and "Fact-check gate failed twice" in err and calls["value"] == 0


if __name__ == "__main__":
    for t in (test_week, test_formats, test_share_tags, test_value_loop):
        t()
        print("ok", t.__name__)
