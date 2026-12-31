#!/usr/bin/env python3
"""DS Cognition Hub — daily automated, fact-checked video pipeline.

  python run.py                      # full run: research -> verify -> render EN+HI -> upload
  python run.py --dry-run            # everything except the upload
  python run.py --topic "Gaganyaan"  # force a topic (researched via web search)
  python run.py --offline tests/sample_script.json --dry-run --fake-tts   # render test, no network/APIs
  python run.py --channel edge       # a second channel: settings in channels/edge.yaml, records in state/edge/
"""
from __future__ import annotations

import argparse
import atexit
import csv
import os
import json
import re
import sys
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rapidfuzz import fuzz

if "--channel" in sys.argv[:-1]:   # before autotube is imported: the channel decides the settings file and state folder
    os.environ["AUTOTUBE_CHANNEL"] = sys.argv[sys.argv.index("--channel") + 1]

from autotube import alert, analysis, dub, person, programme, render, research, sources, tts, visuals  # noqa: E402
from autotube.common import OUT, STATE, domain, is_official, load_config, log, setup_logging  # noqa: E402

CLIPS: list[list[dict]] = []   # real footage per segment, filled in main() (empty = stills only)

LABELS = {
    "en": {"ch": "Chapters", "src": "Sources", "img": "Image credits",
           "about": ("About this video: narrated with an AI voice. The script was researched from the sources listed "
                     "above and every sentence was automatically checked against them before publishing. "
                     "Spot an error? Comment below and we will pin a correction.")},
    "hi": {"ch": "Chapters", "src": "Sources", "img": "Image credits",
           "about": ("इस वीडियो के बारे में: आवाज़ AI से बनाई गई है। Script ऊपर दिए गए sources से तैयार की गई है और "
                     "publish करने से पहले हर लाइन को इन sources से automatically check किया गया है। "
                     "कोई गलती दिखे तो comment करें, हम correction pin करेंगे।")},
}


def mmss(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def hashtag_line(cfg, script: dict, short: bool = False) -> str:
    """Hashtags for a description: the video's own (written by the model), then the channel's standing ones
    from youtube.hashtags (youtube.shorts_hashtags too on a Short). YouTube shows the first three above the
    title, and ignores every hashtag on a video that has more than 15, so the list is kept short."""
    y = cfg.get("youtube") or {}
    if not (y.get("hashtags") or y.get("shorts_hashtags")):   # channel without hashtag settings: as before
        return "#Shorts" if short else " ".join(f"#{t.replace(' ', '')}" for t in
                                                 sorted(script.get("tags", []), key=lambda t: " " in t)[:3])
    own = script.get("hashtags") or sorted(script.get("tags", []), key=lambda t: " " in t)[:3]
    pool = (["Shorts"] if short else []) + list(own)[:4] + list(y.get("shorts_hashtags") or [] if short else []) \
        + list(y.get("hashtags") or [])
    seen, out = set(), []
    for t in pool:
        h = re.sub(r"[^\w]", "", "".join(w[:1].upper() + w[1:] for w in str(t).lstrip("#").split()))
        if h and not h.isdigit() and h.lower() not in seen:
            seen.add(h.lower())
            out.append("#" + h)
    return " ".join(out[:int(y.get("max_hashtags", 8))])


def short_tags(cfg, tags: list[str]) -> list[str]:
    """A Short's search tags: the video's own, then the channel's popular Shorts tags (youtube.shorts_tags)."""
    # after the video's 8 most specific tags, so the 500-character limit cuts the long tail, not these
    tags = list(tags or [])
    return tags[:8] + list((cfg.get("youtube") or {}).get("shorts_tags") or []) + tags[8:]


def build_description(lang: str, script: dict, chapters: list[tuple[float, str]], evidence: list[dict],
                      images: list[list[dict]], footer: str = "", hashtags: str | None = None) -> str:
    L = LABELS[lang]
    used_ids = {x for s in script["segments"] for x in s.get("evidence", [])}
    seen, src_lines = set(), []
    for e in evidence:
        if e["id"] not in used_ids:
            continue
        for u, t in zip(e["urls"], e["titles"]):
            if u and u not in seen:
                seen.add(u)
                src_lines.append(f"• {(t[:48].strip() or domain(u))} — {u}")
    credits = []
    seen_pages = set()
    for im in (g for seg_media in list(images) + [c[:1] for c in CLIPS] for g in seg_media):
        if im["page"] not in seen_pages:
            seen_pages.add(im["page"])
            credits.append(f"{im['credit']} — {im['page']}")
    tags = sorted(script.get("tags", []), key=lambda t: " " in t)[:3]
    head = [script["description_intro"], "", f"⏱ {L['ch']}", *[f"{mmss(t)} {h}" for t, h in chapters], ""]
    tail = []
    if credits:
        tail += [f"🖼 {L['img']}", *credits[:30], ""]
    if any("DVIDS" in c for c in credits):
        tail += ["The appearance of U.S. Department of Defense (DoD) visual information does not imply or "
                 "constitute DoD endorsement.", ""]
    tail += [f"ℹ️ {L['about']}", ""]
    if footer:
        tail += ["──────────", footer.strip(), ""]
    tail += [hashtags if hashtags is not None else " ".join(f"#{t.replace(' ', '')}" for t in tags)]
    # YouTube caps descriptions at 5000 characters. Credits and the disclosure always stay;
    # sources fill the space that is left, official sources first.
    budget = 4850 - len("\n".join(head + tail)) - len(L["src"]) - 4
    src_lines.sort(key=lambda l: not is_official(l.rsplit(" — ", 1)[-1]))
    kept = []
    for l in src_lines:
        if len(l) + 1 <= budget:
            kept.append(l)
            budget -= len(l) + 1
    return "\n".join(head + [f"📚 {L['src']}", *kept, ""] + tail)


def thumbnail_photo(script: dict, images: list[list[dict]]) -> dict | None:
    """The photo for the thumbnail: the first one whose title or description names the thumbnail's subject
    (a Pony.ai car for 'PONY AI 2,768?', not a generic robotaxi), else the first photo of the video."""
    flat = [g for seg_imgs in images for g in seg_imgs]
    want = research._stems(script.get("thumbnail_text") or "") | research._stems(script.get("title") or "")
    for words in (research._stems(script.get("thumbnail_text") or ""), want):
        for g in flat:
            if words & research._stems(f"{g.get('title', '')} {g.get('desc', '')}"):
                return g
    return flat[0] if flat else None


SHORT_TITLES: dict[str, str] = {}   # Short file -> its own title (known name + number), written with the loop


def short_title(meta: dict) -> str:
    """The lead Short's title: its own (written with its voice-over), so the Short and the full video released at
    the same minute are not two uploads with one title. Falls back to the video's title."""
    own = (meta.get("short_title") or "").strip()
    if not own or own.casefold() == (meta.get("title") or "").strip().casefold():
        own = meta["title"]
    return own[:90] + " #Shorts"


def short_more(cfg, lang: str) -> str:
    """The two lines at the bottom of every Short: where the full video is, and why to subscribe.
    10 Dec 2026: the second line used to promise a video every day at 6:30 pm, which stopped being true when the
    weekly programme began (4 Dec). It now says what the channel is, from video.short_subscribe_line."""
    first = "पूरा वीडियो चैनल पर देखें" if lang == "hi" else "Full video on the channel"
    line = cfg["video"].get("short_subscribe_line")
    if isinstance(line, dict):          # one line per language code: {hi: "...", en: "..."}
        line = line.get(lang)
    second = line or ("Subscribe करें · Defence और Space, हिंदी में" if lang == "hi" else "Subscribe for more")
    return f"{first}\n{second}"


def make_short(cfg, lang_cfg, seg, imgs, mp3, dur, cues, hook, more, wd: Path, name: str, clips, fake_tts,
               host: Path | None = None):
    """A Short that loops: its own 20-35 second voice-over, written from this segment only, whose last sentence
    runs back into its first, with almost no silence at the end. If anything in that fails, or the segment is
    already the right length and the loop cannot be made, the segment's own audio is used as before (12-58 s)."""
    lang = lang_cfg["code"]
    lo, hi = (cfg["video"].get("short_seconds") or [20, 35])
    shot_len = float(cfg["video"].get("short_shot_len", 4.0))   # seconds per picture; shorter = faster cuts
    fill = bool(cfg["video"].get("short_fill", False))          # media covers the whole vertical frame
    if cfg["video"].get("short_loop", True):
        try:
            text = research.loop_short(cfg, seg["narration"], lang, (lo, hi))
            lmp3 = wd / f"{name}_loop.mp3"
            ldur, lcues = tts.speak(text, lang_cfg["voice"], lang_cfg.get("rate", "+0%"), lmp3, fake=fake_tts,
                                    pitch=lang_cfg.get("pitch", "+0Hz"))
            if lo - 4 <= ldur <= hi + 6:
                out = render.short({**seg, "narration": text}, imgs, lmp3, ldur,
                                   [c for cue in lcues for c in tts.split_cue(cue)], hook, cfg["channel"]["name"],
                                   more, wd, name=name, shot_len=shot_len, clips=clips, tail=0.1, fill=fill,
                                   host=host)
                log.info("[%s] looping %s rendered (%.0fs): %s ... %s", lang, name, ldur, text[:50], text[-40:])
                SHORT_TITLES[str(out)] = getattr(text, "title", "")
                return out
            log.warning("[%s] loop voice-over for %s is %.0fs, outside %s-%ss: using the segment", lang, name,
                        ldur, lo, hi)
        except Exception as e:  # noqa: BLE001  a loop that fails must never cost the day its Short
            log.warning("[%s] loop for %s failed, using the segment: %s", lang, name, e)
    if not 12 <= dur <= 58:
        raise ValueError(f"segment is {dur:.0f}s, outside the 12-58 s a Short allows")
    out = render.short(seg, imgs, mp3, dur, cues, hook, cfg["channel"]["name"], more, wd, name=name,
                       shot_len=shot_len, clips=clips, fill=fill, host=host)
    log.info("[%s] %s rendered from the segment (%.0fs)", lang, name, dur)
    return out


def produce(cfg, lang_cfg, script, evidence, images, workdir: Path, fake_tts: bool, script_en: dict | None = None):
    lang = lang_cfg["code"]
    wd = workdir / lang
    wd.mkdir(parents=True, exist_ok=True)
    parts, chapters, all_cues, t = [], [], [], 0.0
    short, timeline, extra_shorts, seen_parts = None, [], [], set()
    max_shorts = int(cfg["video"].get("shorts_per_video", 3)) if cfg["video"].get("shorts", True) else 0
    # Presenter welcome: one clip per outfit in assets/presenter/, rotated daily. It plays AFTER the cold-open
    # segment, never before it: the first 30 seconds must deliver what the title and thumbnail promised.
    clips = render.presenter_clips() if cfg["video"].get("presenter_intro", True) else []
    if cfg["video"].get("presenter_clips"):      # each channel names its own clips: the folder is shared, the language is not
        clips = [c for c in clips if c.name in cfg["video"]["presenter_clips"]]
    presenter = clips[datetime.now(timezone.utc).toordinal() % len(clips)] if clips else None
    # the presenter's face opens every Short (video.short_host): the photo whose expression fits the story's emotion
    host = None
    if cfg["video"].get("short_host", True) and cfg["video"].get("presenter_thumbnail", True):
        emo = script.get("thumbnail_emotion") or render.guess_emotion(script.get("thumbnail_text") or "")
        host = render.pick_cutout(render.presenter_cutouts(), emo, datetime.now(timezone.utc).toordinal())
        log.info("[%s] Short opens with presenter photo %s (%s)", lang, host.name if host else None, emo)
    part_word = cfg["channel"].get("part_word") or ("सवाल" if lang == "hi" else "Question")
    n_parts = max([int(s.get("part") or 0) for s in script["segments"]] + [0])
    for i, seg in enumerate(script["segments"]):
        mp3 = wd / f"seg_{i:02d}.mp3"
        dur, cues = tts.speak(seg["narration"], lang_cfg["voice"], lang_cfg.get("rate", "+0%"), mp3, fake=fake_tts,
                               pitch=lang_cfg.get("pitch", "+0Hz"))
        small = [c for cue in cues for c in tts.split_cue(cue)]
        heading = script["title"] if i == 0 else seg["heading"]
        log.info("[%s] rendering segment %d/%d (%.0fs)", lang, i + 1, len(script["segments"]), dur)
        pn = int(seg.get("part") or 0)
        chip = (pn, n_parts, part_word) if pn and n_parts >= 2 else None
        parts.append(render.render_segment(i, {**seg, "heading": heading, "part_chip": chip}, images[i], mp3, dur,
                                           small if cfg["video"]["burn_captions"] else None,
                                           cfg["channel"]["name"], wd, title_mode=(i == 0),
                                           clips=CLIPS[i] if i < len(CLIPS) else None))
        # the first chapter carries the hook's own heading: "Intro" told viewers the first half minute could be skipped
        chapters.append((t, seg["heading"] or "Intro"))
        all_cues += [{**c, "start": c["start"] + t, "end": c["end"] + t} for c in small]
        timeline.append(("seg", i, t, dur + 0.25))
        t += dur + 0.25
        if i == 0 and (cfg["video"].get("shorts", True) or cfg["video"].get("reel")):
            try:  # vertical Short / Reel from the cold open; made here because the segment audio is deleted later
                more = short_more(cfg, lang)
                short = make_short(cfg, lang_cfg, seg, images[0], mp3, dur, small, script["thumbnail_text"], more,
                                   wd, "short", CLIPS[0] if CLIPS else None, fake_tts, host=host)
            except Exception as e:
                log.warning("[%s] short skipped: %s", lang, e)
        # one more Short per question (the first segment of each part), until shorts_per_video is reached
        if i > 0 and pn and pn not in seen_parts:
            seen_parts.add(pn)
            if 1 + len(extra_shorts) < max_shorts and 12 <= dur <= 90:
                try:
                    more = short_more(cfg, lang)
                    sp = make_short(cfg, lang_cfg, seg, images[i], mp3, dur, small, seg["heading"], more, wd,
                                    f"short_q{pn}", CLIPS[i] if i < len(CLIPS) else None, fake_tts, host=host)
                    extra_shorts.append({"path": str(sp), "heading": seg["heading"], "part": pn,
                                         "title": SHORT_TITLES.get(str(sp), "")})
                except Exception as e:
                    log.warning("[%s] short for question %d skipped: %s", lang, pn, e)
        if i == 0 and presenter:
            try:
                intro, intro_dur = render.presenter_intro(presenter, cfg["channel"]["name"], wd)
                parts.append(intro)
                timeline.append(("clip", intro, t, intro_dur))
                t += intro_dur
                log.info("[%s] presenter welcome after the hook: %s (%.1fs)", lang, presenter.name, intro_dur)
            except Exception as e:  # a bad clip must never block the daily video
                log.warning("[%s] presenter clip skipped (%s): %s", lang, presenter.name, e)
                presenter = None
    video = render.concat(parts, wd / f"video_{lang}.mp4", cfg["video"].get("music_file"), cfg["video"]["music_volume_db"])
    full_srt = wd / f"captions_{lang}.srt"
    tts.write_srt(all_cues, full_srt)
    first_img = thumbnail_photo(script, images)
    cuts = render.presenter_cutouts() if cfg["video"].get("presenter_thumbnail", True) else []
    # same rotation as the intro clip, so 01_suit.png goes with 01_suit.mp4
    day = datetime.now(timezone.utc).toordinal()
    # the thumbnail follows the feeling of its words (alarm, doubt, pride, rivalry, curiosity): colour grade, key-word
    # colour, a graphic, and a presenter photo whose expression fits; the layout still rotates by day
    emotion = None
    if cfg["video"].get("thumbnail_emotion", True):
        emotion = script.get("thumbnail_emotion") or render.guess_emotion(script["thumbnail_text"], script["title"])
    cut = render.pick_cutout(cuts, emotion, day) if emotion else (cuts[day % len(cuts)] if cuts else None)
    who = script.get("thumb_person") or (script_en or {}).get("thumb_person")
    inset = bool(who and Path(who["card"]).exists())
    if inset:                                # one face per thumbnail: the named person's card takes the presenter's
        cut = Path(who["card"])              # place, whole inside the frame, upright and never mirrored
    thumb = render.thumbnail(script["thumbnail_text"], first_img, cfg["channel"]["name"], wd / f"thumb_{lang}.jpg",
                             presenter=cut, variant=(day + day // max(1, len(cuts))) % 6, inset=inset,
                             tricolour=cfg["video"].get("thumbnail_tricolour", True),
                             presenter_scale=cfg["video"].get("thumbnail_presenter_scale", 1.0), emotion=emotion,
                             # where the words sit follows the words themselves, so it differs from video to video
                             style=zlib.crc32(str(script["thumbnail_text"]).encode("utf-8")) % 6)
    log.info("[%s] thumbnail emotion: %s, presenter photo: %s%s", lang, emotion, cut.name if cut else None,
             f" (named person: {who['name']})" if inset else "")
    meta = {"title": script["title"], "tags": script.get("tags", []), "category": script.get("category"),
            "comment": script.get("comment_question"),
            "description": build_description(lang, script, chapters, evidence, images,
                                                 cfg["channel"].get("description_footer", ""),
                                                 hashtag_line(cfg, script) if (cfg.get("youtube") or {}).get("hashtags")
                                                 else None),
            "duration_s": round(t, 1), "presenter": presenter.name if presenter else None}
    meta["short"] = str(short) if short else None
    # the lead Short's own title (subject + number, written with its loop voice-over); "" when the loop was not used
    meta["short_title"] = SHORT_TITLES.get(str(short), "") if short else ""
    meta["shorts_extra"] = extra_shorts
    meta["chapter_times"] = [c[0] for c in chapters]
    # English audio track + English subtitles for the same video (attached as a second language on YouTube)
    if script_en and lang != "en" and (cfg.get("english_dub") or {}).get("enabled") \
            and len(script_en["segments"]) == len(script["segments"]):
        try:
            # use each part's real length so the English track cannot drift from the picture
            real, pos = [], 0.0
            for (kind, ref, _s, _l), part in zip(timeline, parts):
                length = render.probe_duration(part)
                real.append((kind, ref, pos, length))
                pos += length
            audio_en, srt_en = dub.build(cfg, script_en, real, wd, fake_tts)
            meta["audio_en"], meta["srt_en"] = str(audio_en), str(srt_en)
            log.info("[%s] english audio track built (%s)", lang, mmss(pos))
        except Exception as e:
            log.warning("[%s] english audio track skipped: %s", lang, e)
    if presenter:
        note = {"hi": "\nWelcome: channel के founder का AI avatar और उनकी cloned आवाज़ (HeyGen से, उनकी permission से)। "
                      "Narration AI voice में है।",
                "en": "\nWelcome: the channel founder's AI avatar and cloned voice, made with HeyGen with his consent. "
                      "The narration uses an AI voice."}
        meta["description"] = (meta["description"] + note.get(lang, note["en"]))[:4990]
    (wd / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    for pat in ("seg_*.mp4", "seg_*.ffconcat", "seg_*.mp3", "presenter_bar.png"):
        for p in wd.glob(pat):
            p.unlink()
    log.info("[%s] %s (%s)", lang, meta["title"], mmss(t))
    return video, thumb, full_srt, meta


IST = timezone(timedelta(hours=5, minutes=30))


def release_time(cfg: dict, now: datetime | None = None) -> datetime | None:
    """Today's fixed release time (youtube.publish_at_ist, e.g. "18:30") in UTC, if this run is early enough to
    wait for it. None means publish now: no fixed time is set, it is less than 3 minutes away or already past,
    or it is further away than youtube.max_wait_minutes (a run started by hand at another time of day)."""
    at = str((cfg.get("youtube") or {}).get("publish_at_ist") or "").strip()
    if not at:
        return None
    now = now or datetime.now(timezone.utc)
    hh, mm = (int(x) for x in at.split(":"))
    target = now.astimezone(IST).replace(hour=hh, minute=mm, second=0, microsecond=0).astimezone(timezone.utc)
    lead = (target - now).total_seconds()
    if lead < 180 or lead > float(cfg["youtube"].get("max_wait_minutes", 110)) * 60:
        return None
    return target


def wait_for_release(cfg: dict, target: datetime | None, vid: str) -> None:
    """Hold the Facebook and Instagram posts until the scheduled YouTube video is actually public, so their links
    never point at a private video."""
    if not target:
        return
    import time as _time
    left = (target - datetime.now(timezone.utc)).total_seconds()
    if left > 0:
        log.info("waiting %.0f minutes for the %s IST release before posting on Facebook and Instagram",
                 left / 60, target.astimezone(IST).strftime("%H:%M"))
        _time.sleep(left + 20)
    from autotube import youtube
    if youtube.wait_public(vid):
        log.info("video %s is public; posting on Facebook and Instagram", vid)
    else:
        log.warning("video %s is still not public 15 minutes after the release time; posting anyway", vid)


def write_kit(cfg: dict, workdir: Path, stamp: str, lang: str, link: str, short_id: str | None, post: str, cap: str,
              tags: str, sc: dict, script_en: dict, meta: dict, drafts: dict | None = None) -> None:
    """The day's ready-to-use pack: post texts, the scripts as plain text, the Short and the English audio.
    Goes into the run's "daily-kit" artifact; the texts are also saved in state/posts/ so they can be read
    on GitHub without downloading anything."""
    import shutil
    kit = workdir / "kit"
    kit.mkdir(parents=True, exist_ok=True)
    short_link = f"https://youtube.com/shorts/{short_id}" if short_id else "(no Short today)"
    x_text = (script_en.get("social_caption") or script_en["title"]).strip()
    ch = cfg["channel"]
    x_post = (f"{ch.get('post_prefix', '🇮🇳 ')}{x_text}\n\n"
              f"{ch.get('post_language_note', 'Video (Hindi, English subtitles) 👇')}\n{link}\n\n"
              f"{' '.join(tags.split()[:3])}")
    reel = f"{cap}\n\n--- then add this as the FIRST COMMENT on the Reel ---\nFull video here 👉 {link}"

    def text(script: dict) -> str:
        out = [script["title"], ""]
        for i, seg in enumerate(script["segments"]):
            out += [f"[{i + 1}] {seg.get('heading', '')}", seg["narration"], ""]
        return "\n".join(out)

    files = {"1_facebook_post.txt": post, "2_facebook_reel_caption.txt": reel, "3_x_post.txt": x_post,
             "script_hindi.txt": text(sc), "script_english.txt": text(script_en),
             "README.txt": (f"{ch['name']} daily kit, {stamp}\n\nVideo: {link}\nShort: {short_link}\n\n"
                            "1_facebook_post.txt       paste as a post on the Facebook Page\n"
                            "2_facebook_reel_caption   upload short.mp4 as a Reel with this caption, then add the comment\n"
                            "3_x_post.txt              paste on X\n"
                            "audio_en.mp3              YouTube Studio -> video -> Languages -> Add language -> English -> "
                            "Audio -> Add\n"
                            "script_hindi.txt, script_english.txt   the full narration, for reference\n")}
    if lang == "en":   # an English channel has one script and no separate English audio track
        files.pop("script_hindi.txt")
        files["README.txt"] = (f"{ch['name']} daily kit, {stamp}\n\nVideo: {link}\nShort: {short_link}\n\n"
                               "1_facebook_post.txt       paste as a post on Facebook or LinkedIn\n"
                               "2_facebook_reel_caption   upload short.mp4 as a Reel with this caption, then add the comment\n"
                               "3_x_post.txt              paste on X\n"
                               "script_english.txt        the full narration, for reference\n")
    drafts = drafts or {}
    extra_md = ""
    if drafts.get("linkedin"):   # drafts for the places the automatic posts do not reach; a person posts these
        slides = "\n\n".join(f"Slide {i + 1}: {t}" for i, t in enumerate(drafts.get("carousel") or []))
        community = f"{drafts.get('community_title', '')}\n\n{drafts.get('community_body', '')}".strip()
        files["4_linkedin_post.txt"] = (f"{drafts['linkedin']}\n\n--- then add this as the FIRST COMMENT ---\n"
                                        f"Full video: {link}")
        files["5_telegram.txt"] = f"{drafts.get('telegram', '')}\n\n{link}"
        if slides:
            files["6_carousel_slides.txt"] = slides
        if community:
            files["7_community_post.txt"] = community
        files["README.txt"] += ("4_linkedin_post.txt       post on LinkedIn under your own name; link goes in the first comment\n"
                                "5_telegram.txt            Telegram / WhatsApp channel (posted automatically when the bot is set up)\n"
                                "6_carousel_slides.txt     text for a 6-slide Instagram or LinkedIn carousel\n"
                                "7_community_post.txt      for a forum or community; read its self-promotion rules first\n")
        extra_md = (f"\n## LinkedIn post (link in the first comment)\n\n```\n{drafts['linkedin']}\n```\n\n"
                    f"## Telegram\n\n```\n{drafts.get('telegram', '')}\n\n{link}\n```\n"
                    + (f"\n## Carousel slides\n\n```\n{slides}\n```\n" if slides else "")
                    + (f"\n## Community post\n\n```\n{community}\n```\n" if community else ""))
    for name, body in files.items():
        (kit / name).write_text(body + "\n", encoding="utf-8")
    for key, name in (("short", "short.mp4"), ("audio_en", "audio_en.mp3")):
        if meta.get(key) and Path(meta[key]).exists():
            shutil.copyfile(meta[key], kit / name)
    posts = STATE / "posts"
    posts.mkdir(parents=True, exist_ok=True)
    (posts / f"{stamp[:10]}.md").write_text(
        f"# Posts for {stamp[:10]}\n\nVideo: {link}  \nShort: {short_link}\n\n## Facebook post\n\n```\n{post}\n```\n\n"
        f"## Facebook Reel (upload the Short)\n\n```\n{reel}\n```\n\n## X post\n\n```\n{x_post}\n```\n" + extra_md,
        encoding="utf-8")


def share_tags(script: dict, limit: int = 3) -> str:
    """Hashtags for the Facebook, Reel and X texts: the script's own hashtags or its first search tags, without
    near-duplicates. Until 4 Dec 2026 posts carried five such as #ThirdAircraftCarrier #IndiaThirdAircraftCarrier
    #ThirdAircraftCarrierExplained, which reads as automated and adds no reach."""
    out: list[str] = []
    for t in list(script.get("hashtags") or []) + [t for t in script.get("tags", []) if t.isascii()]:
        h = "".join(ch for ch in "".join(w[:1].upper() + w[1:] for w in str(t).split()) if ch.isalnum())
        low = h.lower()
        if not h or h.isdigit() or any(low in o.lower() or o.lower() in low for o in out):
            continue
        out.append(h)
        if len(out) >= limit:
            break
    return " ".join("#" + h for h in out)


SPACE_WORDS = ("isro", "space", "gaganyaan", "chandrayaan", "navic", "lvm3", "pslv", "gslv", "skyroot", "agnikul",
               "aditya", "rocket", "satellite", "launch vehicle", "falcon", "starship", "nasa", "orbit", "lunar")


def is_space(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in SPACE_WORDS)


def day_category(hist) -> str:
    """Defence and space alternate: today's video is the opposite of the last published one."""
    for v in reversed(hist.get("videos", [])):
        last = v.get("category") or ("space" if is_space(v.get("topic", "")) else "defence")
        return "defence" if last == "space" else "space"
    return "defence"


def performance(hist) -> list[str]:
    """One line per published video for the topic picker: the video's views AND its Shorts' views, per day. The
    Shorts are where this channel's viewers come from (21 Nov: Shorts 600-1,200 views, full videos 8-44), so
    leaving them out hid the real signal. Best effort; empty on any error."""
    try:
        from autotube import youtube
        vids = [vid for v in hist.get("videos", []) for vid in (v.get("youtube") or {}).values()]
        stats = youtube.video_stats(vids) if vids else {}
        out = []
        for v in hist.get("videos", []):
            yt = v.get("youtube") or {}
            full = sum(stats.get(vid, 0) for k, vid in yt.items() if "_short" not in k)
            shorts = sum(stats.get(vid, 0) for k, vid in yt.items() if "_short" in k)
            if not yt or not any(vid in stats for vid in yt.values()):
                continue
            d = datetime.strptime(v["date"][:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            days = max(1.0, (datetime.now(timezone.utc) - d).total_seconds() / 86400)
            out.append(f"'{v['topic'][:70]}' ({v.get('category') or '?'}): full video {full} views, "
                       f"Shorts {shorts} views ({(full + shorts) / days:.0f}/day together)")
        return out[-30:]
    except Exception as e:  # noqa: BLE001
        log.warning("performance lookup skipped: %s", e)
        return []


def series_used(hist) -> list[str]:
    """Series topics that are done: made, or held back twice by the publishing floor (video.publish_floor), so
    one subject that keeps producing a weak script cannot stop a series for good."""
    held = [hist.get("floor_skips") or {}, hist.get("picture_skips") or {}]
    twice = [t for t in dict.fromkeys(t for h in held for t in h) if sum(int(h.get(t, 0)) for h in held) >= 2]
    return list(hist.get("used_evergreen") or []) + twice


def hold_back(cfg, hist, key: str, topic: str, stamp: str, src_url: str | None, why: str) -> None:
    """Nothing is published today: record it (so the day's second start does not try again), save, tell the owner."""
    skips = hist.setdefault(key, {})
    skips[topic] = int(skips.get(topic, 0)) + 1
    hist["floor_last"] = stamp[:10]
    if src_url:
        hist["used_urls"].append(src_url)      # the same story is not tried again tomorrow
    sources.save_history(hist)
    log.warning("NOTHING PUBLISHED TODAY. Topic: %s. %s", topic, why)
    alert.owner(f"{cfg['channel']['name']}: no video today",
                f"Held back: \"{topic[:160]}\". {why} To publish anyway, start the workflow by hand with force ticked.")


def choose_and_research(cfg, hist, forced_topic: str | None, category: str | None = None, lessons: dict | None = None,
                        fmt: dict | None = None):
    """Returns (kind, topic, angle, evidence, source_url) or raises."""
    attempts, attempts_news = [], []
    fmt = fmt or {}
    if forced_topic:
        attempts.append(("forced", forced_topic, fmt.get("angle") or "Comprehensive fact-based explainer.", None))
    else:
        if fmt.get("source") == "topics":   # a series episode: the next topic of its list; the news is the fallback
            nxt = programme.next_topic(fmt, series_used(hist), lambda t: sources.already_covered(t, hist))
            if nxt:
                attempts.append(("series", nxt, fmt.get("angle") or "Comprehensive fact-based explainer.", None))
            else:
                log.warning("series '%s' has no unused topic left: add topics to its list; using the news today",
                            fmt.get("name"))
        cands = [c for c in sources.fetch_candidates(cfg)
                 if c["url"] not in hist["used_urls"] and not sources.already_covered(c["title"], hist)]
        perf = performance(hist)
        topic_lessons = analysis.as_prompt(lessons or {}, only=("topic",))
        if topic_lessons:
            perf = perf + ["LESSONS ON TOPIC CHOICE FROM YESTERDAY'S ANALYSIS: " + topic_lessons.replace("\n", " ")]
        pick = research.pick_topic(cfg, cands, [v["topic"] for v in hist["videos"]], category, perf)
        if pick and pick.get("index") is not None and 0 <= pick["index"] < len(cands):
            attempts.append(("news", pick["topic"], pick["angle"], cands[pick["index"]]))
        eg_angle = cfg["channel"].get("evergreen_angle",
                                      "Comprehensive fact-based explainer with India vs global comparison.")
        for eg in cfg["evergreen_topics"]:
            if category and is_space(eg) != (category == "space"):
                continue
            if eg not in hist["used_evergreen"] and not sources.already_covered(eg, hist):
                attempts.append(("evergreen", eg, eg_angle, None))
                break
        attempts_news = cands
    for kind, topic, angle, cand in attempts:
        docs = []
        if cand:
            for c in [cand] + [x for x in attempts_news if x is not cand and fuzz.token_set_ratio(x["title"], cand["title"]) >= 60][:2]:
                txt = sources.fetch_article(c["url"]) or c["summary"]
                if len(txt) > 200:
                    docs.append({"title": c["title"], "url": c["url"], "text": txt})
        log.info("researching (%s): %s", kind, topic)
        ev = research.research(cfg, topic, angle, docs)
        ok, why = research.evidence_ok(ev)
        log.info("evidence check: %s (%s)", ok, why)
        if ok:
            return kind, topic, angle, ev, (cand or {}).get("url")
    raise RuntimeError("no topic with strong enough sourcing today — nothing published")


def record_cost(cfg: dict, info: dict) -> None:
    """At the end of every run, however it ends: log what the model calls cost and add a row to state/costs.csv
    (state/edge/costs.csv for Edge Cognition). `info` is filled in as the run goes (format, topic, dry run)."""
    try:
        if tts.USED["clone"] or tts.USED["stock"]:
            log.info("voice: %d segments in the cloned voice, %d in the stock voice", tts.USED["clone"], tts.USED["stock"])
        c = research.cost(cfg)
        if not c["calls"]:
            return
        log.info("API cost of this run: $%.2f (%d calls, %d web searches%s) %s", c["usd"], c["calls"], c["searches"],
                 f", {c['unpriced_calls']} calls not priced" if c["unpriced_calls"] else "",
                 {k: v["usd"] for k, v in c["by_model"].items()})
        path = STATE / "costs.csv"
        new = not path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date_utc", "format", "topic", "dry_run", "published", "calls", "web_searches",
                            "input_tokens", "output_tokens", "usd", "unpriced_calls"])
            w.writerow([f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M}", info.get("format", ""),
                        info.get("topic", ""), info.get("dry_run", False), info.get("published", False), c["calls"],
                        c["searches"], sum(v["in"] for v in c["by_model"].values()),
                        sum(v["out"] for v in c["by_model"].values()), c["usd"], c["unpriced_calls"]])
    except Exception as e:  # noqa: BLE001
        log.warning("cost not recorded: %s", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="render but do not upload")
    ap.add_argument("--fake-tts", action="store_true", help="silent audio (offline render test)")
    ap.add_argument("--offline", help="JSON with {topic, script, evidence}: skip research + fact-check")
    ap.add_argument("--topic", help="force a topic")
    ap.add_argument("--langs", default="", help="comma list, e.g. en or en,hi (default: all in config)")
    ap.add_argument("--format", default="", help="make this series today whatever the weekday (a key under formats)")
    ap.add_argument("--channel", default="", help="channel profile, e.g. edge (default: DS Cognition Hub)")
    ap.add_argument("--check-feeds", action="store_true", help="list what each news feed returns, then stop (free)")
    args = ap.parse_args()
    setup_logging()
    cfg = load_config()
    tts.configure(cfg)               # the owner's cloned voice, if the config turns it on and it is installed
    log.info("channel: %s", cfg["channel"]["name"])
    if args.check_feeds:   # no model calls and no upload: only shows which feeds answer and what passes the filter
        every = []
        for f in cfg["feeds"]:
            got = sources.fetch_candidates({**cfg, "feeds": [f]})
            every += got
            print(f"{len(got):3d} relevant  {f['name']}")
        every.sort(key=lambda c: c["score"], reverse=True)
        print("\nTop candidates the topic picker would see:")
        for c in every[:30]:
            print(f"  [{c['score']}] ({c['feed']}) {c['title'][:110]}")
        return
    if not args.dry_run and not args.offline and cfg["channel"].get("handle"):
        from autotube import youtube   # stop now, before any paid step, if the login is for another channel
        youtube.check_channel(cfg)
    run_info = {"dry_run": bool(args.dry_run), "format": args.format or ""}
    atexit.register(record_cost, cfg, run_info)
    hist = sources.load_history()
    lessons = {"lessons": []}
    # A scheduled start that arrives after a video already went out today (for example after a manual run
    # because GitHub's scheduler was late) must not publish a second one.
    # The same holds for a start chained after the DS Cognition Hub run (workflow_run) and for a manual start
    # (e.g. Claude's backup check), unless it is a dry run or "force" was ticked.
    event = os.environ.get("GITHUB_EVENT_NAME")
    guarded = event in ("schedule", "workflow_run") or (
        event == "workflow_dispatch" and not args.dry_run and os.environ.get("FORCE", "").lower() != "true")
    # GitHub's timer can fire many hours late (22-25 Nov and 6 Dec 2026: after 19:00 UTC). A timed start, or one
    # chained after it, that arrives outside the afternoon window would publish at once, in the middle of the
    # night in India, because the 18:30 IST release time has passed. On 6 Dec such a start published an Edge
    # Cognition video at 01:05 IST. Only a manual start may make a video outside the window.
    if event in ("schedule", "workflow_run") and not args.dry_run:
        hm = datetime.now(timezone.utc).hour * 100 + datetime.now(timezone.utc).minute
        if not 1030 <= hm <= 1245:
            log.info("timed start at %04d UTC, outside 10:30-12:45 UTC: not making a video (start it by hand to "
                     "publish now)", hm)
            return
    if guarded and hist.get("videos"):
        try:
            last = datetime.strptime(hist["videos"][-1]["date"], "%Y-%m-%d_%H%M").replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - last).total_seconds() < 16 * 3600:
                log.info("a video was published %s UTC; skipping this run (tick force to publish anyway)", hist["videos"][-1]["date"])
                return
        except ValueError:
            pass
    # one attempt a day at the publishing floor: the second scheduled start must not research and write the same
    # subject again an hour later (the first start already found the day's script too weak to publish)
    if guarded and hist.get("floor_last") == f"{datetime.now(timezone.utc):%Y-%m-%d}":
        log.info("today's video was held back; not trying again today "
                 "(tick force to make and publish a video anyway)")
        return
    # the weekly programme (autotube/programme.py): which series today, or no video at all. A forced topic, an
    # offline test, a dry run or a forced run always makes a video (the news format unless --format names one).
    planned = programme.today(cfg, forced=args.format or None)
    if planned is None and (args.topic or args.offline or args.dry_run or not guarded):
        planned = programme.today({**cfg, "programme": {}})
    if planned is None:
        log.info("no video in today's programme; measuring the channel only")
        done = analysis.REPORTS / f"{datetime.now(timezone.utc):%Y-%m-%d}.md"   # one report a day, not one per start
        if os.environ.get("YT_REFRESH_TOKEN") and not done.exists():
            analysis.run(cfg, hist)      # the daily report and metrics are still written and saved
        return
    fmt_key, fmt = planned
    log.info("today's format: %s (%s)", fmt_key, fmt.get("name"))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M")
    workdir = OUT / stamp
    workdir.mkdir(parents=True, exist_ok=True)
    report = {"started": stamp}

    if args.offline:
        data = json.loads(Path(args.offline).read_text(encoding="utf-8"))
        kind, topic, evidence, script, src_url = "offline", data["topic"], data["evidence"], data["script"], None
        hindi = data.get("script_hi")
    else:
        # DS Cognition Hub alternates defence and space; a profile can switch that off and let the news decide
        alternate = cfg["channel"].get("alternate_categories", True)
        category = None if args.topic or not alternate or fmt.get("source") == "topics" else day_category(hist)
        log.info("today's category: %s", category or "(forced topic)")
        # closed loop: measure what is published, write the daily report, carry its lessons into this video
        lessons = analysis.run(cfg, hist) if os.environ.get("YT_REFRESH_TOKEN") else analysis.previous_lessons()
        kind, topic, angle, evidence, src_url = choose_and_research(cfg, hist, args.topic, category, lessons, fmt)
        if kind not in ("series", "forced") and fmt.get("source") == "topics":   # no series topic held up: news today
            fmt_key, fmt = "news", programme.formats(cfg)["news"]
            category = day_category(hist) if alternate else None
        if fmt.get("source") == "topics" and alternate:   # DS Cognition Hub: the topic decides defence or space
            category = "space" if is_space(topic) else "defence"
        if fmt.get("category"):   # a series that is neither (formats.raasta: careers) names its own, so its episodes
            category = str(fmt["category"])   # are not filed in the Defence or Space news playlist
        # a series is a show: the script is told which episode this is and what the next one is about
        ep = programme.episode(fmt, topic, series_used(hist), lambda t: sources.already_covered(t, hist)) \
            if fmt.get("source") == "topics" else None
        if ep:
            fmt = {**fmt, "episode": ep}
            report["episode"] = ep
            log.info("series episode %d; next: %s", ep["number"], ep["next"] or "(list finished)")
        v = cfg["video"]
        # what varies from one video to the next: the closing line, the length and the shape of the recap
        style = programme.variation(cfg, f"{stamp[:10]} {topic}")
        cfg["channel"]["call_to_action"] = style["call_to_action"]
        if not fmt.get("target_words"):
            v["target_words"] = style["target_words"]
        if os.environ.get("OWNER_TAKE", "").strip():
            v["owner_take"] = os.environ["OWNER_TAKE"].strip()
        fmt = {**fmt, "style": style}
        report["style"] = style
        log.info("today's variation: %d words, recap style %d, closing line: %s", v["target_words"],
                 programme.RECAPS.index(style["recap"]), style["call_to_action"])
        recent_titles = [x.get("title") or x.get("topic", "") for x in hist.get("videos", [])]
        notes, accepted = "", None
        for attempt in range(2):
            draft = None
            if attempt and accepted and notes:
                # second pass = an edit of the checked first draft against the reviewer's notes, not a new draft
                # (dry runs 5 Dec 2026: a draft written again from nothing fixed the notes and brought new faults,
                # so the score stayed at 3.6 or fell)
                try:
                    draft = research.revise(cfg, accepted[0], notes, evidence, fmt)
                except Exception as e:  # noqa: BLE001
                    log.warning("edit pass failed, writing a new draft instead: %s", e)
            if draft is None:
                draft = research.write_script(cfg, topic, angle, evidence, analysis.as_prompt(lessons) + notes, fmt)
            draft = research.fix_opening(cfg, draft)          # fact first; checked before the fact-check
            cand, fc = research.fact_check(cfg, draft, evidence)
            if category:  # the day's category decides the playlist, whatever the writer labelled it
                cand["category"] = category
            if not (fc["removed_ratio"] <= v["max_unsupported_ratio"] and fc["words"] >= v["min_words"]
                    and len(cand["segments"]) >= 5):
                log.warning("script failed quality gate (attempt %d): removed %.0f%%, %d words",
                            attempt + 1, fc["removed_ratio"] * 100, fc["words"])
                continue
            # viewer-value check: an independent look at what the viewer gets. A weak first draft is rewritten
            # once with the reviewer's notes; it never stops a video that passed the fact-check.
            val = None
            if v.get("value_check", True):
                try:
                    val = research.value_check(cfg, cand, recent_titles, fmt)
                    log.info("value check (attempt %d): %s overall %.2f", attempt + 1, val["scores"], val["overall"])
                    log.info("value check notes: %s | best line: %s", val["fix"][:600], val["best_line"][:200])
                except Exception as e:  # noqa: BLE001
                    log.warning("value check skipped: %s", e)
            # an edited draft that scores the same as the first is used: it has the reviewer's notes done
            # (dry run 5 Dec 2026: the ISRO edit tied at 3.80 with fewer fact-check removals and was discarded)
            better = accepted is None or (val and (accepted[2] or {}).get("overall", 0) <= val["overall"])
            if better:
                accepted = (cand, fc, val)
            # weak overall, or weak on any one question (dry runs 4 Dec 2026: drafts averaging 3.75 and 4.25 passed
            # with density 3 and filler the reviewer had named, so the notes were never used)
            weak = val and (val["overall"] < float(v.get("min_value", 3.5))
                            or min(val["scores"].values()) < int(v.get("min_part", 4)))
            # web addresses that would be read aloud ("per jacar.es") also send the first draft back to the editor
            said = research.spoken_sites(cand)
            if said:
                log.info("script says web addresses aloud (attempt %d): %s", attempt + 1, ", ".join(said))
            heavy = research.number_heavy(cand) if fmt.get("guide") else []      # guides: use before numbers
            if heavy:
                log.info("too many figures (attempt %d): %s", attempt + 1, "; ".join(heavy))
            if attempt == 0 and ((weak and val["fix"]) or said or heavy):
                notes = ""
                if weak and val["fix"]:
                    notes += ("\n- A REVIEWER READ THE FIRST DRAFT AND SCORED IT " + json.dumps(val["scores"]) +
                              " OUT OF 5. Fix this in the new draft, using only the evidence: " + val["fix"])
                    report["value_first_draft"] = val
                if said:
                    notes += ("\n- THE DRAFT SAYS WEB ADDRESSES ALOUD (" + ", ".join(said) + "). Follow the SOURCES "
                              "rules: name the organisation or a publication viewers know, say what kind of source "
                              "an unknown site is, or cut the fact. No web address may be spoken.")
                if heavy:
                    notes += ("\n- TOO MANY FIGURES ARE READ OUT IN: " + "; ".join(heavy) + ". Keep the one or two that "
                              "matter for what the viewer wants to do, say what each means for that, and cut the rest.")
                continue
            break
        if accepted is None:
            report.update(topic=topic, kind=kind, fact_check=fc)
            (workdir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            sys.exit("Fact-check gate failed twice — nothing published today.")
        script, fc, val = accepted
        report.update(topic=topic, kind=kind, format=fmt_key, fact_check=fc, value=val)
        run_info.update(format=fmt_key, topic=topic)
        script["value"] = val
        # the publishing floor (6 Dec 2026): a script the reviewer scores this low is not published. A weak video
        # costs more than a missing one: it is what viewers and YouTube take for mass-produced content.
        floor = float(v.get("publish_floor") or 0)
        if val and floor and val["overall"] < floor:
            report["below_floor"] = {"overall": val["overall"], "floor": floor}
            (workdir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if args.dry_run or args.topic or os.environ.get("FORCE", "").lower() == "true":
                log.warning("value %.2f is below the publishing floor %.2f: a scheduled run would NOT publish this "
                            "(continuing because this is a dry run, a forced topic or a forced run)",
                            val["overall"], floor)
            else:
                hold_back(cfg, hist, "floor_skips", topic, stamp, src_url,
                          f"The script scored {val['overall']:.1f} of 5, under the publishing floor of {floor:.1f}. "
                          f"Reviewer: {val['fix'][:500]}")
                return
        hindi = None
        try:  # title and thumbnail words get their own pass: six angles, scored, best one kept
            # a series says what its titles must keep (dry run 4 Dec 2026: the packaging step turned the Skyroot
            # profile's "Where Can You Join?" into the news question "Is it ready for paying customers?")
            rule = ("\nTHIS VIDEO IS AN EPISODE OF THE SERIES \"" + str(fmt.get("name")) + "\", not a news video. "
                    "The title and the thumbnail words must both contain the subject's own name as the current "
                    "title has it. Every option must follow this, and an option that breaks it scores promise 0: "
                    + " ".join(str(fmt["title_rule"]).split()) + "\n") if fmt.get("title_rule") else ""
            # the latest titles are shown on news days only: a series title follows its own rule (dry run 6 Dec
            # 2026: asked for a new shape, the Skyroot profile was titled after an intern stipend from a listing site)
            shapes = "" if fmt.get("title_rule") else research.title_history(recent_titles)
            pk = research.package(cfg, script, analysis.as_prompt(lessons) + rule + shapes)
            log.info("packaging: '%s' / '%s' (was '%s' / '%s'): %s", pk["title"], pk["thumbnail_text"],
                     script.get("title"), script.get("thumbnail_text"), pk.get("why"))
            report["packaging"] = {"was": [script.get("title"), script.get("thumbnail_text")], **pk}
            script["title"], script["thumbnail_text"] = pk["title"], pk["thumbnail_text"]
            script["thumbnail_emotion"] = pk.get("emotion")
        except Exception as e:  # never blocks the video; the writer's own title stays
            log.warning("packaging step skipped: %s", e)
    (workdir / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    (workdir / "script_en.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    # the settled script in the run log, so a dry run can be reviewed without downloading the artifact
    log.info("SCRIPT title: %s | thumbnail: %s | category: %s", script.get("title"), script.get("thumbnail_text"),
             script.get("category"))
    for seg in script["segments"]:
        log.info("SCRIPT [part %s] %s :: %s", seg.get("part"), seg.get("heading"), seg["narration"])

    ev = {e["id"]: e for e in evidence}
    for seg in script["segments"]:
        seg["source_urls"] = [u for x in seg.get("evidence", []) if x in ev for u in ev[x]["urls"]]

    if args.offline and data.get("test_image"):
        images = [[{"path": data["test_image"], "credit": "Test image, CC0", "page": "local", "title": "test"}]
                  for _ in script["segments"]]
    elif args.offline:
        images = visuals.find_images(script["segments"], workdir)
    else:
        enough = int(cfg["video"].get("min_pictures") or 0)
        images = visuals.find_images(script["segments"], workdir, choose=lambda l: research.choose_images(cfg, l),
                                     wider=lambda: research.wider_searches(cfg, script),
                                     choose_wide=lambda l: research.choose_wide_images(cfg, script, l),
                                     must_name=visuals.name_words(script.get("title", "")) if fmt.get("guide") else None,
                                     enough=enough or 4)
        if cfg["video"].get("footage", True):
            CLIPS[:] = visuals.find_clips(script["segments"], workdir,
                                          choose=lambda l: research.choose_clips(cfg, l),
                                          max_total=int(cfg["video"].get("max_clips", 5)))
            log.info("footage: %d of %d segments have real video", sum(1 for c in CLIPS if c), len(CLIPS))
        # a video that is text on a plain background is not published (31 Dec 2026: the Jetson guide went out with no
        # picture at all). Checked before the narration, so a held-back day costs no rendering time.
        shown = visuals.distinct(images, CLIPS)
        report["pictures"] = shown
        log.info("different pictures and clips: %d (at least %d needed)", shown, enough)
        if shown < enough:
            if args.dry_run or os.environ.get("FORCE", "").lower() == "true":
                log.warning("too few pictures: a scheduled run would NOT publish this (continuing because this is a "
                            "dry run or a forced run)")
            else:
                (workdir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                hold_back(cfg, hist, "picture_skips", topic, stamp, src_url,
                          f"Only {shown} usable free pictures or clips were found; a video needs at least {enough}.")
                return
        try:   # a named person on the thumbnail, only when the video is about what they said (autotube/person.py)
            who = person.find(cfg, script, evidence, workdir, fmt_key)
        except Exception as e:
            log.warning("thumbnail person skipped: %s", e)
            who = None
        if who:    # the same photo is shown in the segment that names them, and credited with the other images
            images[who["segment"]] = images[who["segment"]][:1] + [who["photo"]] + images[who["segment"]][1:]
            script["thumb_person"] = {"name": who["name"], "card": who["card"]}
    if not args.dry_run:
        try:  # earlier runs' scheduled Facebook Reels that are now live get their full-video link comment
            from autotube import facebook
            facebook.comment_due(hist)
        except Exception as e:
            log.warning("facebook link comments for scheduled reels failed: %s", e)
    # the topic series (youtube.series) this video belongs to, picked once from the English script
    series = (fmt.get("series") if fmt.get("series") in (cfg["youtube"].get("series") or {}) else None) \
        or research.pick_series(cfg, script.get("title", ""), topic + " " + script["segments"][0]["narration"])
    log.info("topic series: %s", series or "(none fits)")
    if not args.dry_run and os.environ.get("YT_REFRESH_TOKEN"):
        try:  # earlier videos go into their series once, a few per run; never blocks the day's video
            from autotube import youtube
            n = youtube.sort_into_series(cfg, hist, lambda t, a: research.pick_series(cfg, t, a))
            sources.save_history(hist)
            log.info("series backfill: %d earlier videos added", n)
        except Exception as e:
            log.warning("series backfill failed: %s", e)
    langs = [l for l in cfg["languages"] if not args.langs or l["code"] in args.langs.split(",")]
    uploads, made, failed, social, insta, titles = {}, [], [], {}, {}, {}
    for lc in langs:
        sc = script
        if lc["code"] == "hi":
            sc = hindi or research.translate_hindi(cfg, script)
            if sc is None:
                log.error("Hindi translation failed verification — skipping Hindi video today")
                continue
            sc = research.fix_opening(cfg, sc, "hi", reference=script["segments"][0]["narration"])
            (workdir / "script_hi.json").write_text(json.dumps(sc, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            video, thumb, srt, meta = produce(cfg, lc, sc, evidence, images, workdir, args.fake_tts,
                                              script_en=script if lc["code"] != "en" else None)
        except Exception as e:  # one language failing must not block the other
            log.error("[%s] production failed: %s", lc["code"], e)
            failed.append(lc["code"])
            continue
        made.append(lc["code"])
        titles[lc["code"]] = meta["title"]
        if not args.dry_run:
            from autotube import youtube
            meta["series"] = series
            # fixed release (e.g. 18:30 IST): uploaded as private, YouTube makes it public at that minute
            release = release_time(cfg)
            rel_iso = release.strftime("%Y-%m-%dT%H:%M:%S.000Z") if release else None
            if release:
                log.info("[%s] video scheduled for %s IST (%s UTC)", lc["code"],
                         release.astimezone(IST).strftime("%Y-%m-%d %H:%M"), rel_iso)
            uploads[lc["code"]] = youtube.upload(cfg, video, thumb, srt, meta, lc["code"], publish_at=rel_iso)
            if meta.get("short") and cfg["video"].get("shorts", True):
                try:  # the Short goes up after the main video so it can link to it; it never blocks the run
                    link = f"https://youtu.be/{uploads[lc['code']]}"
                    full = "पूरा वीडियो" if lc["code"] == "hi" else "Full video"
                    smeta = {"title": short_title(meta), "tags": short_tags(cfg, meta["tags"]),
                             "description": f"{full}: {link}\n\n{sc.get('description_intro', '')}\n\n"
                                            f"{full}: {link}\n{hashtag_line(cfg, sc, short=True)}"}
                    uploads[lc["code"] + "_short"] = youtube.upload(cfg, Path(meta["short"]), None, None, smeta,
                                                                    lc["code"], playlist=False, publish_at=rel_iso)
                except Exception as e:
                    log.warning("[%s] short upload failed: %s", lc["code"], e)
            # the question Shorts are scheduled for the next morning and midday (IST), so the channel
            # has something new between two evening videos
            slots = [tuple(s) for s in cfg["video"].get("short_slots_utc") or []] \
                or [(2, 30), (7, 0), (10, 30)]    # UTC = 08:00, 12:30, 16:00 IST
            for n, ex in enumerate(meta.get("shorts_extra") or []):
                try:
                    link = f"https://youtu.be/{uploads[lc['code']]}"
                    full = "पूरा वीडियो" if lc["code"] == "hi" else "Full video"
                    hh, mm = slots[n % len(slots)]
                    when = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=hh, minute=mm, second=0,
                                                                                    microsecond=0)
                    ex["at"] = int(when.timestamp())   # the Facebook Reel of this Short goes out at the same time
                    smeta = {"title": (ex.get("title") or ex["heading"])[:88] + " #Shorts",
                             "tags": short_tags(cfg, meta["tags"]),
                             "description": f"{full}: {link}\n\n{meta['title']}\n\n{full}: {link}\n"
                                            f"{hashtag_line(cfg, sc, short=True)}"}
                    uploads[f"{lc['code']}_short{n + 2}"] = youtube.upload(
                        cfg, Path(ex["path"]), None, None, smeta, lc["code"], playlist=False,
                        publish_at=when.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
                    log.info("[%s] question short scheduled for %s UTC", lc["code"], when.strftime("%F %H:%M"))
                except Exception as e:
                    log.warning("[%s] question short upload failed: %s", lc["code"], e)
            try:  # English for the same video: translated title and description, and English subtitles
                if meta.get("srt_en"):
                    from autotube import youtube as _yt
                    heads = [seg["heading"] or "Intro" for seg in script["segments"]]
                    ch_en = list(zip(meta.get("chapter_times", []), heads))
                    desc_en = build_description("en", script, ch_en, evidence, images,
                                                "Audio: Hindi. English subtitles are available, and an English audio "
                                                "track where offered (player settings -> Audio track).\n"
                                                "Facebook: https://www.facebook.com/profile.php?id=100064256642115\n"
                                                "Instagram: https://www.instagram.com/dscognitionhub/\n"
                                                "X: https://x.com/DSCognitionHub\nTelegram: https://t.me/DS_Cognition_Hub")
                    _yt.add_english(uploads[lc["code"]], script["title"], desc_en, Path(meta["srt_en"]))
                    log.info("[%s] english title, description and subtitles added", lc["code"])
            except Exception as e:
                log.warning("english localisation failed: %s", e)
            # texts for sharing: used by the Facebook step and saved in the daily kit for manual posting
            link = f"https://youtu.be/{uploads[lc['code']]}"
            tags = share_tags(script)
            post = (script.get("social_post") or f"{script['title']}\n\n{script.get('description_intro', '')}")
            post = f"{post.strip()}\n\n{link}\n\n{tags} #{cfg['channel']['name'].replace(' ', '')}"
            cap = (script.get("social_caption") or script["title"]).strip()
            cap = f"{cap} Full video on YouTube: {cfg['channel']['name']}\n{tags}"
            drafts = {}
            try:  # drafts for LinkedIn, Telegram, a carousel and a community post, from the checked script
                if (cfg.get("distribution") or {}).get("enabled", True):
                    drafts = research.distribution(cfg, script, link, fmt)
            except Exception as e:
                log.warning("distribution drafts skipped: %s", e)
            try:
                write_kit(cfg, workdir, stamp, lc["code"], link, uploads.get(lc["code"] + "_short"), post, cap, tags,
                          sc, script, meta, drafts)
            except Exception as e:
                log.warning("daily kit not written: %s", e)
            try:
                wait_for_release(cfg, release, uploads[lc["code"]])
                youtube.post_deferred_comment(uploads[lc["code"]], meta)
            except Exception as e:
                log.warning("release wait failed: %s", e)
            try:  # Telegram channel (only when its secrets are set); never blocks the run
                from autotube import telegram
                if drafts.get("telegram") and telegram.send(f"{drafts['telegram']}\n\n{link}"):
                    log.info("[%s] posted to Telegram", lc["code"])
            except Exception as e:
                log.warning("telegram post failed: %s", e)
            try:  # share on the Facebook Page (only when its secrets are set); never blocks the run
                from autotube import facebook
                if facebook.enabled():
                    fbc = cfg.get("facebook") or {}

                    def with_card(src, name):   # optional "full video on YouTube" end card
                        if not src or not fbc.get("end_card"):
                            return src
                        from autotube import instagram
                        return instagram.end_card(Path(src), {**cfg, "instagram": fbc}, workdir / lc["code"] / name)

                    # the question Shorts become scheduled Reels at the same times as on YouTube
                    extras = [] if fbc.get("question_reels") is False else [
                        (with_card(ex["path"], f"facebook_reel{n + 2}.mp4"), ex.get("title") or ex["heading"], ex["at"])
                        for n, ex in enumerate(meta.get("shorts_extra") or []) if ex.get("at")]
                    social[lc["code"]] = facebook.share(post, cap, link, with_card(meta.get("short"),
                                                                                  "facebook_reel.mp4"), extras)
            except Exception as e:
                log.warning("facebook share failed: %s", e)
            try:  # the Short as an Instagram Reel with a YouTube end card (only when set up); never blocks the run
                from autotube import instagram
                if instagram.enabled(cfg):
                    ig_text = (script.get("social_caption") or script["title"]).strip()
                    ig_tags = [t for t in script.get("tags", []) if t.isascii()][:6]
                    insta[lc["code"]] = instagram.share(cfg, Path(meta["short"]) if meta.get("short") else None,
                                                        ig_text, ig_tags, link, workdir / lc["code"])
            except Exception as e:
                log.warning("instagram share failed: %s", e)

    report.update(uploads=uploads, rendered=made, failed=failed, facebook=social, instagram=insta)
    (workdir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.dry_run and uploads:
        ig_ids = {k: v["reel"] for k, v in insta.items() if v.get("reel")}
        fb_pending = [{**r, "link": f"https://youtu.be/{uploads[k]}"} for k, v in social.items()
                      for r in v.get("scheduled", []) if k in uploads]
        hist["videos"].append({"date": stamp, "topic": topic, "kind": kind, "youtube": uploads,
                               **({"instagram": ig_ids} if ig_ids else {}),
                               **({"facebook_scheduled": fb_pending} if fb_pending else {}),
                               "category": script.get("category"), "title": titles.get("hi") or script.get("title"),
                               "series": series, "series_done": True, "format": fmt_key,
                               **({"episode": fmt["episode"]["number"]} if fmt.get("episode") else {}),
                               "value_score": (script.get("value") or {}).get("overall"),
                               "value_scores": (script.get("value") or {}).get("scores"),
                               "thumbnail_text": script.get("thumbnail_text"),
                               "thumbnail_emotion": script.get("thumbnail_emotion"),
                               "thumb_queries": script["segments"][0].get("image_queries"),
                               "hook": script["segments"][0]["narration"][:240],
                               "lessons_applied": [x.get("lesson") for x in lessons.get("lessons", [])],
                               "experiment": lessons.get("experiment")})
        if src_url:
            hist["used_urls"].append(src_url)
        if kind in ("evergreen", "series"):
            hist["used_evergreen"].append(topic)
        sources.save_history(hist)
    run_info["published"] = bool(uploads) and not args.dry_run
    log.info("done: rendered %s, uploaded %s", made, uploads or "(dry run)")
    if not made:
        sys.exit("No video could be produced in any language.")


if __name__ == "__main__":
    main()
