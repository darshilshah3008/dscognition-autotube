"""Freely licensed images (Wikimedia Commons, NASA) with attribution records."""
from __future__ import annotations

import re
import time
from pathlib import Path

from .common import http, log

# file titles that signal joke, merchandise or non-photo images
JUNK = re.compile(r"banana|meme|memento|souvenir|toy\b|lego|cosplay|logo|infographic|diagram|\bmap\b|patch|stamp|"
                  r"coin|poster|cartoon|drawing|screenshot|selfie|cake|costume|t-shirt|mug\b", re.I)
ALLOWED = re.compile(r"^(cc0|cc by(-sa)? ?\d|cc-by(-sa)?-\d|public domain|pd[- ]|pdm)", re.I)


def _clean(html: str) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()
    return re.sub(r"^(Unknown author)+", "Unknown author", t)[:80]


def commons(query: str, n: int = 12) -> list[dict]:
    p = {"action": "query", "format": "json", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
         "gsrnamespace": 6, "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1920}   # a standard Wikimedia thumbnail size; other sizes get rate-limited (429)
    pages = None
    for attempt in range(3):  # Commons rate-limits bursts; back off and retry
        try:
            time.sleep(2.0 * (attempt + 1) ** 2)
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
        title = re.sub(r"^File:|\.[A-Za-z]{3,4}$", "", pg.get("title", ""))
        if JUNK.search(title):
            continue
        out.append({"url": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl", ""),
                    "title": title, "desc": _clean(md.get("ImageDescription", {}).get("value", "")),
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
        if JUNK.search(d.get("title", "")):
            continue
        out.append({"url": href, "page": f"https://images.nasa.gov/details/{d['nasa_id']}",
                    "title": d.get("title", ""), "desc": _clean(d.get("description", "")),
                    "credit": f"{d.get('center', 'NASA')} / NASA (public domain)"})
    return out


def find_images(segments: list[dict], workdir: Path, choose=None, per_segment: int = 3) -> list[list[dict]]:
    """Up to `per_segment` distinct images for each segment ([] = designed background).

    `choose(listing) -> {segment_index: [candidate_index, ...]}` lets a model pick the candidates that
    really show the subject; without it the first candidates are used.
    """
    cands: list[list[dict]] = []
    for seg in segments:
        qs = seg.get("image_queries") or [seg.get("image_query") or seg["heading"]]
        found, seen = [], set()
        for q in qs[:3]:
            for c in commons(q, 8) + (nasa(q, 4) if len(found) < 4 else []):
                if c["url"] not in seen:
                    seen.add(c["url"])
                    found.append(c)
        cands.append(found[:12])
    picks = None
    if choose and any(cands):
        try:
            picks = choose([{"segment": i, "heading": s["heading"], "narration": s["narration"][:300],
                             "candidates": [{"i": k, "title": c["title"], "desc": c["desc"]} for k, c in enumerate(cs)]}
                            for i, (s, cs) in enumerate(zip(segments, cands))])
        except Exception as e:
            log.warning("image chooser failed, using search order: %s", e)
    used, results, sess = set(), [], http()
    pause = 1.5
    for i, cs in enumerate(cands):
        order = [k for k in (picks.get(i) or picks.get(str(i)) or []) if isinstance(k, int) and 0 <= k < len(cs)] \
            if picks is not None else list(range(len(cs)))
        got = []
        for k in order:
            c = cs[k]
            if c["url"] in used or len(got) >= per_segment:
                continue
            try:
                r = None
                url = c["url"]
                # The image host rate-limits bursts (HTTP 429): wait as long as it asks, then fall back to a
                # smaller standard size, which is served from cache far more often.
                for attempt, wait in enumerate((pause, 8.0, 25.0)):
                    time.sleep(wait)
                    r = sess.get(url, timeout=40)
                    if r.status_code != 429:
                        break
                    pause = min(pause + 2.0, 8.0)          # slow down for the rest of the run
                    try:
                        time.sleep(min(float(r.headers.get("Retry-After", 0)), 60.0))
                    except ValueError:
                        pass
                    if attempt == 0:
                        url = url.replace("/1920px-", "/1280px-")
                r.raise_for_status()
                if len(r.content) < 30_000:
                    continue
                path = workdir / f"img_{i:02d}_{len(got)}.jpg"
                path.write_bytes(r.content)
                got.append({**c, "path": str(path)})
                used.add(c["url"])
            except Exception as e:
                log.warning("image download failed: %s", e)
        results.append(got)
        log.info("segment %d images: %d (%s)", i, len(got), "; ".join(g["title"][:40] for g in got) or "designed background")
    # a segment with nothing borrows from its neighbours rather than showing a blank background
    flat = [g for r in results for g in r]
    for i, r in enumerate(results):
        if not r and flat:
            results[i] = [flat[i % len(flat)]]
    return results
