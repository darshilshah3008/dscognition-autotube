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


def credentials():
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
                        client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token")
    # no `scopes=` here: the refresh then returns whatever the login was granted, so adding the analytics
    # permission later (get_youtube_token.py) needs no change in this file
    creds.refresh(Request())
    return creds


def service():
    return build("youtube", "v3", credentials=credentials(), cache_discovery=False)


def check_channel(cfg: dict) -> None:
    """With more than one channel in this repository, a login saved under the wrong secret would publish one
    channel's video on the other. A profile that names its handle is checked against the login first."""
    want = (cfg["channel"].get("handle") or "").lstrip("@").lower()
    if not want:
        return
    items = service().channels().list(part="snippet", mine=True).execute().get("items", [])
    got = [(i["snippet"].get("customUrl") or "").lstrip("@").lower() for i in items]
    if want not in got:
        raise RuntimeError(f"this YouTube login controls {got or 'no channel'}, not @{want}: nothing was uploaded. "
                           "Renew the login with get_youtube_token.py --channel and choose the right channel.")
    log.info("YouTube login checked: @%s", want)


def _clean(s: str) -> str:
    return s.replace("<", "‹").replace(">", "›")


TAG_LIMIT = 490   # YouTube allows 500 characters in total; a tag with a space also costs 2 for its quotes


def _cost(t: str) -> int:
    return len(t) + (2 if " " in t else 0) + 1


def _tags(tags: list[str], base: list[str] | None = None, limit: int | None = None) -> list[str]:
    """Video-specific tags first, then the channel's standing tags, de-duplicated and packed to the limit.
    Room for the standing tags is reserved so they are on every upload.
    `limit` (youtube.max_tags) caps the total number of tags: YouTube's help page says tags play a minimal role
    in discovery, and thirty near-duplicate tags on every upload is one of the marks of a mass-produced channel.
    The script lists its tags most important first, so the cap keeps the most specific ones."""
    def clean(xs):
        seen, out = set(), []
        for t in xs or []:
            t = " ".join(_clean(str(t)).replace(",", " ").split())[:60]
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        return out
    base = clean(base)
    specific = [t for t in clean(tags) if t.lower() not in {b.lower() for b in base}]
    budget = TAG_LIMIT - sum(_cost(b) for b in base)
    room = max(0, int(limit) - len(base)) if limit else len(specific)
    out, used = [], 0
    for t in specific[:room]:
        if used + _cost(t) <= budget:
            out.append(t)
            used += _cost(t)
    return out + base


def ensure_playlist(yt, title: str, description: str = "", privacy: str = "public") -> str:
    """Return the id of the channel's playlist with this title, creating it if it does not exist."""
    req = yt.playlists().list(part="snippet", mine=True, maxResults=50)
    while req is not None:
        resp = req.execute()
        for it in resp.get("items", []):
            if it["snippet"]["title"].strip().lower() == title.strip().lower():
                return it["id"]
        req = yt.playlists().list_next(req, resp)
    made = yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": title, "description": description}, "status": {"privacyStatus": privacy}}).execute()
    log.info("created playlist %s (%s)", title, made["id"])
    return made["id"]


def add_to_playlist(yt, playlist: str, vid: str) -> None:
    req = yt.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50)
    try:
        while req is not None:
            resp = req.execute()
            if any(it["contentDetails"]["videoId"] == vid for it in resp.get("items", [])):
                return
            req = yt.playlistItems().list_next(req, resp)
    except HttpError as e:  # a playlist created seconds ago can briefly be unlistable; it is empty, so just add
        if e.resp.status != 404:
            raise
        time.sleep(3)
    yt.playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()


def video_stats(ids: list[str]) -> dict[str, int]:
    """View counts of our own videos, used as a light signal for topic choice."""
    yt = service()
    out = {}
    for i in range(0, len(ids), 50):
        resp = yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
        for it in resp.get("items", []):
            out[it["id"]] = int(it["statistics"].get("viewCount", 0))
    return out


def post_comment(yt, vid: str, text: str) -> None:
    """Post the channel's own first comment (the owner pins it by hand; the API cannot pin)."""
    yt.commentThreads().insert(part="snippet", body={"snippet": {
        "videoId": vid, "topLevelComment": {"snippet": {"textOriginal": _clean(text)[:1500]}}}}).execute()


def is_public(vid: str) -> bool:
    items = service().videos().list(part="status", id=vid).execute().get("items") or []
    return bool(items) and items[0].get("status", {}).get("privacyStatus") == "public"


def wait_public(vid: str, timeout: int = 900, every: int = 30) -> bool:
    """After a scheduled release, wait until YouTube really shows the video as public (1 unit per check)."""
    end = time.time() + timeout
    while True:
        try:
            if is_public(vid):
                return True
        except Exception as e:  # noqa: BLE001  a failed check is retried
            log.warning("could not read the status of %s: %s", vid, e)
        if time.time() >= end:
            return False
        time.sleep(every)


def add_english(vid: str, title: str, description: str, srt: Path | None) -> None:
    """Give a Hindi video an English title and description (shown to viewers whose YouTube is set to English)
    and an English subtitle track. The English audio track itself can only be attached in Studio."""
    yt = service()
    yt.videos().update(part="localizations", body={"id": vid, "localizations": {
        "en": {"title": _clean(title)[:100], "description": _clean(description)[:4990]}}}).execute()
    if srt and Path(srt).exists():
        yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": "en", "name": "English"}},
                             media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()


def set_thumbnail(yt, vid: str, thumb: Path, waits=(30, 60, 120, 180, 300, 300)) -> bool:
    """Set the custom thumbnail. Right after an upload YouTube often answers 403 "The thumbnail can't be set
    for the specified video" while it is still processing the video, so that is retried for about 16 minutes.
    "doesn't have permissions" means the channel is not phone-verified, and retrying cannot help."""
    for attempt in range(len(waits) + 1):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
            log.info("thumbnail set on %s%s", vid, f" (attempt {attempt + 1})" if attempt else "")
            return True
        except HttpError as e:
            if "permissions" in str(e) or attempt == len(waits):
                log.warning("thumbnail not set on %s (custom thumbnails need a phone-verified channel; "
                            "re-apply with the Channel setup task thumbs): %s", vid, e)
                return False
            log.info("thumbnail not accepted yet on %s (%s); retrying in %ds", vid, e.resp.status, waits[attempt])
            time.sleep(waits[attempt])
    return False


def upload(cfg: dict, video: Path, thumb: Path | None, srt: Path | None, meta: dict, lang: str,
           playlist: bool = True, publish_at: str | None = None) -> str:
    """publish_at (ISO time, UTC): upload as private and let YouTube make it public at that time."""
    yt = service()
    y = cfg["youtube"]
    body = {
        "snippet": {"title": _clean(meta["title"])[:100], "description": _clean(meta["description"])[:4900],
                    "tags": _tags(meta["tags"], (y.get("base_tags") or {}).get(lang), y.get("max_tags")),
                    "categoryId": y["category_id"],
                    "defaultLanguage": lang, "defaultAudioLanguage": lang},
        "status": {"privacyStatus": y["privacy"], "selfDeclaredMadeForKids": y["made_for_kids"],
                   "containsSyntheticMedia": y["contains_synthetic_media"], "embeddable": True},
    }
    if publish_at:
        body["status"].update(privacyStatus="private", publishAt=publish_at)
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

    if thumb is None:  # Shorts: no custom thumbnail, captions or playlist
        return vid
    set_thumbnail(yt, vid, thumb)
    if srt and y.get("upload_captions"):
        try:
            yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": lang,
                                                                   "name": "Hindi" if lang == "hi" else "English"}},
                                 media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
        except HttpError as e:
            log.warning("captions upload failed: %s", e)
    pl = (y.get("playlist_ids") or {}).get(lang)
    name = (y.get("playlists") or {}).get(meta.get("category") or "")
    if playlist:
        try:  # sort into the Defence or Space playlist by the script's category
            if not pl and name:
                pl = ensure_playlist(yt, name)
            if pl:
                add_to_playlist(yt, pl, vid)
        except HttpError as e:
            log.warning("playlist add failed: %s", e)
        ser = (y.get("series") or {}).get(meta.get("series") or "")
        if ser:
            try:  # the topic series: YouTube then plays the next video on the same topic
                spl = ensure_playlist(yt, ser["title"], ser.get("description", ""))
                add_to_playlist(yt, spl, vid)
                log.info("added to series playlist %s", ser["title"])
                pl = spl          # the comment points to the series, the closer match
            except HttpError as e:
                log.warning("series playlist add failed: %s", e)
        if meta.get("comment"):
            more = f"\n\n▶ Playlist: https://www.youtube.com/playlist?list={pl}" if pl else ""
            if publish_at:   # a private (scheduled) video takes no comments: run.py posts it once it is public
                meta["deferred_comment"] = meta["comment"] + more
            else:
                try:
                    post_comment(yt, vid, meta["comment"] + more)
                except HttpError as e:
                    log.warning("first comment failed: %s", e)
    return vid


def post_deferred_comment(vid: str, meta: dict) -> None:
    """The first comment of a scheduled video, posted after the release."""
    if meta.get("deferred_comment"):
        try:
            post_comment(service(), vid, meta.pop("deferred_comment"))
            log.info("first comment posted on %s", vid)
        except HttpError as e:
            log.warning("first comment failed: %s", e)


def sort_into_series(cfg: dict, hist: dict, pick, limit: int = 15) -> int:
    """Put already-published full videos into their topic series once (marked "series_done" in the history).
    pick(title, about) returns a series key or None. Returns how many videos were added."""
    series = (cfg["youtube"].get("series") or {})
    if not series:
        return 0
    yt, added, ids = service(), 0, {}
    for v in hist.get("videos", []):
        if v.get("series_done") or limit <= 0:
            continue
        limit -= 1
        key = v.get("series") or pick(v.get("title") or v.get("topic", ""), (v.get("topic", "") + " " + (v.get("hook") or "")))
        v["series"] = key
        for k, vid in (v.get("youtube") or {}).items():
            if "_short" in k or not key:
                continue
            try:
                if key not in ids:
                    ids[key] = ensure_playlist(yt, series[key]["title"], series[key].get("description", ""))
                add_to_playlist(yt, ids[key], vid)
                added += 1
            except HttpError as e:
                log.warning("series backfill for %s failed: %s", vid, e)
        v["series_done"] = True
    return added
