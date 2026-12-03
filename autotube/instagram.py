"""Post each new Short on Instagram as a Reel, with a short YouTube end card, then add a first comment that
points to the full video.

Uses Meta's Instagram API with Facebook Login (graph.facebook.com + rupload.facebook.com), so the video is uploaded
straight from the file: no public URL is needed. Requirements, all one-time (see README, "Instagram"):
  * the Instagram account is a Professional account (Creator or Business) linked to the Facebook Page;
  * an access token with instagram_basic, instagram_content_publish and instagram_manage_comments
    (plus pages_show_list and pages_read_engagement). A long-lived Page token from the Facebook setup works when
    those permissions were added to it.

Secrets: IG_ACCESS_TOKEN (falls back to FB_PAGE_TOKEN) and IG_USER_ID (if missing, it is looked up from FB_PAGE_ID).
Settings: the `instagram:` section of the channel's config; a channel without it never posts to Instagram.
Every failure is logged and swallowed, so Instagram can never block the YouTube upload or the rest of the run.
"""
from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path

import requests

log = logging.getLogger("autotube.instagram")
API = "v21.0"
GRAPH = f"https://graph.facebook.com/{API}"
MAX_CAPTION = 2200
MAX_HASHTAGS = 5      # Instagram's limit per post and Reel since December 2025 (was 30)


def _token() -> str:
    return (os.environ.get("IG_ACCESS_TOKEN") or os.environ.get("FB_PAGE_TOKEN") or "").strip()


def enabled(cfg: dict) -> bool:
    ig = cfg.get("instagram") or {}
    return bool(ig.get("enabled")) and bool(_token()) and bool(
        os.environ.get("IG_USER_ID") or os.environ.get("FB_PAGE_ID"))


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or "error" in data:
        err = data.get("error") or {}
        # never log the request URL or headers: they carry the access token
        raise RuntimeError(f"Instagram API error {r.status_code}: {err.get('message', r.text[:200])} "
                           f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
    return data


def _auth() -> dict:
    return {"Authorization": f"OAuth {_token()}"}


def user_id() -> str:
    """The Instagram account ID: IG_USER_ID, or the account linked to the Facebook Page."""
    uid = os.environ.get("IG_USER_ID", "").strip()
    if uid:
        return uid
    page = os.environ["FB_PAGE_ID"].strip()
    data = _check(requests.get(f"{GRAPH}/{page}", params={"fields": "instagram_business_account"},
                               headers=_auth(), timeout=60))
    acct = (data.get("instagram_business_account") or {}).get("id")
    if not acct:
        raise RuntimeError("no Instagram Professional account is linked to the Facebook Page "
                           "(Instagram app -> Settings -> Account type and tools / Accounts Center)")
    return acct


# ---------------------------------------------------------------- end card
def end_card(short: Path, cfg: dict, out: Path, seconds: float = 3.0) -> Path:
    """Append a few seconds of 'full video on YouTube' to the Short. Same 1080x1920 frame, silent audio,
    a gentle zoom-in. On any problem the original Short is returned unchanged."""
    from PIL import Image, ImageDraw, ImageFilter

    from . import render

    ig = cfg.get("instagram") or {}
    lines = ig.get("end_card") if isinstance(ig.get("end_card"), dict) else {}   # true/false, or a dict of texts
    headline = lines.get("headline", "पूरा वीडियो देखें")
    badge = lines.get("badge", "YouTube पर")
    handle = lines.get("handle") or ig.get("youtube_handle", "")
    footer = lines.get("footer", "Link in bio")
    SW, SH = 1080, 1920
    try:
        img = Image.new("RGB", (SW, SH), render.NAVY)
        d = ImageDraw.Draw(img)
        for y in range(SH):     # navy gradient, darker at the bottom
            k = y / SH
            d.line([(0, y), (SW, y)], fill=(int(22 - 14 * k), int(38 - 24 * k), int(82 - 48 * k)))

        def centre(y: int, text: str, f, fill, box=None, pad=(36, 18)) -> int:
            b = d.textbbox((0, 0), text, font=f)
            w, h = b[2] - b[0], b[3] - b[1]
            x = (SW - w) // 2
            if box:
                d.rounded_rectangle([x - pad[0], y + b[1] - pad[1], x + w + pad[0], y + b[3] + pad[1]], 22, fill=box)
            d.text((x - b[0], y), text, font=f, fill=fill)
            return y + b[3]

        def fit(text: str, size: int, weight: str = "Bold", room: int = SW - 120):
            """The font at `size`, made smaller until the text fits the frame (longer English lines)."""
            while size > 40:
                f = render.font(size, weight)
                b = d.textbbox((0, 0), text, font=f)
                if b[2] - b[0] <= room:
                    return f
                size -= 4
            return render.font(size, weight)

        centre(230, cfg["channel"]["name"].upper(), render.font(44, "Bold"), render.NAVY, box=render.ACCENT,
               pad=(30, 14))
        centre(450, headline, fit(headline, 110), "white")
        bw, bh = 380, 266                                    # YouTube-style play button with a red glow
        bx, by = (SW - bw) // 2, 720
        glow = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        ImageDraw.Draw(glow).rounded_rectangle([bx - 14, by - 14, bx + bw + 14, by + bh + 14], 80,
                                               fill=(230, 33, 23, 150))
        glow = glow.filter(ImageFilter.GaussianBlur(36))
        img.paste(glow, (0, 0), glow)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([bx, by, bx + bw, by + bh], 72, fill=(230, 33, 23))
        cx, cy = bx + bw // 2 + 12, by + bh // 2
        d.polygon([(cx - 50, cy - 66), (cx - 50, cy + 66), (cx + 70, cy)], fill="white")
        centre(1080, badge, fit(badge, 120, room=SW - 200), render.NAVY, box=(255, 204, 0), pad=(44, 18))
        if handle:
            centre(1330, handle, render.font(62, "Medium"), "white")
        if footer:   # text plus a drawn up-arrow (the font has no arrow glyph)
            arrow = lines.get("arrow", True)
            aw = 56 if arrow else 0
            ff = fit(footer, 72, room=SW - 120 - (aw + 30 if arrow else 0))
            b = d.textbbox((0, 0), footer, font=ff)
            tw = b[2] - b[0]
            x0 = (SW - (tw + (30 + aw if arrow else 0))) // 2
            d.text((x0 - b[0], 1520), footer, font=ff, fill=(255, 204, 0))
            if arrow:
                ax, ay = x0 + tw + 30 + aw // 2, 1520 + (b[1] + b[3]) // 2
                d.polygon([(ax, ay - 38), (ax - 28, ay - 4), (ax + 28, ay - 4)], fill=(255, 204, 0))
                d.rectangle([ax - 10, ay - 6, ax + 10, ay + 34], fill=(255, 204, 0))
        card = out.with_suffix(".png")
        img.save(card)
        frames = int(seconds * 30)
        vf = (f"[1:v]scale={SW * 2}:{SH * 2},zoompan=z='1+0.0007*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d={frames}:s={SW}x{SH}:fps=30,fade=t=in:st=0:d=0.35,setsar=1,format=yuv420p[c];"
              f"[0:v]fps=30,scale={SW}:{SH},setsar=1,format=yuv420p[m];"
              "[0:a]aresample=44100,aformat=channel_layouts=stereo[ma];"
              "[m][ma][c][2:a]concat=n=2:v=1:a=1[v][a]")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(short), "-i", str(card),
                        "-f", "lavfi", "-t", str(seconds), "-i", "anullsrc=r=44100:cl=stereo",
                        "-filter_complex", vf, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", str(out)], check=True)
        card.unlink(missing_ok=True)
        return out
    except Exception as e:  # noqa: BLE001  the Reel still goes out, just without the card
        log.warning("instagram end card skipped: %s", e)
        return short


# ---------------------------------------------------------------- caption
def caption(cfg: dict, text: str, tags: list[str]) -> str:
    """The Reel caption: the hook, the YouTube line, then hashtags (Instagram allows at most 5 since Dec 2025).
    instagram.story_hashtags: how many of the story's own tags come first; the channel's niche tags fill the rest."""
    ig = cfg.get("instagram") or {}
    cta = ig.get("caption_cta", "▶️ Full explainer on YouTube: {handle} (link in bio) 🔔 Subscribe!")
    cta = cta.format(handle=ig.get("youtube_handle", ""), channel=cfg["channel"]["name"]).strip()
    seen, hashtags = set(), []
    story = list(tags)[:int(ig.get("story_hashtags", len(tags)))]
    for t in story + list(ig.get("hashtags") or []):
        word = str(t).lstrip("#")   # "china space" -> ChinaSpace; "IndianDefence" and "CNSA" keep their capitals
        word = "".join(w[:1].upper() + w[1:] for w in word.split()) if " " in word else word
        h = "#" + "".join(ch for ch in word if ch.isalnum())
        if len(h) > 2 and h.lower() not in seen:
            seen.add(h.lower())
            hashtags.append(h)
    hashtags = hashtags[:min(MAX_HASHTAGS, int(ig.get("max_hashtags", 12)))]
    body = f"{text.strip()}\n\n{cta}"
    full = f"{body}\n\n{' '.join(hashtags)}".strip()
    return full if len(full) <= MAX_CAPTION else body[:MAX_CAPTION]


# ---------------------------------------------------------------- publishing
def reel(video: Path, text: str, share_to_feed: bool = True, wait_s: int = 600, tries: int = 3) -> str:
    """Publish a Reel, starting again with a fresh container when Instagram fails on its side
    (e.g. 22 Nov 2026: "ProcessingFailedError: Request processing failed"). Returns the media ID."""
    last = None
    for attempt in range(tries):
        if attempt:
            wait = 60 * attempt
            log.warning("instagram reel attempt %d failed (%s); trying again in %ds", attempt, last, wait)
            time.sleep(wait)
        try:
            return _reel_once(video, text, share_to_feed, wait_s)
        except (RuntimeError, requests.RequestException) as e:
            last = e
    raise RuntimeError(f"instagram reel failed {tries} times: {last}")


def _reel_once(video: Path, text: str, share_to_feed: bool = True, wait_s: int = 600) -> str:
    """Create a resumable Reels container, upload the file, wait for processing, publish. Returns the media ID."""
    uid = user_id()
    box = _check(requests.post(f"{GRAPH}/{uid}/media", headers=_auth(), timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": text,
        "share_to_feed": "true" if share_to_feed else "false"}))
    cid = box["id"]
    uri = box.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{API}/{cid}"
    size = video.stat().st_size
    with open(video, "rb") as fh:
        _check(requests.post(uri, data=fh, timeout=900, headers={
            **_auth(), "offset": "0", "file_size": str(size), "Content-Type": "application/octet-stream"}))
    deadline = time.time() + wait_s
    status = ""
    while time.time() < deadline:
        time.sleep(15)
        info = _check(requests.get(f"{GRAPH}/{cid}", params={"fields": "status_code,status"},
                                   headers=_auth(), timeout=60))
        status = info.get("status_code", "")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {info.get('status') or status}")
    else:
        raise RuntimeError(f"Instagram still processing after {wait_s}s (last status {status or 'unknown'})")
    pub = _check(requests.post(f"{GRAPH}/{uid}/media_publish", headers=_auth(), timeout=120,
                               data={"creation_id": cid}))
    return pub["id"]


def comment(media_id: str, message: str, tries: int = 5) -> bool:
    last = None
    for attempt in range(tries):
        time.sleep(15 if attempt else 20)
        try:
            _check(requests.post(f"{GRAPH}/{media_id}/comments", headers=_auth(), timeout=60,
                                 data={"message": message}))
            return True
        except RuntimeError as e:
            last = e
    log.warning("instagram comment not posted: %s", last)
    return False


def permalink(media_id: str) -> str | None:
    try:
        return _check(requests.get(f"{GRAPH}/{media_id}", params={"fields": "permalink"}, headers=_auth(),
                                   timeout=60)).get("permalink")
    except Exception:  # noqa: BLE001
        return None


def share(cfg: dict, short: Path | None, text: str, tags: list[str], link: str, workdir: Path,
          question: str = "") -> dict:
    """Everything for one video. Returns what was posted; never raises.
    question: the viewers' question (the same one as the YouTube first comment), used by {question} in
    instagram.comment; links in Instagram comments are not clickable, so a question starts more conversation."""
    out: dict = {}
    if not enabled(cfg) or not short or not Path(short).exists():
        return out
    ig = cfg.get("instagram") or {}
    try:
        video = Path(short)
        if ig.get("end_card", True) is not False:
            video = end_card(video, cfg, Path(workdir) / "instagram_reel.mp4")
        cap = caption(cfg, text, tags)
        out["reel"] = reel(video, cap, share_to_feed=ig.get("share_to_feed", True))
        out["permalink"] = permalink(out["reel"])
        log.info("instagram reel published (%s) %s", out["reel"], out["permalink"] or "")
        msg = ig.get("comment", "▶️ Full video on YouTube: {link}").format(
            link=link, handle=ig.get("youtube_handle", ""), channel=cfg["channel"]["name"],
            question=(question or "").strip()).strip()
        if msg.strip():
            out["comment"] = comment(out["reel"], msg)
    except Exception as e:  # noqa: BLE001
        log.warning("instagram reel failed: %s", e)
        out["error"] = str(e)[:300]
    return out


def check() -> dict:
    """Confirm the token works and which account it will post to (no posting)."""
    uid = user_id()
    me = _check(requests.get(f"{GRAPH}/{uid}", params={"fields": "username,name,followers_count,media_count"},
                             headers=_auth(), timeout=60))
    lim = _check(requests.get(f"{GRAPH}/{uid}/content_publishing_limit", params={"fields": "quota_usage,config"},
                              headers=_auth(), timeout=60))
    return {"ig_user_id": uid, **me, "publishing_limit": (lim.get("data") or [{}])[0]}


if __name__ == "__main__":   # python -m autotube.instagram --check | --end-card short.mp4
    import argparse
    import json

    from .common import load_config, setup_logging

    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="verify the secrets and show the target account")
    ap.add_argument("--end-card", metavar="MP4", help="write MP4 with the end card added (local preview)")
    ap.add_argument("--post", metavar="MP4", help="post this Short as a Reel now (end card, caption, link comment)")
    ap.add_argument("--text", default="", help="with --post: the caption text (hashtags are added)")
    ap.add_argument("--tags", default="", help="with --post: comma-separated hashtags without #")
    ap.add_argument("--link", default="", help="with --post: the full YouTube video link for the comment")
    ap.add_argument("--question", default="", help="with --post: the viewers' question for the first comment")
    a = ap.parse_args()
    setup_logging()
    cfg = load_config()
    if a.post:
        res = share(cfg, Path(a.post), a.text, [t.strip() for t in a.tags.split(",") if t.strip()], a.link,
                    Path(a.post).parent, question=a.question)
        print(json.dumps(res, indent=2))
        if not res.get("reel"):
            raise SystemExit("instagram reel was not published")
    if a.end_card:
        src = Path(a.end_card)
        print(end_card(src, cfg, src.with_name(src.stem + "_endcard.mp4")))
    if a.check:
        print(json.dumps(check(), indent=2))
