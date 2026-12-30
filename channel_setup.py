"""One-off channel housekeeping through the YouTube API (run from the "Channel setup" workflow).

Sets the channel description, keywords and banner, creates the Defence and Space playlists and files the
existing videos in them, and refreshes the thumbnail and tags of already-published videos. Every step is
independent: a failure is logged and the rest still runs. Safe to run again.
"""
import logging
import os
import sys
from pathlib import Path

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from autotube import render, visuals, youtube
from autotube.common import CHANNEL, load_config

log = logging.getLogger("channel_setup")
ROOT = Path(__file__).parent
ASSETS = ROOT / "assets" / "channel"

# The channel's purpose text, as published on YouTube on 5 Dec 2026 (docs/PROFILE_TEXT.md lists every place it
# appears). YouTube allows 1,000 characters. Running "Channel setup" REPLACES the live description with this.
DESCRIPTION = """DS Cognition Hub: India का Defence और Space, आसान हिंदी में, sources के साथ।

यह channel क्यों है:
India का Defence और Space sector पहले लगभग पूरी तरह सरकारी था। अब यह private companies और startups के लिए खुल रहा है। हम आसान हिंदी में, sources के साथ दिखाते हैं कि क्या बन रहा है, कौन बना रहा है, और उसमें आपके लिए मौका कहाँ है।

हर video से आपको दो चीज़ें मिलेंगी:
1) एक बात जो साफ़ समझ आ जाए।
2) एक ठोस जगह जहाँ आप fit हो सकते हैं: कोई company, scheme, skill या role।

किसके लिए: students, engineers और professionals जो India के Defence और Space में contribute करना चाहते हैं।

हर हफ़्ते नए video। Sources हर video के description में।

कौन और कैसे बनाता है: Darshil Shah, embedded software engineer। Research और script AI tools की मदद से बनते हैं, हर बात दिए गए sources से check की जाती है, और आवाज़ AI की है।

In English: India's defence and space in simple Hindi, with sources.

हमारा दूसरा channel (English): Edge Cognition, device पर चलने वाला AI, तीन levels में: youtube.com/@EdgeCognition"""

# old playlist title -> config key; renamed to the title in config.yaml
RENAME = {"रक्षा समाचार | Defence News Hindi": "defence", "अंतरिक्ष समाचार | Space News Hindi": "space"}

KEYWORDS = ["DS Cognition Hub", "defence news India", "defence news Hindi", "space news Hindi", "ISRO news",
            "ISRO latest news", "DRDO news", "Indian Army", "Indian Air Force", "Indian Navy",
            "India vs China defence", "SpaceX vs ISRO", "Gaganyaan", "Chandrayaan", "NASA news Hindi",
            "defence technology", "Make in India defence", "geopolitics Hindi", "रक्षा समाचार", "अंतरिक्ष समाचार",
            "इसरो", "डीआरडीओ", "भारतीय सेना", "रक्षा तकनीक"]

# video id -> changes
VIDEOS = {
    "uZDlgF1LOLc": {  # SpaceX ने Starship को हवा में पकड़ा (Hindi)
        "playlist": "space",
        "tags": ["SpaceX Starship", "Starship catch", "Starship Hindi", "SpaceX Starship latest news",
                 "Starship chopsticks catch", "SpaceX news Hindi", "ISRO vs SpaceX", "ISRO reusable rocket",
                 "ISRO RLV", "reusable launch vehicle", "ISRO news", "ISRO latest news", "space news Hindi",
                 "space news India", "antriksh samachar", "Starship kya hai",
                 "Indian space programme", "rocket landing", "science news Hindi", "स्टारशिप", "स्पेसएक्स",
                 "इसरो", "अंतरिक्ष समाचार"]},
    "xIN3aDV8lxw": {  # Voyager 1 (Hindi)
        "playlist": "space",
        "tags": ["Voyager 1", "Voyager 1 Hindi", "Voyager 1 light day", "Voyager 1 latest news",
                 "Voyager 1 kahan hai", "NASA Voyager", "NASA news Hindi", "Deep Space Network",
                 "ISRO Deep Space Network", "ISRO news", "ISRO latest news", "ISRO vs NASA", "space news Hindi",
                 "space news India", "antriksh samachar", "interstellar space", "Voyager mission explained",
                 "Indian space programme", "science news Hindi", "वॉयेजर 1", "इसरो", "नासा", "अंतरिक्ष समाचार"]},
    "aTAIU51zZeM": {"playlist": "space"},
    "2d6xwIYHQxs": {"playlist": "defence", "thumb": ("TEJAS DELAY", ["HAL Tejas Indian Air Force", "HAL Tejas"]),
                    "variant": 0, "cut": 1},  # Tejas Mk1A squadron (Hindi)  # SpaceX Caught a Starship (English)
}


def step(name):
    def deco(fn):
        def run(*a, **k):
            try:
                fn(*a, **k)
                log.info("OK   %s", name)
                return True
            except HttpError as e:
                log.error("FAIL %s: %s", name, e)
            except Exception as e:  # noqa: BLE001
                log.error("FAIL %s: %r", name, e)
            return False
        return run
    return deco


OLD_LINKS = ("https://twitter.com/darshilshah3008", "http://twitter.com/darshilshah3008",
             "twitter.com/darshilshah3008", "https://x.com/darshilshah3008", "x.com/darshilshah3008")
NEW_LINK = "https://x.com/DSCognitionHub"


def fix_links(yt) -> bool:
    """Replace the old personal Twitter link in the description of every upload on the channel."""
    ok = True
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, req = [], yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50)
    while req is not None:
        resp = req.execute()
        ids += [it["contentDetails"]["videoId"] for it in resp.get("items", [])]
        req = yt.playlistItems().list_next(req, resp)
    for i in range(0, len(ids), 50):
        for it in yt.videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute().get("items", []):
            sn, vid = it["snippet"], it["id"]
            desc = sn.get("description", "")
            if not any(o in desc for o in OLD_LINKS):
                continue
            for o in OLD_LINKS:
                desc = desc.replace(o, NEW_LINK)
            body = {"id": vid, "snippet": {k: sn[k] for k in ("title", "categoryId", "tags", "defaultLanguage",
                                                              "defaultAudioLanguage") if k in sn}}
            body["snippet"]["description"] = desc
            try:
                yt.videos().update(part="snippet", body=body).execute()
                log.info("OK   %s: Twitter link updated", vid)
            except HttpError as e:
                ok = False
                log.error("FAIL %s: %s", vid, e)
    return ok


def one_video(cfg, yt, vid: str) -> dict:
    """Thumbnail words and photo searches for a video that is not in the history, written from its title and
    description on YouTube with the same rules the daily run uses."""
    from autotube import research
    items = yt.videos().list(part="snippet,contentDetails", id=vid).execute().get("items", [])
    if not items:
        sys.exit(f"{vid}: not found on this channel's login")
    sn = items[0]["snippet"]
    log.info("%s: '%s' (%s)", vid, sn["title"], items[0]["contentDetails"].get("duration"))
    out = research.ask_json(
        cfg["models"]["writer"],
        "You write YouTube thumbnails for the channel " + cfg["channel"]["name"] + ". Return JSON only.",
        f"TITLE: {sn['title']}\nDESCRIPTION:\n{sn.get('description', '')[:3000]}\n\n"
        "Write the thumbnail text: 1-3 words in ENGLISH CAPITALS that name the subject viewers already know "
        "(a company, product, machine or place in the video) plus one word of tension, like 'WAYMO RECALL', "
        "'TESLA FSD FAIL?', 'ROBOT ARMY?'. It must make a curious 18-35 year old tap it in a feed, and the "
        "video must keep that promise: nothing the title and description do not support. Also give 5 "
        "photo searches for a free photo (Wikimedia Commons) of that subject: the first three specific "
        "(e.g. 'Waymo Jaguar I-Pace'), the last two broad enough to always find something (just the company "
        "or product name, then the kind of machine, e.g. 'Waymo', 'robotaxi').\n"
        'Return JSON: {"thumbnail_text": "...", "thumb_queries": ["...", "...", "...", "...", "..."]}',
        2000, need=("thumbnail_text",))
    text = (out.get("thumbnail_text") or "").strip().upper()
    if not 1 <= len(text.split()) <= 3:
        sys.exit(f"{vid}: unusable thumbnail text {text!r}")
    log.info("%s: thumbnail text '%s', photo searches %s", vid, text, out.get("thumb_queries"))
    return {"youtube": {"en": vid}, "thumbnail_text": text, "topic": sn["title"],
            # find_images only tries three searches: the most specific one, then the two broad ones
            "thumb_queries": [q for i, q in enumerate(out.get("thumb_queries") or []) if i in (0, 3, 4)]}


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    youtube.check_channel(cfg)      # a profile that names its handle is never applied to another channel
    yt = youtube.service()
    setup = cfg.get("setup") or {}  # a channel profile carries its own description, keywords and playlist texts
    if os.environ.get("SETUP_TASK") == "analysis":   # run only the daily analysis and print the report
        from autotube import analysis, sources
        out = analysis.run(cfg, sources.load_history())
        latest = sorted(analysis.REPORTS.glob("2*.md"))
        print(latest[-1].read_text(encoding="utf-8") if latest else "no report written")
        sys.exit(0 if out.get("date") else 1)
    if os.environ.get("SETUP_TASK") == "links":
        sys.exit(0 if fix_links(yt) else 1)
    if os.environ.get("SETUP_TASK") == "thumbs":   # put the custom thumbnail on recent videos (e.g. after the
        if not CHANNEL:                            # channel was phone-verified, which custom thumbnails need)
            sys.exit("thumbs is for channel profiles; DS Cognition Hub thumbnails are set per video above")
        from autotube import sources
        ok = True
        videos = sources.load_history().get("videos", [])[-5:]
        if os.environ.get("VIDEO_ID"):             # one video that is not in the history, e.g. uploaded by hand
            videos = [one_video(cfg, yt, os.environ["VIDEO_ID"].strip())]
        for v in videos:
            vid = next((x for k, x in (v.get("youtube") or {}).items() if "_short" not in k), None)
            text = v.get("thumbnail_text")
            if not vid or not text:
                continue
            try:
                wd = ROOT / "out" / "setup" / vid
                wd.mkdir(parents=True, exist_ok=True)
                queries = v.get("thumb_queries") or [text.split()[0].title()]
                found = visuals.find_images([{"heading": text, "narration": v.get("topic", text),
                                              "image_queries": queries}], wd)
                img = found[0][0] if found and found[0] else None
                cuts = render.presenter_cutouts() if cfg["video"].get("presenter_thumbnail", True) else []
                path = render.thumbnail(text, img, cfg["channel"]["name"], wd / "thumb.jpg",
                                        presenter=cuts[0] if cuts else None,
                                        tricolour=cfg["video"].get("thumbnail_tricolour", True))
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
                log.info("OK   %s thumbnail '%s' (%s)", vid, text, (img or {}).get("page", "no photo found"))
            except Exception as e:  # noqa: BLE001
                ok = False
                log.error("FAIL %s thumbnail: %s", vid, e)
        sys.exit(0 if ok else 1)
    ch = yt.channels().list(part="brandingSettings,snippet", mine=True).execute()["items"][0]
    log.info("channel: %s (%s)", ch["snippet"]["title"], ch["id"])
    results = []

    @step("channel description and keywords")
    def branding():
        chan = dict(ch.get("brandingSettings", {}).get("channel", {}))
        chan["description"] = setup.get("description") or DESCRIPTION
        chan["keywords"] = " ".join(f'"{k}"' if " " in k else k for k in setup.get("keywords") or KEYWORDS)
        chan.setdefault("defaultLanguage", setup.get("language") or "hi")
        yt.channels().update(part="brandingSettings",
                             body={"id": ch["id"], "brandingSettings": {"channel": chan}}).execute()
    results.append(branding())

    @step("channel banner")
    def banner():
        up = yt.channelBanners().insert(
            media_body=MediaFileUpload(str(ASSETS / CHANNEL / "channel_banner.jpg"), mimetype="image/jpeg")).execute()
        cur = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]["brandingSettings"]
        yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": {
            "channel": cur.get("channel", {}), "image": {"bannerExternalUrl": up["url"]}}}).execute()
    if (ASSETS / CHANNEL / "channel_banner.jpg").exists() if CHANNEL else True:   # a profile's banner is optional
        results.append(banner())

    if os.environ.get("SETUP_TASK") == "branding":   # description, keywords and banner only
        log.info("finished: %d ok, %d failed", sum(results), len(results) - sum(results))
        sys.exit(0 if all(results) else 1)

    names = cfg["youtube"].get("playlists") or {}
    ids = {}

    @step("playlists")
    def playlists():
        desc = {"defence": "India और दुनिया की Defence news, पूरे facts और sources के साथ, आसान हिंदी में।",
                "space": "ISRO, NASA, SpaceX और Space की हर बड़ी खबर, पूरे facts और sources के साथ, आसान हिंदी में।"}
        if CHANNEL:
            desc = setup.get("playlist_descriptions") or {}
        mine = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute().get("items", [])
        for it in mine:  # rename playlists created under an earlier title
            key = RENAME.get(it["snippet"]["title"])
            if key and key in names:
                yt.playlists().update(part="snippet", body={"id": it["id"], "snippet": {
                    "title": names[key], "description": desc[key]}}).execute()
                log.info("renamed playlist to %s", names[key])
        # remove empty duplicates (same title) left by an earlier run; the first one found is kept
        mine = yt.playlists().list(part="snippet,contentDetails", mine=True, maxResults=50).execute().get("items", [])
        seen = {}
        for it in sorted(mine, key=lambda x: -x["contentDetails"]["itemCount"]):
            t = it["snippet"]["title"]
            if t in names.values() and t in seen and it["contentDetails"]["itemCount"] == 0:
                yt.playlists().delete(id=it["id"]).execute()
                log.info("deleted empty duplicate playlist %s (%s)", t, it["id"])
            else:
                seen.setdefault(t, it["id"])
        for key, title in names.items():
            ids[key] = seen.get(title) or youtube.ensure_playlist(yt, title, desc.get(key, ""))
            log.info("playlist %s: https://www.youtube.com/playlist?list=%s", key, ids[key])
    results.append(playlists())

    for vid, ch_ in ({} if CHANNEL else VIDEOS).items():   # the per-video fixes below belong to DS Cognition Hub
        if ch_.get("playlist") in ids:
            results.append(step(f"{vid}: add to {ch_['playlist']} playlist")(
                lambda v=vid, c=ch_: youtube.add_to_playlist(yt, ids[c["playlist"]], v))())
        if ch_.get("thumb"):
            def rethumb(v=vid, c=ch_):
                text, queries = c["thumb"]
                wd = ROOT / "out" / "setup" / v
                wd.mkdir(parents=True, exist_ok=True)
                found = visuals.find_images([{"heading": text, "narration": text, "image_queries": queries}], wd)
                img = found[0][0] if found and found[0] else None
                log.info("%s thumbnail image: %s", v, (img or {}).get("page", "none found"))
                cuts = render.presenter_cutouts()
                path = render.thumbnail(text, img, cfg["channel"]["name"], wd / "thumb.jpg",
                                        presenter=cuts[c.get("cut", 0) % len(cuts)] if cuts else None,
                                        variant=c.get("variant", 0))
                yt.thumbnails().set(videoId=v, media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
            results.append(step(f"{vid}: thumbnail")(rethumb)())
        if ch_.get("tags"):
            def retag(v=vid, c=ch_):
                sn = yt.videos().list(part="snippet", id=v).execute()["items"][0]["snippet"]
                lang = sn.get("defaultLanguage") or "hi"
                body = {"id": v, "snippet": {k: sn[k] for k in ("title", "description", "categoryId",
                                                               "defaultLanguage", "defaultAudioLanguage") if k in sn}}
                body["snippet"]["tags"] = youtube._tags(c["tags"], (cfg["youtube"].get("base_tags") or {}).get(lang))
                yt.videos().update(part="snippet", body=body).execute()
            results.append(step(f"{vid}: tags")(retag)())
    log.info("finished: %d ok, %d failed", sum(results), len(results) - sum(results))
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
