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


def test_upload_tags():
    """Few, specific tags: the cap keeps the script's first tags and the channel's standing ones."""
    from autotube import youtube
    y = cfg["youtube"]
    lang = cfg["languages"][0]["code"]
    base = (y.get("base_tags") or {}).get(lang) or []
    own = [f"subject tag {i}" for i in range(30)]
    got = youtube._tags(own, base, y.get("max_tags"))
    assert y.get("max_tags") and len(got) == y["max_tags"] <= 15, (y.get("max_tags"), len(got))
    assert got[0] == own[0] and got[-len(base):] == base and len(base) <= 3, got
    assert len(youtube._tags(own, base)) > 20                      # no cap: packed to the character limit as before
    assert youtube._tags(own, base, 2)[-len(base):] == base        # a cap below the standing tags keeps those
    # a Short gets the video's own tags, with no list of generic ones pushed in front of them
    assert run.short_tags(cfg, own) == own, y.get("shorts_tags")


def test_episode():
    """A series episode knows its number and hands the viewer on to the next one."""
    for key, f in fm.items():
        if f.get("source") != "topics":
            continue
        t = f["topics"]
        first = programme.episode(f, t[0], [], lambda x: False)
        assert first == {"number": 1, "next": t[1]}, first
        third = programme.episode(f, t[2], t[:2], lambda x: False)
        assert third == {"number": 3, "next": t[3]}, third
        # a subject the history already covers is skipped as the next episode, and counted as made
        skip = programme.episode(f, t[0], [], lambda x: x == t[1])
        assert skip == {"number": 2, "next": t[2]}, skip
        assert programme.episode(f, t[-1], t[:-1], lambda x: False) == {"number": len(t), "next": None}
        assert programme.episode(f, "a forced topic that is not in the list", [], lambda x: False) is None
        block = programme.writer_block({**f, "episode": third})
        assert "episode 3" in block and t[3].split(":")[0] in block and f["name"] in block
        assert "episode" not in programme.writer_block(f)                     # no episode info: block as before
        assert "THIS IS A SHOW" not in programme.writer_block({**f, "episode": {"number": len(t), "next": None}})


def test_length():
    """Only a format that sets its own length differs from the channel's; the writer is told why."""
    v = cfg["video"]
    assert programme.length(cfg) == (int(v["target_words"]), str(v.get("segments", "7-8")),
                                     str(v.get("segment_words", "55-85")))
    assert programme.length(cfg, fm["news"]) == programme.length(cfg)
    longer = [k for k, f in fm.items() if f.get("target_words")]
    assert len(longer) <= 1, longer                                # a test on one series, not a new default
    for k in longer:
        words, segs, seg_words = programme.length(cfg, fm[k])
        assert 1.5 * v["target_words"] <= words <= 1000 and segs == fm[k]["segments"] and seg_words
        block = programme.writer_block(fm[k])
        assert str(words) in block and "never pad" in block
    for k, f in fm.items():
        if not f.get("target_words"):
            assert "DOCUMENTARY" not in programme.writer_block(f), k
    assert programme.length(cfg, {"target_words": 900}) == (900, str(v.get("segments", "7-8")),
                                                            str(v.get("segment_words", "55-85")))


def test_sources():
    """Sources are graded, the writer sees the grades, and a web address in the narration is caught."""
    from autotube.common import source_grade
    assert cfg.get("known_outlets") and len(set(cfg["known_outlets"])) == len(cfg["known_outlets"])
    assert source_grade("https://www.isro.gov.in/x") == "primary" == source_grade("https://ocw.mit.edu/a")
    assert source_grade("https://www.reuters.com/a") == "established"
    assert source_grade("https://spectrum.ieee.org/a") in ("established", "primary")
    for weak in ("https://jacar.es/a", "https://promptquorum.com/b", "https://serverman.co.uk/c", "",
                 "https://en.wikipedia.org/wiki/X"):
        assert source_grade(weak) == "other", weak
    for known in cfg["known_outlets"]:
        assert source_grade(f"https://www.{known}/story") in ("established", "primary"), known
    ev = [{"id": "E1", "claim": "a", "quotes": ["q"], "urls": ["https://jacar.es/a", "https://www.reuters.com/b"],
           "titles": ["", ""]},
          {"id": "E2", "claim": "b", "quotes": ["q"], "urls": ["https://promptquorum.com/b"], "titles": [""]}]
    assert research.evidence_grade(ev[0]) == "established" and research.evidence_grade(ev[1]) == "other"
    block = research._ev_block(ev)
    assert "jacar.es [other]" in block and "reuters.com [established]" in block
    script = {"segments": [
        {"narration": "Its download is 7.2 GB, per Ollama's docs. The 4.3 GB figure is another build, per jacar.es."},
        {"narration": "Ollama uses llama.cpp underneath. Space.com calls it seven stories tall. Needs Ollama 0.20."},
        {"narration": "About 14 GB at 16-bit, says Serverman.co.uk, and jacar.es again."}]}
    assert research.spoken_sites(script) == ["jacar.es", "serverman.co.uk"], research.spoken_sites(script)
    assert research.spoken_sites({"segments": [{"narration": "Reuters reports 3.5 million dollars a launch."}]}) == []
    assert "web address" in research.SOURCES and "SOURCE QUALITY" in research.SOURCE_RULES
    # mostly ungraded evidence: the writer is told the grades say little today, and is not held to them
    assert "TODAY" in research.sources_block([ev[1], ev[1], ev[0]]) and "1 of 3" in research.sources_block([ev[1], ev[1], ev[0]])
    assert research.sources_block([ev[0], ev[0], ev[1]]) == research.SOURCES == research.sources_block([])
    assert "Never thin the script" in research.SOURCES


def test_title_history():
    """The packaging step is shown the channel's latest titles once there are enough to show a pattern."""
    assert research.title_history([]) == "" and research.title_history(["one", "two"]) == ""
    titles = [f"Title number {i}" for i in range(12)]
    block = research.title_history(titles)
    assert "Title number 11" in block and "Title number 4" in block and "Title number 3\n" not in block
    assert "different" in block and research.title_history(["a", None, "", "b", "c"]).count("\n- ") == 3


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
    # a good first draft that reads a web address aloud goes back to the editor once, and the edit is used
    real, said = research.spoken_sites, [["jacar.es"], []]
    research.spoken_sites = lambda s: said.pop(0) if said else []
    try:
        script, err, calls = test_run(series, [4.5, 4.5], [True])
    finally:
        research.spoken_sites = real
    assert not err and len(calls["write"]) == 2 and script["title"] == "draft 2", (err, calls)
    assert "WEB ADDRESSES" in calls["write"][1]["lessons"] and "REVIEWER READ" not in calls["write"][1]["lessons"]
    # both drafts fail the fact-check: nothing is published, as before
    script, err, calls = test_run("news", [5.0], [False])
    assert script is None and "Fact-check gate failed twice" in err and calls["value"] == 0


if __name__ == "__main__":
    for t in (test_week, test_formats, test_share_tags, test_upload_tags, test_episode, test_length, test_sources, test_title_history,
              test_value_loop):
        t()
        print("ok", t.__name__)
