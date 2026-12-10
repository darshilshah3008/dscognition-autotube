"""The feedback loop: measure how published videos did, write a dated report, and turn it into a short list
of lessons that the next run's topic choice and script must take into account.

    publish -> measure (this module) -> report + lessons -> next topic and script -> publish ...

Everything it produces is kept in the repository so the channel's history is documented:
  state/metrics.csv          one row per video per day (views, likes, comments, and retention when available)
  state/reports/DATE.md      the day's analysis in plain language
  state/lessons.json         the lessons currently in force (what the next script is told)

It never blocks a video: any failure here is logged and the run continues with the previous lessons.
"""
import csv
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from . import research, youtube
from .common import STATE, prompt

log = logging.getLogger("autotube.analysis")
REPORTS = STATE / "reports"
LESSONS = STATE / "lessons.json"
METRICS = STATE / "metrics.csv"
FIELDS = ["measured", "video_id", "kind", "published", "category", "title", "thumbnail_text", "duration_s",
          "age_days", "views", "views_per_day", "likes", "comments", "avg_view_s", "avg_view_pct", "subs_gained"]


def _iso_seconds(d: str) -> int:
    """PT7M22S -> 442"""
    h = m = s = 0
    num = ""
    for ch in d.replace("PT", ""):
        if ch.isdigit():
            num += ch
        else:
            v = int(num or 0)
            h, m, s = (v, m, s) if ch == "H" else (h, v, s) if ch == "M" else (h, m, v)
            num = ""
    return h * 3600 + m * 60 + s


def _retention(creds, channel_id: str, ids: list[str]) -> dict:
    """Average view duration and percentage per video from the YouTube Analytics API. Needs the
    yt-analytics.readonly permission; returns {} (and says so once) when the login does not have it."""
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        end = datetime.now(timezone.utc).date()
        resp = ya.reports().query(
            ids=f"channel=={channel_id}", startDate=str(end - timedelta(days=90)), endDate=str(end),
            metrics="views,averageViewDuration,averageViewPercentage,subscribersGained",
            dimensions="video", filters="video==" + ",".join(ids[:200]), maxResults=200).execute()
        cols = [c["name"] for c in resp.get("columnHeaders", [])]
        return {r[0]: dict(zip(cols[1:], r[1:])) for r in resp.get("rows", [])}
    except HttpError as e:
        log.info("retention data not available (analytics permission missing or API off): %s", e.resp.status)
    except Exception as e:  # noqa: BLE001
        log.info("retention data not available: %s", e)
    return {}


SOURCE_NAMES = {"SHORTS": "Shorts feed", "SUBSCRIBER": "Browse/home", "YT_OTHER_PAGE": "Other YouTube",
                "RELATED_VIDEO": "Suggested", "YT_SEARCH": "Search", "YT_CHANNEL": "Channel page",
                "EXT_URL": "External", "NO_LINK_OTHER": "Direct/unknown", "NOTIFICATION": "Notifications",
                "PLAYLIST": "Playlists", "END_SCREEN": "End screen", "ANNOTATION": "Cards"}


def _traffic(creds, channel_id: str, ids: list[str]) -> tuple[dict, list]:
    """Where views come from, which the analysis could not see before 29 Nov 2026 (it then missed that the Shorts
    feed had stopped showing new Shorts). Returns ({video_id: {source: views}} for up to 30 recent items,
    [{day, shorts_feed, other}] for the last 21 days). Needs the analytics permission; returns empties without it."""
    per_video, daily = {}, []
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        end = datetime.now(timezone.utc).date()
        for vid in ids[-30:]:
            try:
                resp = ya.reports().query(ids=f"channel=={channel_id}", startDate=str(end - timedelta(days=90)),
                                          endDate=str(end), metrics="views", dimensions="insightTrafficSourceType",
                                          filters=f"video=={vid}").execute()
                per_video[vid] = {SOURCE_NAMES.get(r[0], r[0]): int(r[1]) for r in resp.get("rows", [])}
            except HttpError:
                continue
        resp = ya.reports().query(ids=f"channel=={channel_id}", startDate=str(end - timedelta(days=21)),
                                  endDate=str(end), metrics="views", dimensions="day,insightTrafficSourceType",
                                  sort="day").execute()
        days: dict[str, dict] = {}
        for day, src, views in resp.get("rows", []):
            d = days.setdefault(day, {"day": day, "shorts_feed": 0, "other": 0})
            d["shorts_feed" if src == "SHORTS" else "other"] += int(views)
        daily = list(days.values())
    except HttpError as e:
        log.info("traffic sources not available: %s", e.resp.status)
    except Exception as e:  # noqa: BLE001
        log.info("traffic sources not available: %s", e)
    return per_video, daily


def _external(creds, channel_id: str) -> list:
    """Which outside sites sent viewers in the last 28 days: [{"site", "views", "watch_minutes"}], most views first.
    Added 10 Dec 2026: every video is also posted on Facebook and Instagram, and nothing showed whether those posts
    send anyone to YouTube. Best effort: [] when the analytics permission is missing or the request is refused."""
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        end = datetime.now(timezone.utc).date()
        resp = ya.reports().query(ids=f"channel=={channel_id}", startDate=str(end - timedelta(days=28)),
                                  endDate=str(end), metrics="views,estimatedMinutesWatched",
                                  dimensions="insightTrafficSourceDetail",
                                  filters="insightTrafficSourceType==EXT_URL", sort="-views",
                                  maxResults=15).execute()
        return [{"site": str(r[0]), "views": int(r[1]), "watch_minutes": int(r[2])} for r in resp.get("rows", [])]
    except Exception as e:  # noqa: BLE001
        log.info("external traffic sources not available: %s", str(e)[:120])
    return []


def _impressions(creds, channel_id: str, ids: list[str]) -> dict:
    """Thumbnail impressions and click-through rate per video, so the analysis can tell a weak title or thumbnail
    (shown but not clicked) from a weak topic (not shown). Best effort: these metrics are newer in the Analytics
    API and not offered to every project; returns {} when the request is refused, and nothing else changes."""
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        end = datetime.now(timezone.utc).date()
        resp = ya.reports().query(
            ids=f"channel=={channel_id}", startDate=str(end - timedelta(days=90)), endDate=str(end),
            metrics="videoThumbnailImpressions,videoThumbnailImpressionsClickRate",
            dimensions="video", filters="video==" + ",".join(ids[:200]), maxResults=200).execute()
        return {r[0]: {"impressions": r[1], "ctr_pct": r[2]} for r in resp.get("rows", [])}
    except Exception as e:  # noqa: BLE001
        log.info("impressions and click-through rate not available: %s", str(e)[:120])
    return {}


def collect(hist: dict) -> dict:
    """Current numbers for every video the pipeline has published, plus viewers' comments."""
    yt = youtube.service()
    me = yt.channels().list(part="id,statistics", mine=True).execute()["items"][0]
    entries = []
    for v in hist.get("videos", [])[-40:]:
        for key, vid in (v.get("youtube") or {}).items():
            if isinstance(vid, str):
                entries.append((v, key, vid))
    ids = [vid for _, _, vid in entries]
    stats = {}
    for i in range(0, len(ids), 50):
        resp = yt.videos().list(part="statistics,contentDetails,snippet", id=",".join(ids[i:i + 50])).execute()
        stats.update({it["id"]: it for it in resp.get("items", [])})
    ret = _retention(youtube.credentials(), me["id"], ids) if ids else {}
    sources, daily_sources = _traffic(youtube.credentials(), me["id"], ids) if ids else ({}, [])
    shown = _impressions(youtube.credentials(), me["id"], ids) if ids else {}
    external = _external(youtube.credentials(), me["id"]) if ids else []
    now = datetime.now(timezone.utc)
    rows = []
    for v, key, vid in entries:
        it = stats.get(vid)
        if not it:
            continue
        pub = datetime.fromisoformat(it["snippet"]["publishedAt"].replace("Z", "+00:00"))
        age = max(0.04, (now - pub).total_seconds() / 86400)
        views = int(it["statistics"].get("viewCount", 0))
        r = ret.get(vid, {})
        rows.append({
            "measured": now.strftime("%Y-%m-%d"), "video_id": vid, "kind": "short" if "_short" in key else "video",
            "published": pub.strftime("%Y-%m-%d %H:%M"), "category": v.get("category") or "",
            "title": it["snippet"]["title"], "thumbnail_text": v.get("thumbnail_text") or "",
            "duration_s": _iso_seconds(it["contentDetails"].get("duration", "PT0S")), "age_days": round(age, 2),
            "views": views, "views_per_day": round(views / max(age, 1.0), 1),
            "likes": int(it["statistics"].get("likeCount", 0)), "comments": int(it["statistics"].get("commentCount", 0)),
            "avg_view_s": r.get("averageViewDuration", ""), "avg_view_pct": r.get("averageViewPercentage", ""),
            "subs_gained": r.get("subscribersGained", ""), "topic": v.get("topic", ""), "hook": v.get("hook", ""),
            "sources": sources.get(vid, {}), "format": v.get("format") or "news",
            "value_score": v.get("value_score") or "", **shown.get(vid, {})})
    comments = []
    for row in [r for r in rows if r["comments"]][-8:]:
        try:
            resp = yt.commentThreads().list(part="snippet", videoId=row["video_id"], maxResults=20,
                                            order="relevance", textFormat="plainText").execute()
            for it in resp.get("items", []):
                sn = it["snippet"]["topLevelComment"]["snippet"]
                if sn.get("authorChannelId", {}).get("value") != me["id"]:      # skip the channel's own comments
                    comments.append({"video": row["title"][:60], "text": sn["textDisplay"][:300],
                                     "likes": sn.get("likeCount", 0)})
        except HttpError:
            pass
    return {"date": now.strftime("%Y-%m-%d"), "subscribers": int(me["statistics"].get("subscriberCount", 0)),
            "channel_views": int(me["statistics"].get("viewCount", 0)), "videos": rows, "comments": comments[:40],
            "has_retention": bool(ret), "daily_sources": daily_sources, "shorts_feed_alert": feed_alert(rows),
            "external_sources": external}


def feed_alert(rows: list[dict]) -> str:
    """A plain warning when the Shorts feed has stopped showing the channel's new Shorts: the 5 newest Shorts that
    are at least a day old all have under 20 views, while an older one reached 100+. This is what happened from
    24 Nov 2026, and the analysis, which had no traffic data, called it "cause unknown" for five days."""
    shorts = sorted((r for r in rows if r["kind"] == "short" and r["age_days"] >= 1), key=lambda r: r["age_days"])
    recent, older = shorts[:5], shorts[5:]
    older_best = max([r["views"] for r in older] or [0])
    if len(recent) == 5 and older_best >= 100 and all(r["views"] < 20 for r in recent):
        return (f"SHORTS FEED STOPPED: the {len(recent)} newest Shorts (1 day old or more) have "
                f"{', '.join(str(r['views']) for r in recent)} views, while an older Short reached {older_best}. "
                "The feed is not testing new Shorts; check the traffic sources in YouTube Studio.")
    return ""


def _save_metrics(data: dict) -> None:
    new = not METRICS.exists()
    with open(METRICS, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(data["videos"])


def previous_lessons() -> dict:
    try:
        return json.loads(LESSONS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"lessons": []}


SYS = ("You are the analyst for a small Hindi YouTube channel about India's defence and space programmes. You "
       "read the channel's own numbers and write a short, honest daily review that the script writer will follow. "
       "You are strict about evidence: small numbers are noise. With fewer than 300 total views across the videos, "
       "or fewer than 8 videos, no comparison between videos is reliable; say so plainly, give every lesson "
       "confidence 'low', and prefer 'keep the format steady and collect data' over changes. Never recommend "
       "anything that would weaken accuracy, sourcing or attribution, and never recommend clickbait that the "
       "facts do not support.")


def analyse(cfg: dict, data: dict, prev: dict) -> dict:
    user = (
        "TODAY'S MEASUREMENTS (JSON):\n" + json.dumps(data, ensure_ascii=False) +
        "\n\nLESSONS CURRENTLY IN FORCE (from the previous report):\n" + json.dumps(prev.get("lessons", []), ensure_ascii=False) +
        "\n\nNotes on the data: 'video' rows are the long videos and 'short' rows their Shorts. avg_view_s / "
        "avg_view_pct / subs_gained are empty when the channel's login lacks the analytics permission; do not "
        "guess them. views_per_day for a video younger than a day is not comparable with older ones. The "
        "'comments' list holds viewers' comments only: the channel's own automatic first comment is counted in "
        "a video's comment number but left out of the list, so a comment with no text here is the channel's "
        "own. thumbnail_text and hook are empty for videos published before 18 Nov 2026.\n"
        "'sources' on each row is that item's views by traffic source (Shorts feed, Browse/home, Suggested, "
        "Search...); 'daily_sources' is the channel's daily views from the Shorts feed against everything else. "
        "Both are empty when the analytics permission is missing. Use them to say WHERE views were gained or "
        "lost: a Short with few views and no Shorts-feed views was not shown by the feed, which is a distribution "
        "problem, not a script problem.\n"
        "'external_sources' is the channel's views in the last 28 days that came from outside YouTube, by site "
        "(facebook.com, instagram.com, Google Search, WhatsApp...). Every video is also posted on the channel's "
        "Facebook Page and Instagram as a Reel that points to YouTube, so this is the only measure of whether "
        "those posts bring viewers. In one observation say how many views Facebook and Instagram sent; if it is "
        "close to nothing, say so plainly and do not recommend more posting there. An empty list means the data "
        "was not available, not that there were no such views.\n"
        "WHAT COUNTS AS SUCCESS (from 4 Dec 2026). The channel's purpose is that viewers understand the subject "
        "and that some of them act on it, so judge in this order: (1) subs_gained per long video, (2) avg_view_pct "
        "of long videos, (3) viewer comments that ask a question or tell their own story, (4) long-video views from "
        "Browse/home, Suggested and Search, and only then (5) Short views. A Short with many views whose long video "
        "gained no subscribers is reach without value: say so. 'format' on each row is the series the video belongs "
        "to ('news' for all videos before 4 Dec 2026); when two or more formats each have 3 or more long videos, "
        "compare them on (1)-(3) in one observation and say which is ahead and how sure that is. 'value_score' is "
        "the 1-5 score an independent reviewer gave the script before publishing; once 8 or more videos have one, "
        "say whether higher scores went with better retention or subscribers, because if they do not, the "
        "reviewer's questions need changing. 'impressions' and 'ctr_pct' (when present) are how often the "
        "thumbnail was shown and how often it was clicked: many impressions with a low click rate points at the "
        "title or thumbnail, few impressions at the topic or the channel's standing. The channel publishes on "
        "some weekdays only, so a day without a new video is planned, not a fault.\n"
        "If 'shorts_feed_alert' is not empty, the summary must open with it, and at least one lesson must address "
        "it with a concrete change (fewer and more distinct Shorts, a different first sentence, a different "
        "subject), never 'keep the format steady'. Once the channel is past 300 views and 8 videos, 'the cause is "
        "unknown, keep steady' is acceptable only if the traffic data really cannot locate the change.\n\n"
        "Return JSON:\n"
        '{"summary": "3-5 plain sentences: what happened since yesterday and what it means",\n'
        ' "yesterday": "one or two sentences on the most recent video and Short specifically",\n'
        ' "observations": ["up to 5 specific observations, each naming the numbers it rests on"],\n'
        ' "lessons": [{"applies_to": "topic | title | thumbnail | hook | script | short | format",\n'
        '              "lesson": "one concrete instruction the next video should follow",\n'
        '              "evidence": "the numbers or comments behind it",\n'
        '              "confidence": "low | medium | high",\n'
        '              "status": "new | kept | changed"}],\n'
        ' "dropped": ["lessons from the previous list that the data no longer supports, with the reason"],\n'
        ' "experiment": "ONE small thing to try in the next video so that tomorrow\'s numbers can teach something, '
        'or null",\n'
        ' "data_gaps": ["what cannot be judged yet and what would make it possible"]}\n'
        "At most 6 lessons. Keep a previous lesson unless the data contradicts it. Viewer comments that ask a "
        "question or point out an error deserve a lesson or an observation.")
    return research.ask_json(cfg["models"]["writer"], prompt(cfg, "analyst_sys", SYS), user, 8000,
                             need=("summary", "lessons"))


def _markdown(data: dict, rep: dict) -> str:
    L = [f"# Daily analysis: {data['date']}", "",
         f"Subscribers: {data['subscribers']} | Channel views: {data['channel_views']} | "
         f"Retention data: {'yes' if data['has_retention'] else 'not available (analytics permission missing)'}", ""]
    if data.get("shorts_feed_alert"):
        L += [f"> ⚠️ {data['shorts_feed_alert']}", ""]
    L += ["## Summary", rep.get("summary", ""), "", "## Yesterday's video", rep.get("yesterday", ""), ""]
    if data.get("daily_sources"):
        L += ["## Daily views by source", "", "| Day | Shorts feed | Everything else |", "|---|---|---|"]
        L += [f"| {d['day']} | {d['shorts_feed']} | {d['other']} |" for d in data["daily_sources"][-14:]] + [""]
    if data.get("external_sources"):
        L += ["## Views from outside YouTube (last 28 days)", "", "| Site | Views | Minutes watched |", "|---|---|---|"]
        L += [f"| {str(x['site'])[:60].replace('|', '/')} | {x['views']} | {x['watch_minutes']} |"
              for x in data["external_sources"]] + [""]
    L += [
         "## Numbers", "", "| Published | Type | Category | Title | Views | /day | Likes | Comments | Avg view |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in data["videos"]:
        avg = f"{r['avg_view_s']}s ({r['avg_view_pct']}%)" if r["avg_view_s"] != "" else "n/a"
        L.append(f"| {r['published']} | {r['kind']} | {r['category']} | {r['title'][:60].replace('|', '/')} | "
                 f"{r['views']} | {r['views_per_day']} | {r['likes']} | {r['comments']} | {avg} |")
    L += ["", "## Observations"] + [f"- {o}" for o in rep.get("observations", [])]
    L += ["", "## Lessons passed to the next video", ""]
    for x in rep.get("lessons", []):
        L.append(f"- **[{x.get('applies_to')}, {x.get('confidence')} confidence, {x.get('status')}]** "
                 f"{x.get('lesson')}  \n  Evidence: {x.get('evidence')}")
    if rep.get("dropped"):
        L += ["", "## Lessons dropped"] + [f"- {d}" for d in rep["dropped"]]
    L += ["", "## Experiment for the next video", str(rep.get("experiment") or "None today.")]
    L += ["", "## What cannot be judged yet"] + [f"- {g}" for g in rep.get("data_gaps", [])]
    if data["comments"]:
        L += ["", "## Viewer comments read"] + [f"- ({c['video']}) {c['text']}" for c in data["comments"][:15]]
    return "\n".join(L) + "\n"


def run(cfg: dict, hist: dict) -> dict:
    """Measure, report, and return the lessons for today's video. Falls back to yesterday's lessons."""
    prev = previous_lessons()
    try:
        data = collect(hist)
        if not data["videos"]:
            return prev
        rep = analyse(cfg, data, prev)
        REPORTS.mkdir(parents=True, exist_ok=True)
        (REPORTS / f"{data['date']}.md").write_text(_markdown(data, rep), encoding="utf-8")
        _save_metrics(data)
        out = {"date": data["date"], "lessons": rep.get("lessons", [])[:6], "experiment": rep.get("experiment"),
               "summary": rep.get("summary", "")}
        LESSONS.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info("analysis report written: %d lessons, experiment: %s", len(out["lessons"]), out["experiment"])
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("analysis skipped, using previous lessons: %s", e)
        return prev


def as_prompt(lessons: dict, only: tuple[str, ...] | None = None) -> str:
    """The lessons as text for a prompt; `only` filters by what they apply to."""
    items = [x for x in lessons.get("lessons", []) if not only or x.get("applies_to") in only]
    if not items and not lessons.get("experiment"):
        return ""
    lines = [f"- ({x.get('applies_to')}, {x.get('confidence')} confidence) {x.get('lesson')}" for x in items]
    if lessons.get("experiment") and not only:
        lines.append(f"- EXPERIMENT FOR THIS VIDEO: {lessons['experiment']}")
    return "\n".join(lines)
