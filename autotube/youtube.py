"""YouTube Data API v3 upload (video, thumbnail, captions, playlist)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from .common import log

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl"]


def service():
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
                        client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token",
                        scopes=SCOPES)
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _clean(s: str) -> str:
    return s.replace("<", "‹").replace(">", "›")


def _tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for t in tags:
        t = _clean(t).replace(",", " ").strip()[:60]
        if t and total + len(t) + 2 <= 480:
            out.append(t)
            total += len(t) + 2
    return out


def upload(cfg: dict, video: Path, thumb: Path, srt: Path | None, meta: dict, lang: str) -> str:
    yt = service()
    y = cfg["youtube"]
    body = {
        "snippet": {"title": _clean(meta["title"])[:100], "description": _clean(meta["description"])[:4900],
                    "tags": _tags(meta["tags"]), "categoryId": y["category_id"],
                    "defaultLanguage": lang, "defaultAudioLanguage": lang},
        "status": {"privacyStatus": y["privacy"], "selfDeclaredMadeForKids": y["made_for_kids"],
                   "containsSyntheticMedia": y["contains_synthetic_media"], "embeddable": True},
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=16 * 1024 * 1024, resumable=True,
                                                        mimetype="video/mp4"))
    resp, retries = None, 0
    while resp is None:
        try:
            status, resp = req.next_chunk()
            if status:
                log.info("upload %d%%", int(status.progress() * 100))
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and retries < 6:
                retries += 1
                time.sleep(2 ** retries)
                continue
            raise
    vid = resp["id"]
    log.info("uploaded https://youtu.be/%s (%s)", vid, resp.get("status", {}).get("privacyStatus"))

    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
    except HttpError as e:  # needs a phone-verified channel
        log.warning("thumbnail not set (verify your channel phone number to enable custom thumbnails): %s", e)
    if srt and y.get("upload_captions"):
        try:
            yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": lang,
                                                                   "name": "Hindi" if lang == "hi" else "English"}},
                                 media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
        except HttpError as e:
            log.warning("captions upload failed: %s", e)
    pl = (y.get("playlist_ids") or {}).get(lang)
    if pl:
        try:
            yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pl,
                                      "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
        except HttpError as e:
            log.warning("playlist add failed: %s", e)
    return vid
