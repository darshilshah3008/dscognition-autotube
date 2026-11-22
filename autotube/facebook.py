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


def _retry(what: str, fn, tries: int = 3):
    """Run fn again (waits 60 s, 120 s) when Facebook fails on its side, as Instagram did on 22 Nov 2026."""
    last = None
    for attempt in range(tries):
        if attempt:
            log.warning("facebook %s attempt %d failed (%s); trying again in %ds", what, attempt, last, 60 * attempt)
            time.sleep(60 * attempt)
        try:
            return fn()
        except (RuntimeError, requests.RequestException) as e:
            last = e
    raise RuntimeError(f"facebook {what} failed {tries} times: {last}")


def link_post(message: str, link: str) -> str:
    return _retry("link post", lambda: _link_post_once(message, link))


def reel(video: Path, description: str, publish_at: int | None = None) -> str:
    """A Reel, published now or scheduled; a failed attempt starts again with a fresh upload session."""
    return _retry("reel", lambda: _reel_once(video, description, publish_at))


def _link_post_once(message: str, link: str) -> str:
    """A normal Page post; Facebook builds the preview card from the YouTube link."""
    page, token = _page()
    data = _check(requests.post(f"{GRAPH}/{page}/feed", data={"message": message, "link": link,
                                                             "access_token": token}, timeout=60))
    return data["id"]


def _reel_once(video: Path, description: str, publish_at: int | None = None) -> str:
    """Publish a vertical video as a Reel: start a session, upload the bytes, finish as PUBLISHED, or as
    SCHEDULED for `publish_at` (Unix time, 10 minutes to 29 days ahead)."""
    page, token = _page()
    start = _check(requests.post(f"{GRAPH}/{page}/video_reels",
                                 data={"upload_phase": "start", "access_token": token}, timeout=60))
    vid, url = start["video_id"], start["upload_url"]
    size = video.stat().st_size
    with open(video, "rb") as fh:
        _check(requests.post(url, data=fh, timeout=900, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}))
    finish = {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
              "description": description, "access_token": token}
    if publish_at:
        finish.update(video_state="SCHEDULED", scheduled_publish_time=str(int(publish_at)))
    _check(requests.post(f"{GRAPH}/{page}/video_reels", timeout=120, data=finish))
    return vid


def _commented(object_id: str, link: str) -> bool:
    """True when the Page already left a comment with this link (so a repeated run never posts it twice)."""
    page, token = _page()
    try:
        data = _check(requests.get(f"{GRAPH}/{object_id}/comments", timeout=60, params={
            "fields": "message,from", "limit": 50, "access_token": token}))
    except RuntimeError:
        return False
    return any(link in (c.get("message") or "") and (c.get("from") or {}).get("id") == page
               for c in data.get("data", []))


def comment_due(hist: dict, now: float | None = None) -> int:
    """Scheduled Reels cannot take comments until they are live, so each run adds the full-video link to the
    Reels from earlier runs whose time has passed. Marks them done in the history; returns how many."""
    if not enabled():
        return 0
    now = now or time.time()
    done = 0
    for v in hist.get("videos", []):
        for r in v.get("facebook_scheduled") or []:
            if r.get("commented") or r.get("at", 0) > now - 300:
                continue
            if r.get("at", 0) < now - 14 * 86400:      # too old to matter; stop trying
                r["commented"] = "skipped"
                continue
            msg = f"{r.get('cta') or 'Full video here 👉'} {r['link']}"
            try:
                if _commented(r["reel"], r["link"]) or comment(r["reel"], msg, tries=2):
                    r["commented"] = True
                    done += 1
            except Exception as e:  # noqa: BLE001
                log.warning("facebook comment on scheduled reel %s failed: %s", r.get("reel"), e)
    if done:
        log.info("facebook: link comment added to %d scheduled reel(s)", done)
    return done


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


def share(post_text: str, reel_caption: str, link: str, short: Path | None,
          extras: list[tuple] | None = None) -> dict:
    """Everything for one video. Each step is independent; a failure is logged and the rest still runs.
    `extras`: (video, heading, publish_at) for more Shorts, published as scheduled Reels."""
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
    for video, heading, at in extras or []:
        if not video or not Path(video).exists():
            continue
        try:
            if at - time.time() < 900:      # Facebook needs at least 10 minutes' notice; publish now instead
                vid = reel(Path(video), f"{heading}\n\nFull video: {link}")
                comment(vid, f"Full video here 👉 {link}", tries=4)
                out.setdefault("extra_reels", []).append(vid)
            else:
                vid = reel(Path(video), f"{heading}\n\nFull video: {link}", publish_at=at)
                out.setdefault("scheduled", []).append({"reel": vid, "at": int(at)})
            log.info("facebook reel for '%s' %s", heading, "published" if at - time.time() < 900 else
                     time.strftime("scheduled for %Y-%m-%d %H:%M UTC", time.gmtime(at)))
        except Exception as e:  # noqa: BLE001
            log.warning("facebook reel for '%s' failed: %s", heading, e)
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
