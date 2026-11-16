"""Freely licensed images (Wikimedia Commons, NASA) with attribution records."""
from __future__ import annotations

import re
import time
from pathlib import Path

from .common import http, log

ALLOWED = re.compile(r"^(cc0|cc by(-sa)? ?\d|cc-by(-sa)?-\d|public domain|pd[- ]|pdm)", re.I)


def _clean(html: str) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()
    return re.sub(r"^(Unknown author)+", "Unknown author", t)[:80]


def commons(query: str, n: int = 12) -> list[dict]:
    p = {"action": "query", "format": "json", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
         "gsrnamespace": 6, "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 2200}
    pages = None
    for attempt in range(3):  # Commons rate-limits bursts; back off and retry
        try:
            time.sleep(1.5 * (attempt + 1))
            r = http().get("https://commons.wikimedia.org/w/api.php", params=p, timeout=25)
            pages = r.json().get("query", {}).get("pages", {})
            break
        except Exception as e:
            log.warning("commons search failed (attempt %d): %s", attempt + 1, e)
    if pages is None:
        return []
    out = []
    for pg in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        ii = (pg.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "")
        if not ALLOWED.match(lic) or re.search(r"\b(nc|nd)\b", lic, re.I):
            continue
        if ii.get("width", 0) < 1000 or ii.get("width", 0) < ii.get("height", 1) * 1.1:  # want landscape, large
            continue
        out.append({"url": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl", ""),
                    "credit": f"{_clean(md.get('Artist', {}).get('value', '')) or 'Unknown'} / Wikimedia Commons, {lic}"})
    return out


def nasa(query: str, n: int = 8) -> list[dict]:
    try:
        items = http().get("https://images-api.nasa.gov/search", params={"q": query, "media_type": "image"},
                           timeout=25).json()["collection"]["items"][:n]
    except Exception as e:
        log.warning("nasa search failed: %s", e)
        return []
    out = []
    for it in items:
        if not it.get("links"):
            continue
        d = it["data"][0]
        href = it["links"][0]["href"].replace("~thumb", "~large")
        out.append({"url": href, "page": f"https://images.nasa.gov/details/{d['nasa_id']}",
                    "credit": f"{d.get('center', 'NASA')} / NASA (public domain)"})
    return out


def find_images(segments: list[dict], workdir: Path) -> list[dict | None]:
    """One distinct image per segment where possible; None = designed background."""
    used, results = set(), []
    s = http()
    for i, seg in enumerate(segments):
        q = seg.get("image_query") or seg["heading"]
        pick = None
        for cand in commons(q) + nasa(q) + commons(" ".join(q.split()[:2])):
            if cand["url"] in used:
                continue
            try:
                r = s.get(cand["url"], timeout=40)
                r.raise_for_status()
                if len(r.content) < 30_000:
                    continue
                path = workdir / f"img_{i:02d}.jpg"
                path.write_bytes(r.content)
                pick = {**cand, "path": str(path)}
                used.add(cand["url"])
                break
            except Exception as e:
                log.warning("image download failed: %s", e)
        if pick is None and results:  # reuse a previous image rather than nothing
            pick = next((r for r in reversed(results) if r), None)
        results.append(pick)
        log.info("segment %d image: %s", i, pick["credit"] if pick else "designed background")
    return results
