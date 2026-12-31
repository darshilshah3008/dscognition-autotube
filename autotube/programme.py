"""The weekly programme: which kind of video each channel makes on which day.

Until 4 Dec 2026 both channels made the same news explainer every day. Shorts brought passing viewers who did not
subscribe (33 and 1 subscribers after about 18 days), every upload looked the same, and almost nothing showed the
channel's actual purpose: the opportunities in the field. The programme replaces "one news video a day" with a
few different series a week, each with its own topic list and its own three questions.

Settings (config.yaml or channels/NAME.yaml):

    programme:
      week: {mon: news, tue: off, wed: builders, thu: off, fri: news, sat: off, sun: mauka}
    formats:
      news: {name: "News explainer", source: news}
      builders:
        name: "Bharat ke Builders"
        source: topics          # topics come from the list below, each used once; falls back to the news
        series: builders        # key under youtube.series: the playlist every episode goes into
        angle: "..."            # what the research and the script should cover
        parts: ["...", "...", "..."]   # what the three parts answer in this series
        brief: "..."            # extra guidance for the writer
        topics: ["...", "..."]

A channel with no `programme` behaves exactly as before: a news video every day.
"""
from __future__ import annotations

import zlib
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NEWS = {"name": "News explainer", "source": "news"}


def formats(cfg: dict) -> dict:
    out = {"news": dict(NEWS)}
    for key, f in (cfg.get("formats") or {}).items():
        out[key] = {**(out.get(key) or {}), **(f or {})}
    return out


def today(cfg: dict, now: datetime | None = None, forced: str | None = None) -> tuple[str, dict] | None:
    """(format key, its settings) for today's video, or None when the programme has no video today.
    `forced` (run.py --format) names a format directly and ignores the weekday."""
    fm = formats(cfg)
    if forced:
        if forced not in fm:
            raise SystemExit(f"unknown format '{forced}'; this channel has: {', '.join(fm)}")
        return forced, fm[forced]
    week = (cfg.get("programme") or {}).get("week")
    if not week:
        return "news", fm["news"]
    ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    day = DAYS[ist.weekday()]
    key = str(week.get(day) or "off").strip().lower()
    # programme.dates: a one-day change to the week, keyed by the IST date ("2026-12-06": "off" or a format name).
    # It needs no undoing: the next day the week applies again.
    one_day = {str(k): v for k, v in ((cfg.get("programme") or {}).get("dates") or {}).items()}
    if f"{ist:%Y-%m-%d}" in one_day:
        key = str(one_day[f"{ist:%Y-%m-%d}"] or "off").strip().lower()
    if key in ("off", "none", "false", ""):
        return None
    if key not in fm:      # a typing mistake in the settings must not stop the channel
        return "news", fm["news"]
    return key, fm[key]


def next_topic(fmt: dict, used: list[str], covered) -> str | None:
    """The first topic of a `source: topics` series that has not been made yet. `covered(topic)` is the
    history's fuzzy check for a subject that already has a video."""
    for t in fmt.get("topics") or []:
        if t not in used and not covered(t):
            return t
    return None


def episode(fmt: dict, topic: str, used: list[str], covered) -> dict | None:
    """Where `topic` sits in its series: {"number": n, "next": the following unused topic or None}.
    None when the topic is not from this series' list (a forced topic, or a news day).

    A series only works as a show if each episode points to the next one (6 Dec 2026): a viewer who liked one
    episode has to be told there is another, and what it is about. The number counts the episodes already made
    plus this one; "next" is the topic the following run of this series will take."""
    topics = list(fmt.get("topics") or [])
    if topic not in topics:
        return None
    done = [t for t in topics if t != topic and (t in used or covered(t))]
    nxt = next((t for t in topics if t != topic and t not in used and not covered(t)), None)
    return {"number": len(done) + 1, "next": nxt}


def writer_block(fmt: dict) -> str:
    """Text for the script writer that turns the channel's fixed three-part format into this series' episode.
    The parts keep their numbers, so the on-screen chips, chapters and Shorts work unchanged.
    When `fmt["episode"]` is set (see `episode`), the recap hands the viewer on to the next episode."""
    parts = fmt.get("parts") or []
    if not parts and not fmt.get("brief"):
        return ""
    lines = [f"TODAY'S SERIES: \"{fmt.get('name', 'series')}\". This is NOT a news video. "
             "Keep the segment plan, the part numbers, the word limits and the JSON exactly as described, "
             "but the three parts answer these instead (where this block and the format text disagree, "
             "this block wins):"]
    lines += [f"  Part {i + 1}: {p}" for i, p in enumerate(parts[:3])]
    if fmt.get("brief"):
        lines.append(" ".join(str(fmt["brief"]).split()))
    if fmt.get("guide"):
        lines.append(
            "USE BEFORE NUMBERS. The cold open's first sentence says what the viewer can do or make with this "
            "device, tool or idea, with at most one figure, and the second makes that use concrete (who does it, "
            "where, with what). Part 1 shows one everyday use from the evidence and the rest of the script comes "
            "back to that same use. Speak at most two figures in a segment, three in part 3, and say after each "
            "one what it means for that use ('fast enough to read along with'), without adding any fact the "
            "evidence lacks. Leave the other figures out; the sources are in the description.")
    ep = fmt.get("episode") or {}
    if ep.get("next"):
        subject = str(ep["next"]).split(":")[0].strip()
        lines.append(
            f"THIS IS A SHOW, NOT A ONE-OFF. It is episode {ep.get('number', 1)} of \"{fmt.get('name', 'series')}\". "
            "In the recap, in place of the 'step to watch for' line, say in ONE short sentence that the next "
            f"episode of this series is about {subject}, and say the series by its name. State no date, and "
            "state no fact about that subject: only that it comes next. Keep the call to action after it.")
    if fmt.get("target_words"):
        lines.append(
            f"THIS EPISODE IS A LONGER, DOCUMENTARY-STYLE VIDEO: about {fmt['target_words']} words"
            + (f" in {fmt['segments']} segments" if fmt.get("segments") else "")
            + (f" of {fmt['segment_words']} words each" if fmt.get("segment_words") else "")
            + ". Where the segment plan gives a part 2 segments, give it 3 to 4. The cold open and the recap keep "
            "their word limits. Tell it as a story in the order things happened where the evidence allows: how it "
            "began, the hard problem, what was tried, what worked, where it stands now. Every segment must add "
            "something new (a step in the story, a number, a decision, an obstacle) and end on a line that makes "
            "the next segment wanted. If the evidence cannot fill this length with new facts, write a shorter "
            "script: never repeat a fact and never pad.")
    return "\n".join(lines) + "\n\n"


def length(cfg: dict, fmt: dict | None = None) -> tuple[int, str, str]:
    """(target words, number of segments, words per segment) for today's script. A format may set its own
    `target_words`, `segments` and `segment_words`; otherwise the channel's `video` settings apply."""
    v, f = cfg["video"], fmt or {}
    return (int(f.get("target_words") or v["target_words"]),
            str(f.get("segments") or v.get("segments", "7-8")),
            str(f.get("segment_words") or v.get("segment_words", "55-85")))


# ---------------------------------------------------------------------------------------------------------------
# Day-to-day variation (6 Dec 2026). Every video had the same length to within seconds, the same recap of three
# takeaways and the same closing sentence, word for word. A viewer who watches two videos hears it, and so does
# anything that reads the transcripts. The three-part body stays (it is the channel's format); what frames it varies.
# ---------------------------------------------------------------------------------------------------------------
RECAPS = (
    "",   # as the segment plan says: the answer, three takeaways, the step to watch, the call to action
    "TODAY'S RECAP (this replaces the recap wording in the segment plan; its word limit stays): answer the "
    "title's question in one plain sentence. Then the ONE thing worth remembering a week from now, said the way "
    "you would say it to a friend. Then the step to watch for (or the next episode, if a series block above asks "
    "for it). Then the call to action. Do not list three takeaways today.",
    "TODAY'S RECAP (this replaces the recap wording in the segment plan; its word limit stays): answer the "
    "title's question in one plain sentence. Then two short sentences: what is settled, and what is still open. "
    "Then the step to watch for (or the next episode, if a series block above asks for it). Then the call to "
    "action. Do not list three takeaways today.",
)


def variation(cfg: dict, key: str) -> dict:
    """What changes from one video to the next, chosen from `key` (the date and the topic), so a second draft
    on the same day gets the same choices: {"call_to_action", "target_words", "recap"}.

    `channel.call_to_actions` is a list of closing lines (the single `call_to_action` is used when it is absent);
    `video.target_words_range` is [lowest, highest] script length (`target_words` is used when it is absent)."""
    seed = zlib.crc32(str(key).encode("utf-8"))
    ch, v = cfg["channel"], cfg["video"]
    ctas = [c for c in (ch.get("call_to_actions") or []) if str(c).strip()] or [ch["call_to_action"]]
    rng = v.get("target_words_range")
    words = int(v["target_words"])
    if isinstance(rng, (list, tuple)) and len(rng) == 2 and int(rng[1]) > int(rng[0]):
        lo, hi = int(rng[0]), int(rng[1])
        words = lo + ((seed // 7) % ((hi - lo) // 20 + 1)) * 20
    return {"call_to_action": ctas[seed % len(ctas)], "target_words": words,
            "recap": RECAPS[(seed // 3) % len(RECAPS)]}


def style_block(fmt: dict) -> str:
    """Text for the script writer for today's variation (`fmt["style"]`, set by run.py from `variation`)."""
    recap = ((fmt or {}).get("style") or {}).get("recap") or ""
    return recap + "\n\n" if recap else ""
