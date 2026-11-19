"""Topic discovery from RSS feeds + article text extraction + publish history."""
from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qs, urlparse
from datetime import datetime, timedelta, timezone

import feedparser
import trafilatura
from rapidfuzz import fuzz

from .common import STATE, http, log

HISTORY = STATE / "history.json"


# ---------------------------------------------------------------- history
def load_history() -> dict:
    if HISTORY.exists():
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    return {"videos": [], "used_urls": [], "used_evergreen": []}


def save_history(h: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(h, ensure_ascii=False, indent=2), encoding="utf-8")


def already_covered(title: str, h: dict) -> bool:
    return any(fuzz.token_set_ratio(title.lower(), v["topic"].lower()) >= 80 for v in h["videos"][-120:])


# ---------------------------------------------------------------- feeds
def real_url(link: str) -> str:
    """Google Alerts feeds wrap every link as google.com/url?...&url=<article>; return the article address."""
    u = urlparse(link or "")
    if u.netloc.endswith("google.com") and u.path == "/url":
        inner = parse_qs(u.query).get("url") or parse_qs(u.query).get("q")
        if inner:
            return inner[0]
    return link or ""


def fetch_candidates(cfg: dict, hours: int = 48) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    kws = [k.lower() for k in cfg["relevance_keywords"]]
    block = [k.lower() for k in cfg.get("exclude_keywords") or []]   # search-style feeds bring off-topic matches
    seen_titles = set()
    s = http()
    out = []
    for f in cfg["feeds"]:
        try:
            r = s.get(f["url"], timeout=25)
            r.raise_for_status()
            feed = feedparser.parse(r.content)
        except Exception as e:  # one bad feed must not stop the run
            log.warning("feed failed %s: %s", f["name"], e)
            continue
        for e in feed.entries[:60]:
            ts = e.get("published_parsed") or e.get("updated_parsed")
            when = datetime.fromtimestamp(time.mktime(ts), timezone.utc) if ts else None
            if when and when < cutoff:
                continue
            title = re.sub(r"<[^>]+>", "", e.get("title", "")).strip()
            text = f"{title} {e.get('summary', '')}".lower()
            score = sum(1 for k in kws if k in text)
            if score == 0:
                continue
            if block:
                key = re.sub(r"\W+", " ", title.lower()).strip()[:70]
                if any(k in text for k in block) or key in seen_titles:   # also drops the same story from two feeds
                    continue
                seen_titles.add(key)
            out.append({
                "title": e.get("title", "").strip() if not block else title,
                "url": real_url(e.get("link", "")),
                "summary": re.sub(r"<[^>]+>|\s+", " ", e.get("summary", "")).strip()[:600],
                "feed": f["name"], "tier": f["tier"], "score": score + (2 if f["tier"] == "official" else 0),
                "published": when.isoformat() if when else "",
            })
    out.sort(key=lambda c: c["score"], reverse=True)
    log.info("%d relevant candidates", len(out))
    return out


def fetch_article(url: str) -> str:
    """Full article text (empty string if paywalled/blocked)."""
    try:
        r = http().get(url, timeout=30)
        r.raise_for_status()
        txt = trafilatura.extract(r.text, include_comments=False, include_tables=True, favor_precision=True)
        return (txt or "").strip()
    except Exception as e:
        log.warning("article fetch failed %s: %s", url, e)
        return ""
