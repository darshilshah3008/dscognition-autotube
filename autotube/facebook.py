"""Share each new video on the channel's Facebook Page: a link post, the Short as a Reel, and a comment
on the Reel that carries the clickable link (links in Reel captions are not clickable).

Needs two repository secrets, FB_PAGE_ID and FB_PAGE_TOKEN (a long-lived Page access token with
pages_manage_posts, pages_read_engagement and pages_manage_engagement). Without them every function is a
no-op, so the pipeline works the same with or without Facebook. See README, "Facebook Page".
"""
import logging
import os
import time
from pathlib import Path

import requests

log = logging.getLogger("autotube.facebook")
GRAPH = "https://graph.facebook.com"


def enabled() -> bool:
    return bool(os.environ.get("FB_PAGE_ID") and os.environ.get("FB_PAGE_TOKEN"))


_PAGE_TOKEN: str | None = None


def _page() -> tuple[str, str]:
    """(page id, Page access token). FB_PAGE_TOKEN may be a Page token or a user / system-user token with access
    to the Page (e.g. a never-expiring system-user token from Business Settings); the latter is exchanged once for
    the Page's own token, which is what posting as the Page needs."""
    global _PAGE_TOKEN
    page, token = os.environ["FB_PAGE_ID"].strip(), os.environ["FB_PAGE_TOKEN"].strip()
    if _PAGE_TOKEN is None:
        _PAGE_TOKEN = token
        try:
            r = requests.get(f"{GRAPH}/{page}", params={"fields": "access_token", "access_token": token}, timeout=60)
            _PAGE_TOKEN = (r.json() or {}).get("access_token") or token
        except Exception:  # noqa: BLE001  keep the token as given
            pass
    return page, _PAGE_TOKEN


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or "error" in data:
        err = data.get("error") or {}
        # never log the request URL: it can contain the access token
        raise RuntimeError(f"Facebook API error {r.status_code}: {err.get('message', r.text[:200])} "
                           f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
    return data


def link_post(message: str, link: str) -> str:
    """A normal Page post; Facebook builds the preview card from the YouTube link."""
    page, token = _page()
    data = _check(requests.post(f"{GRAPH}/{page}/feed", data={"message": message, "link": link,
                                                             "access_token": token}, timeout=60))
    return data["id"]


def reel(video: Path, description: str) -> str:
    """Publish a vertical video as a Reel: start a session, upload the bytes, finish as PUBLISHED."""
    page, token = _page()
    start = _check(requests.post(f"{GRAPH}/{page}/video_reels",
                                 data={"upload_phase": "start", "access_token": token}, timeout=60))
    vid, url = start["video_id"], start["upload_url"]
    size = video.stat().st_size
    with open(video, "rb") as fh:
        _check(requests.post(url, data=fh, timeout=900, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}))
    _check(requests.post(f"{GRAPH}/{page}/video_reels", timeout=120, data={
        "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
        "description": description, "access_token": token}))
    return vid


def comment(object_id: str, message: str, tries: int = 6) -> bool:
    """Comment as the Page. A Reel takes a while to process, so retry until it accepts comments."""
    _, token = _page()
    last = None
    for attempt in range(tries):
        time.sleep(20 if attempt else 30)
        try:
            _check(requests.post(f"{GRAPH}/{object_id}/comments", data={"message": message, "access_token": token},
                                 timeout=60))
            return True
        except RuntimeError as e:
            last = e
    log.warning("facebook comment not posted: %s", last)
    return False


def share(post_text: str, reel_caption: str, link: str, short: Path | None) -> dict:
    """Everything for one video. Each step is independent; a failure is logged and the rest still runs."""
    out = {}
    if not enabled():
        return out
    try:
        out["post"] = link_post(post_text, link)
        log.info("facebook link post published (%s)", out["post"])
    except Exception as e:  # noqa: BLE001
        log.warning("facebook link post failed: %s", e)
    if short and Path(short).exists():
        try:
            out["reel"] = reel(Path(short), reel_caption)
            log.info("facebook reel published (%s)", out["reel"])
            out["reel_comment"] = comment(out["reel"], f"Full video here 👉 {link}")
        except Exception as e:  # noqa: BLE001
            log.warning("facebook reel failed: %s", e)
    return out


def check() -> dict:
    """Which Page the secrets point at and whether the token can post as it. Never prints a token."""
    if not enabled():
        return {"enabled": False, "note": "FB_PAGE_ID or FB_PAGE_TOKEN is not set"}
    page, token = os.environ["FB_PAGE_ID"].strip(), os.environ["FB_PAGE_TOKEN"].strip()
    data = _check(requests.get(f"{GRAPH}/{page}", timeout=60, params={
        "fields": "id,name,link,followers_count,access_token", "access_token": token}))
    can_post = bool(data.pop("access_token", None))
    return {**data, "can_post_as_page": can_post}


if __name__ == "__main__":
    import json
    import sys

    if "--check" in sys.argv:
        print(json.dumps(check(), ensure_ascii=False, indent=2))
