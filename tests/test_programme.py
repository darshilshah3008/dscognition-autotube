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
for k in ("YT_REFRESH_TOKEN", "GITHUB_EVENT_NAME", "TELEGRAM_BOT_TOKEN", "GITHUB_TOKEN", "FORCE"):
    os.environ.pop(k, None)

import run  # noqa: E402
from autotube import alert, analysis, person, programme, render, research, sources, visuals  # noqa: E402
from autotube.common import load_config  # noqa: E402

cfg = load_config()
fm = programme.formats(cfg)
find_images = visuals.find_images                     # test_run replaces it


def test_week():
    live = cfg                                         # the settings as they are, one-day changes included
    week = live["programme"]["week"]
    assert set(week) == set(programme.DAYS), week
    plain = {**live, "programme": {k: v for k, v in live["programme"].items() if k != "dates"}}   # the plain week
    made = 0
    for i, day in enumerate(programme.DAYS):          # 7 Dec 2026 is a Monday
        got = programme.today(plain, datetime(2026, 12, 7 + i, 11, 30, tzinfo=timezone.utc))
        if str(week[day]).lower() in ("off", "false"):
            assert got is None, (day, got)
        else:
            assert got and got[0] == week[day] and got[0] in fm, (day, got)
            made += 1
    assert 2 <= made <= 5, made
    # 19:00 UTC on Sunday is already Monday in India
    late = programme.today(plain, datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc))
    assert (late[0] if late else "off") == str(week["mon"]).lower()
    assert programme.today({**plain, "programme": {}})[0] == "news"          # no programme: news every day
    assert programme.today(plain, forced="news")[0] == "news"
    # programme.dates: one IST date changed, the days around it untouched
    wed = datetime(2026, 12, 9, 11, 30, tzinfo=timezone.utc)
    one = lambda v: {**plain, "programme": {**plain["programme"], "dates": {"2026-12-09": v}}}
    assert programme.today(one("off"), wed) is None
    assert programme.today(one("news"), wed)[0] == "news"
    assert programme.today(one("news"), datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc)) == \
        programme.today(plain, datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc))      # already Thursday in India
    assert programme.today(one("off"), forced="news")[0] == "news"                  # a forced format still wins
    for d in (live["programme"].get("dates") or {}).values():                       # what is set today is valid
        assert str(d).lower() in ("off", "none", "false", "") or d in fm, d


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


def test_run(fmt_key: str, scores: list[float], fact_ok: list[bool], dry: bool = True, hist: dict | None = None,
             images=None):
    """One dry run through main() with stand-ins: returns (script written to disk, report)."""
    sample = json.loads((ROOT / "tests" / ("sample_edge.json" if os.environ.get("AUTOTUBE_CHANNEL") else
                                           "sample_script.json")).read_text(encoding="utf-8"))
    calls = {"write": [], "value": 0, "fact": 0}
    hist = hist if hist is not None else {"videos": [], "used_urls": [], "used_evergreen": []}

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
    sources.save_history = lambda h: calls.setdefault("saved", []).append(json.loads(json.dumps(h)))
    from autotube import youtube
    youtube.check_channel = lambda c: None            # no login is needed: the run stops before any upload
    sources.fetch_candidates = lambda c: []
    analysis.previous_lessons = lambda: {"lessons": []}
    visuals.find_images = stop                        # the run ends once the script is settled
    if images is not None:                            # ...or, with pictures given, once they have been counted
        visuals.find_images = lambda *a, **k: images
        visuals.find_clips = lambda segs, *a, **k: [[] for _ in segs]
        person.find = lambda *a, **k: None
        run.produce, research.translate_hindi = stop, lambda c, s: s
    sys.argv = ["run.py"] + (["--dry-run"] if dry else []) + ["--format", fmt_key]
    calls["made"] = False
    try:
        run.main()
    except Stop:
        calls["made"] = True                          # the script was settled and production began
    except SystemExit as e:
        return None, str(e), calls
    if not calls["made"]:                             # main() returned early: nothing was produced
        return None, None, calls
    out = sorted((ROOT / "out").glob("*/script_en.json"))[-1]
    return json.loads(out.read_text(encoding="utf-8")), None, calls


def test_variation():
    """Closing line, length and recap change from video to video, and stay the same within one video."""
    ctas = cfg["channel"]["call_to_actions"]
    lo, hi = cfg["video"]["target_words_range"]
    assert len(ctas) >= 4 and len(set(ctas)) == len(ctas) and cfg["channel"]["call_to_action"] in ctas
    assert all(cfg["channel"]["name"].split()[0] in c or "friend" in c for c in ctas), ctas
    picks = [programme.variation(cfg, f"2026-12-{d:02d} topic {d}") for d in range(1, 29)]
    assert programme.variation(cfg, "2026-12-07 x") == programme.variation(cfg, "2026-12-07 x")
    assert len({p["call_to_action"] for p in picks}) >= 3 and all(p["call_to_action"] in ctas for p in picks)
    assert len({p["target_words"] for p in picks}) >= 3 and all(lo <= p["target_words"] <= hi for p in picks)
    assert {p["recap"] for p in picks} == set(programme.RECAPS)
    assert cfg["video"]["min_words"] < lo
    # no list and no range: exactly the old behaviour
    plain = {"channel": {"call_to_action": "x"}, "video": {"target_words": 400}}
    got = programme.variation(plain, "any")
    assert got["call_to_action"] == "x" and got["target_words"] == 400
    assert programme.style_block({}) == "" == programme.style_block({"style": {"recap": ""}})
    assert "Do not list three takeaways" in programme.style_block({"style": {"recap": programme.RECAPS[1]}})


def test_view():
    """The script is asked for the channel's view, or given the owner's own take when he wrote one."""
    off = {**cfg, "video": {**cfg["video"], "owner_voice": False}}
    assert "Our read:" in research.view_block(off) and "prediction" in research.view_block(off)
    voiced = research.view_block({**cfg, "channel": {**cfg["channel"], "owner_profile": "a firmware\n engineer."},
                                  "video": {**cfg["video"], "owner_voice": True}})
    assert "My take:" in voiced and "a firmware engineer." in voiced and "prediction" in voiced
    assert "Our read:" not in voiced and "strongest point against" in voiced and "{profile}" not in voiced
    mine = research.view_block({**cfg, "video": {**cfg["video"], "owner_take": "  Ship engines are the\n real gap. "}})
    assert "My take:" in mine and "Ship engines are the real gap." in mine and "Our read:" not in mine
    # 15 Dec 2026: the view closes the video (in the recap, right before the call to action) in all three forms
    for block in (research.view_block(off), voiced, mine):
        assert "right before the call to action" in block and "{place}" not in block
        assert "last segment before the recap" not in block


def test_thumbnail_styles():
    """Where the words sit differs from one thumbnail to the next; every style draws a full-size image."""
    from PIL import Image
    from autotube import render
    wd = ROOT / "out" / "test_thumbs"
    wd.mkdir(parents=True, exist_ok=True)
    seen = set()
    for st in range(6):
        out = render.thumbnail("EDGE TEST?", None, "Channel", wd / f"t{st}.jpg", presenter=None, tricolour=False, style=st)
        im = Image.open(out).convert("L")
        assert im.size == (1280, 720)
        # which third of the frame, top to bottom and left to right, holds the bright words
        rows = [sum(im.crop((0, k * 240, 1280, k * 240 + 240)).point(lambda v: 255 if v > 235 else 0).getdata()) for k in range(3)]
        cols = [sum(im.crop((k * 427, 0, k * 427 + 427, 720)).point(lambda v: 255 if v > 235 else 0).getdata()) for k in range(3)]
        seen.add((rows.index(max(rows)), cols.index(max(cols))))
    assert len(seen) >= 4, seen


def test_floor():
    """A script scored under the publishing floor is not published on a real run, and a dry run still goes on."""
    floor = cfg["video"]["publish_floor"]
    assert 2.5 <= floor <= 3.5
    series = next(k for k, f in fm.items() if f.get("source") == "topics")
    first = fm[series]["topics"][0]
    # real run, both drafts weak: nothing is produced, the skip is recorded and saved
    hist = {"videos": [], "used_urls": [], "used_evergreen": []}
    script, err, calls = test_run(series, [floor - 1, floor - 0.6], [True], dry=False, hist=hist)
    assert script is None and err is None and not calls["made"], (err, calls)
    assert hist["floor_skips"] == {first: 1} and calls["saved"][-1]["floor_skips"] == {first: 1}
    assert hist["floor_last"] == f"{datetime.now(timezone.utc):%Y-%m-%d}"
    assert programme.next_topic(fm[series], run.series_used(hist), lambda t: False) == first      # tried again once
    # a second scheduled start on the same day does nothing: no research, no script
    os.environ["GITHUB_EVENT_NAME"] = "schedule"
    try:
        script, err, calls = test_run(series, [5.0], [True], dry=False, hist=hist)
    finally:
        os.environ.pop("GITHUB_EVENT_NAME", None)
    assert script is None and not calls["made"] and not calls["write"] and hist["floor_skips"] == {first: 1}
    hist["floor_last"] = "2026-01-01"                 # another day: the subject is tried again
    # a second skip of the same subject lets the series move on
    script, err, calls = test_run(series, [floor - 1], [True], dry=False, hist=hist)
    assert hist["floor_skips"] == {first: 2} and not calls["made"]
    assert programme.next_topic(fm[series], run.series_used(hist), lambda t: False) == fm[series]["topics"][1]
    # real run at or above the floor: production starts, nothing is recorded as skipped
    hist = {"videos": [], "used_urls": [], "used_evergreen": []}
    script, err, calls = test_run(series, [floor], [True], dry=False, hist=hist)
    assert calls["made"] and "floor_skips" not in hist and script["value"]["overall"] == floor
    # dry run under the floor: it is still made, so it can be reviewed
    script, err, calls = test_run(series, [floor - 1, floor - 1], [True])
    assert calls["made"] and script is not None and "saved" not in calls


def test_pictures():
    """31 Dec 2026: the Jetson guide was published with no picture in it. Empty segments get a wider search, and a
    video with too few pictures is held back."""
    import tempfile
    real = visuals.commons, visuals.nasa, visuals._download
    photo = lambda n: {"url": f"u/{n}", "page": "p", "title": n, "desc": "", "credit": "A / Wikimedia Commons, CC0"}
    library = {"Nvidia Jetson": [photo(f"NVIDIA Jetson Nano Developer Kit ({47616885630 + k})") for k in range(9)]
               + [photo("Graphics card")], "Jetson Orin Nano": [photo("ClawBox AI assistant device")]}
    asked = []
    visuals.commons = lambda q, n=12, landscape=True: asked.append(q) or list(library.get(q, []))
    visuals.nasa = lambda q, n=8: []
    visuals._download = lambda c, path, sess, state: {**c, "path": str(path)}
    segs = [{"heading": f"h{i}", "narration": "n", "image_queries": ["Jetson Orin Nano"]} for i in range(8)]
    find = lambda **k: find_images(segs, Path(tempfile.gettempdir()), choose=lambda l: {}, **k)
    try:
        assert visuals.distinct(find()) == 0                                     # what happened on 31 Dec
        words = visuals.name_words("How to Fit an 8B Model on a Jetson Orin Nano Super (8 GB)")
        assert words == {"jetson", "orin"}, words
        got = find(wider=lambda: ["Nvidia Jetson"], choose_wide=lambda l: [], must_name=words)
        shown = [g["title"] for s in got for g in s]
        assert all(got) and visuals.distinct(got) == 9 and "Graphics card" not in shown, shown
        assert got[0][0]["credit"] == "Shown: NVIDIA Jetson Nano Developer Kit | A / Wikimedia Commons, CC0"
        # without must_name (DS Cognition Hub, news) only what the model accepted is used
        assert visuals.distinct(find(wider=lambda: ["Nvidia Jetson"], choose_wide=lambda l: [])) == 0
        assert visuals.distinct(find(wider=lambda: ["Nvidia Jetson"], choose_wide=lambda l: [2, 0, 2, 99, "x"])) == 2
        # segments that all have a picture never trigger the wider search
        asked.clear()
        find_images(segs[:1], Path(tempfile.gettempdir()), choose=lambda l: {"0": [0]},
                            wider=lambda: 1 / 0, choose_wide=lambda l: [])
        assert asked == ["Jetson Orin Nano"]
    finally:
        visuals.commons, visuals.nasa, visuals._download = real
    assert visuals.shorter_searches("Nvidia Jetson Orin Nano") == ["Nvidia Jetson Orin Nano", "Nvidia Jetson Orin",
                                                                  "Nvidia Jetson"]
    assert visuals.shorter_searches("Waymo") == ["Waymo"]

    # the gate, on a real run: held back, recorded, the owner told, and no second try that day
    need, told = cfg["video"]["min_pictures"], []
    keep = (alert.owner, run.produce, visuals.find_clips, person.find, visuals.find_images)
    alert.owner = lambda title, text: told.append((title, text))
    series = next(k for k, f in fm.items() if f.get("source") == "topics")
    first = fm[series]["topics"][0]
    pics = lambda n: [[{"path": f"{k}.jpg", "credit": "c", "page": "p", "title": "t"}] for k in range(n)] + [[]] * 8
    try:
        hist = {"videos": [], "used_urls": [], "used_evergreen": []}
        _, err, calls = test_run(series, [5.0], [True], dry=False, hist=hist, images=pics(need - 1))
        assert err is None and not calls["made"] and hist["picture_skips"] == {first: 1} and len(told) == 1, (err, hist)
        assert calls["saved"][-1]["floor_last"] == f"{datetime.now(timezone.utc):%Y-%m-%d}"
        assert "no video today" in told[0][0] and first[:40] in told[0][1]
        assert run.series_used({"picture_skips": {"a": 1, "b": 2}, "floor_skips": {"a": 1, "c": 1}}) == ["a", "b"]
        # a dry run is still made, so it can be looked at; nobody is told
        _, err, calls = test_run(series, [5.0], [True], images=pics(0))
        assert len(told) == 1 and "saved" not in calls and "No video could be produced" in str(err), err
    finally:
        alert.owner, run.produce, visuals.find_clips, person.find, visuals.find_images = keep


def test_labels():
    """The big on-screen figure is never cut inside a word (31 Dec 2026: "67 sparse vs 33 de")."""
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for value in ("67 sparse vs 33 dense", "19.14 tokens per s", "$249", "about 100 million tokens per second on every one of the boards"):
        text, f = render.fit_words(d, value, "Bold", 120, 60, 1100)
        assert d.textlength(text, font=f) <= 1100
        assert set(text.replace(" …", "").split()) <= set(value.split()), text
    assert render.fit_words(d, "67 sparse vs 33 dense", "Bold", 120, 60, 1100)[0] == "67 sparse vs 33 dense"
    render.stat_card({"value": "67 sparse vs 33 dense", "label": "TOPS"})


def test_guide():
    """Guides are told to put the use before the numbers, and a list of figures goes back to the editor."""
    guides = [f for f in fm.values() if f.get("guide")]
    assert len(guides) == (2 if os.environ.get("AUTOTUBE_CHANNEL") else 0)
    for f in guides:
        assert "USE BEFORE NUMBERS" in programme.writer_block(f)
    assert "USE BEFORE NUMBERS" not in programme.writer_block({"parts": ["a"], "brief": "b"})
    seg = lambda text, part=1: {"segments": [{"part": part, "heading": "h", "narration": text}]}
    assert research.number_heavy(seg("It has 8 GB, 67 TOPS, 102 GB/s and costs $399.")) == ["h"]
    assert not research.number_heavy(seg("It has 8 GB and costs $1,399.50 with JetPack 6.1."))
    assert not research.number_heavy(seg("8, 67, 102 and 399", part=3))


def test_edit_entries():
    """The editor's reply is understood in the shapes it has come back in, and a wrong one is caught."""
    a, b, c = {"narration": "one"}, {"narration": "two"}, {"narration": "three"}
    f = research._edit_entries
    assert f([{**a, "i": 0}, {**b, "i": "1"}, {**c, "i": 2}], 3) == {0: {**a, "i": 0}, 1: {**b, "i": "1"}, 2: {**c, "i": 2}}
    assert f([a, b, c], 3) == {0: a, 1: b, 2: c}                       # no numbers, one per segment: in order
    assert f([a, b], 3) == {}                                           # no numbers and one missing: not usable
    assert set(f([{**a, "index": 0}, {**b, "segment": "S1"}, {**c, "id": "[2]"}], 3)) == {0, 1, 2}
    assert set(f({"0": a, "1": b, "2": c}, 3)) == {0, 1, 2}             # a mapping keyed by segment number
    assert set(f(json.dumps([{**a, "i": 0}, {**b, "i": 1}]), 2)) == {0, 1} and set(f([json.dumps(a), json.dumps(b)], 2)) == {0, 1}
    assert f(None, 3) == {} == f("not json", 3) == f([1, "x"], 2)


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
              test_variation, test_view, test_thumbnail_styles, test_edit_entries, test_value_loop, test_floor, test_pictures,
              test_labels, test_guide):
        t()
        print("ok", t.__name__)
