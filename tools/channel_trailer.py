"""Upload a channel's trailer (assets/trailer/<channel>.mp4) and set it as the video new visitors see.

Run by the "Channel trailer" workflow, never by the daily run. The clip is the founder's HeyGen avatar and cloned
voice, so it is uploaded with YouTube's AI-use flag and the description says so. Subscribers are not notified.

    AUTOTUBE_CHANNEL=edge python tools/channel_trailer.py            # upload, then set as trailer
    AUTOTUBE_CHANNEL=edge VIDEO_ID=abc123 python tools/channel_trailer.py   # only set an existing video
"""
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from googleapiclient.http import MediaFileUpload  # noqa: E402

from autotube import youtube  # noqa: E402
from autotube.common import CHANNEL, ROOT, load_config, setup_logging  # noqa: E402

log = logging.getLogger("trailer")


def main() -> None:
    setup_logging()
    cfg = load_config()
    t = (cfg.get("setup") or {}).get("trailer") or {}
    clip = ROOT / "assets" / "trailer" / f"{CHANNEL or 'ds'}.mp4"
    vid = os.environ.get("VIDEO_ID", "").strip()
    if not vid and (not clip.exists() or not t.get("title")):
        raise SystemExit(f"need {clip} and setup.trailer.title in this channel's settings")
    youtube.check_channel(cfg)          # stop if the login is for another channel
    yt = youtube.service()
    if not vid:
        lang = (cfg.get("setup") or {}).get("language") or "en"
        body = {"snippet": {"title": t["title"][:100], "description": t.get("description", "")[:4900],
                            "tags": t.get("tags") or [], "categoryId": cfg["youtube"]["category_id"],
                            "defaultLanguage": lang, "defaultAudioLanguage": lang},
                "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": True, "embeddable": True}}
        resp = yt.videos().insert(part="snippet,status", body=body, notifySubscribers=False,
                                  media_body=MediaFileUpload(str(clip), mimetype="video/mp4", resumable=True)).execute()
        vid = resp["id"]
        log.info("uploaded https://youtu.be/%s (%s)", vid, resp["status"]["privacyStatus"])
    ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
    chan = dict(ch.get("brandingSettings", {}).get("channel", {}))
    chan["unsubscribedTrailer"] = vid
    yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": {"channel": chan}}).execute()
    log.info("channel trailer for new visitors set to %s", vid)


if __name__ == "__main__":
    main()
