"""Freely licensed images (Wikimedia Commons, NASA) with attribution records."""
from __future__ import annotations

import os
import re
import subprocess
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


def commons(query: str, n: int = 12, landscape: bool = True) -> list[dict]:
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
        if ii.get("width", 0) < 1000 or (landscape and ii.get("width", 0) < ii.get("height", 1) * 1.1):
            continue   # want large and landscape; a portrait of a person (autotube/person.py) may be upright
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


def _download(c: dict, path: Path, sess, state: dict) -> dict | None:
    """Save one candidate; None when it cannot be used. `state["pause"]` is shared so a slow host stays slow."""
    try:
        r = None
        url = c["url"]
        # The image host rate-limits bursts (HTTP 429): wait as long as it asks, then fall back to a
        # smaller standard size, which is served from cache far more often.
        for attempt, wait in enumerate((state["pause"], 8.0, 25.0)):
            time.sleep(wait)
            r = sess.get(url, timeout=40)
            if r.status_code != 429:
                break
            state["pause"] = min(state["pause"] + 2.0, 8.0)          # slow down for the rest of the run
            try:
                time.sleep(min(float(r.headers.get("Retry-After", 0)), 60.0))
            except ValueError:
                pass
            if attempt == 0:
                url = url.replace("/1920px-", "/1280px-")
        r.raise_for_status()
        if len(r.content) < 30_000:
            return None
        path.write_bytes(r.content)
        return {**c, "path": str(path)}
    except Exception as e:  # noqa: BLE001
        log.warning("image download failed: %s", e)
        return None


# title words that name no product, so a photo that shares only these is not a photo of the subject
_PLAIN = set("""a an and are as at by can do does explained fit fits for from guide how in into inside is it local
model models new of on or real run running runs that the to vs what where which why will with without work works your
ai app apps board boards chip chips computer data device devices edge fast free gb hardware language laptop llm llms
machine machines memory microcontroller microcontrollers mini nano offline open own phone pro ram software speech
super tb tops ultra max plus speed vision""".split())


def name_words(text: str) -> set[str]:
    """The words of a title that name the subject: 'How to Fit an 8B Model on a Jetson Orin Nano Super' gives
    jetson and orin. Plain words, sizes and numbers are left out."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9+.-]{2,}", text or "")
    return {w.lower().strip(".-") for w in words if (w[0].isupper() or any(ch.isdigit() for ch in w))
            and w.lower().strip(".-") not in _PLAIN}


def shorter_searches(name: str) -> list[str]:
    """'Nvidia Jetson Orin Nano' gives itself, then 'Nvidia Jetson Orin' and 'Nvidia Jetson'. On 31 Dec 2026 the
    first had three files on Commons, all of another maker's box, and 'Nvidia Jetson' had 27."""
    w = (name or "").split()
    return [" ".join(w[:n]) for n in range(len(w), min(len(w), 2) - 1, -1) if n]


def distinct(images: list[list[dict]], clips: list[list[dict]] | None = None) -> int:
    """How many different pictures and source clips the video shows. A borrowed still is counted once."""
    return len({g["path"] for seg in images for g in seg}) + sum(1 for c in clips or [] if c)


def _wide_images(workdir: Path, empty: list[int], used: set, sess, state: dict, searches: list[str], choose,
                 must_name: set[str], enough: int) -> dict[int, list[dict]]:
    """Second search, wider, for the segments that got nothing. A picture found here may show a relative of the
    subject (an earlier board of the same family), so its own title is shown on screen beside the credit."""
    pool, seen = [], set(used)
    for q in searches[:8]:
        for c in commons(q, 12):
            if c["url"] not in seen:
                seen.add(c["url"])
                pool.append(c)
        if len(pool) >= 30:
            break
    if not pool:
        log.info("wider picture search found nothing: %s", "; ".join(searches[:8]))
        return {}
    order: list[int] = []
    try:
        order = [k for k in choose([{"i": k, "title": c["title"], "desc": c["desc"]} for k, c in enumerate(pool)])
                 if isinstance(k, int) and 0 <= k < len(pool)]
    except Exception as e:  # noqa: BLE001
        log.warning("wider picture choice failed: %s", e)
    order = list(dict.fromkeys(order))
    if len(order) < enough and must_name:      # guides only: the best results that carry the device's own name
        order += [k for k, c in enumerate(pool) if k not in order
                  and must_name & set(re.findall(r"[a-z0-9+.-]+", c["title"].lower()))]
    out: dict[int, list[dict]] = {i: [] for i in empty}
    want, n = min(max(2 * len(empty), enough), 14), 0
    for k in order:
        if n >= want:
            break
        c = pool[k]
        name = re.sub(r"\s*\(\d{6,}\)\s*$", "", c["title"]).replace("_", " ").strip()
        i = empty[n % len(empty)]                 # one each first, then a second round
        got = _download({**c, "credit": f"Shown: {name[:48]} | {c['credit']}"}, workdir / f"img_{i:02d}_w{n}.jpg",
                        sess, state)
        if got:
            out[i].append(got)
            used.add(c["url"])
            n += 1
    log.info("wider picture search: %d candidates, %d used", len(pool), n)
    return out


def find_images(segments: list[dict], workdir: Path, choose=None, per_segment: int = 3, wider=None,
                choose_wide=None, must_name: set[str] | None = None, enough: int = 4) -> list[list[dict]]:
    """Up to `per_segment` distinct images for each segment ([] = designed background).

    `choose(listing) -> {segment_index: [candidate_index, ...]}` lets a model pick the candidates that
    really show the subject; without it the first candidates are used.
    Segments left empty get a second, wider search: `wider() -> [search, ...]` and `choose_wide(listing) ->
    [candidate_index, ...]`. `must_name` (guides) lets results carrying one of these words stand in when fewer
    than `enough` were chosen.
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
    log.info("picture candidates per segment: %s", [len(c) for c in cands])
    picks = None
    if choose and any(cands):
        try:
            picks = choose([{"segment": i, "heading": s["heading"], "narration": s["narration"][:300],
                             "candidates": [{"i": k, "title": c["title"], "desc": c["desc"]} for k, c in enumerate(cs)]}
                            for i, (s, cs) in enumerate(zip(segments, cands))])
        except Exception as e:
            log.warning("image chooser failed, using search order: %s", e)
    used, results, sess, state = set(), [], http(), {"pause": 1.5}
    for i, cs in enumerate(cands):
        order = [k for k in (picks.get(i) or picks.get(str(i)) or []) if isinstance(k, int) and 0 <= k < len(cs)] \
            if picks is not None else list(range(len(cs)))
        got = []
        for k in order:
            c = cs[k]
            if c["url"] in used or len(got) >= per_segment:
                continue
            im = _download(c, workdir / f"img_{i:02d}_{len(got)}.jpg", sess, state)
            if im:
                got.append(im)
                used.add(c["url"])
        results.append(got)
        log.info("segment %d images: %d (%s)", i, len(got), "; ".join(g["title"][:40] for g in got) or "none yet")
    empty = [i for i, r in enumerate(results) if not r]
    if empty and wider and choose_wide:
        try:
            for i, got in _wide_images(workdir, empty, used, sess, state, wider(), choose_wide, must_name or set(),
                                       enough).items():
                results[i] = got
        except Exception as e:  # noqa: BLE001
            log.warning("wider picture search skipped: %s", e)
    # A segment with nothing borrows rather than showing a blank background, and it borrows from the NEAREST segment
    # that has pictures (the one before first): that is the same part of the story. Picking by position in the whole
    # list put an IIT Kharagpur sign under a segment about a Bosch job (29 Dec 2026).
    have = [i for i, r in enumerate(results) if r]
    for i, r in enumerate(list(results)):
        if not r and have:
            near = min(have, key=lambda j: (abs(j - i), j > i))
            results[i] = [results[near][(i + abs(near - i)) % len(results[near])]]
    return results


# ------------------------------------------------------------------ moving footage
TALK = re.compile(r"interview|press conference|briefing|podcast|news conference|panel|speech|remarks|q&a|"
                  r"teleconference|town hall|lecture|webinar|trailer|promo|episode|\blive\b", re.I)


def nasa_videos(query: str, n: int = 4) -> list[dict]:
    """NASA footage is public domain. The file is resolved only when a clip is actually chosen."""
    try:
        items = http().get("https://images-api.nasa.gov/search", params={"q": query, "media_type": "video"},
                           timeout=25).json()["collection"]["items"][:n * 3]
    except Exception as e:
        log.warning("nasa video search failed: %s", e)
        return []
    out = []
    for it in items:
        d = it["data"][0]
        if TALK.search(d.get("title", "")) or JUNK.search(d.get("title", "")):
            continue
        out.append({"src": "nasa", "id": d["nasa_id"], "page": f"https://images.nasa.gov/details/{d['nasa_id']}",
                    "title": d.get("title", ""), "desc": _clean(d.get("description", "")),
                    "credit": f"{d.get('center', 'NASA')} / NASA (public domain)"})
    return out[:n]


def commons_videos(query: str, n: int = 4) -> list[dict]:
    p = {"action": "query", "format": "json", "generator": "search", "gsrsearch": f"{query} filetype:video",
         "gsrnamespace": 6, "gsrlimit": n * 2, "prop": "videoinfo",
         "viprop": "url|derivatives|extmetadata|size"}
    try:
        time.sleep(2.0)
        pages = http().get("https://commons.wikimedia.org/w/api.php", params=p, timeout=25).json() \
            .get("query", {}).get("pages", {})
    except Exception as e:
        log.warning("commons video search failed: %s", e)
        return []
    out = []
    for pg in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        vi = (pg.get("videoinfo") or [{}])[0]
        md = vi.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "")
        if not ALLOWED.match(lic) or re.search(r"\b(nc|nd)\b", lic, re.I):
            continue
        dur = float(vi.get("duration") or 0)
        if not 5 <= dur <= 1500 or vi.get("width", 0) < 640 or vi.get("width", 0) < vi.get("height", 1):
            continue
        title = re.sub(r"^File:|\.[A-Za-z0-9]{3,4}$", "", pg.get("title", ""))
        if TALK.search(title) or JUNK.search(title):
            continue
        ders = [d for d in vi.get("derivatives", []) if str(d.get("type", "")).startswith("video/")
                and 360 <= int(d.get("height") or 0) <= 1080]
        ders.sort(key=lambda d: abs(int(d["height"]) - 720))
        out.append({"src": "commons", "url": (ders[0]["src"] if ders else vi.get("url")), "duration": dur,
                    "page": vi.get("descriptionurl", ""), "title": title,
                    "desc": _clean(md.get("ImageDescription", {}).get("value", "")),
                    "credit": f"{_clean(md.get('Artist', {}).get('value', '')) or 'Unknown'} / Wikimedia Commons, {lic}"})
    return out[:n]


DVIDS = "https://api.dvidshub.net"


def _dvids_get(path: str, params: dict) -> dict:
    """One DVIDS API call. The key travels in the query string, so errors are reported without the URL."""
    origin = os.environ.get("DVIDS_ORIGIN", "https://www.youtube.com")
    try:
        r = http().get(f"{DVIDS}{path}", params={**params, "api_key": os.environ["DVIDS_API_KEY"]}, timeout=25,
                       headers={"Origin": origin, "Referer": origin + "/"})
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"DVIDS request failed ({type(e).__name__})") from None
    if r.status_code != 200:
        raise RuntimeError(f"DVIDS answered HTTP {r.status_code}")
    return r.json()


def dvids_videos(query: str, n: int = 4) -> list[dict]:
    """U.S. military b-roll from DVIDS (public domain unless marked otherwise). Needs the DVIDS_API_KEY secret;
    without it this source is silently skipped."""
    if not os.environ.get("DVIDS_API_KEY"):
        return []
    try:
        res = _dvids_get("/search", {"q": query, "type": "video", "category[]": "B-Roll", "aspect_ratio": "16:9",
                                     "from_duration": 8, "to_duration": 900, "sort": "score", "max_results": n * 2,
                                     "short_description_length": 300}).get("results", [])
    except Exception as e:  # noqa: BLE001
        log.warning("dvids search failed: %s", e)
        return []
    out = []
    for it in res:
        title = it.get("title", "")
        if TALK.search(title) or JUNK.search(title):
            continue
        who = " ".join(x for x in (it.get("credit") or "", ) if x and x != "Courtesy").strip()
        branch = it.get("branch") or "military"
        out.append({"src": "dvids", "id": it["id"], "page": it.get("url", ""), "title": title,
                    "desc": _clean(it.get("short_description", "")), "duration": float(it.get("duration") or 0),
                    "credit": f"U.S. {branch} video{' by ' + who if who else ''} / DVIDS"})
    return out[:n]


def _dvids_file(asset_id: str) -> str | None:
    files = [f for f in _dvids_get("/asset", {"id": asset_id}).get("results", {}).get("files", [])
             if f.get("type") == "video/mp4" and f.get("src")]
    # 720p at a moderate bitrate is plenty for a 9-second background piece; never the huge original
    good = [f for f in files if int(f.get("height") or 0) >= 400 and int(f.get("size") or 0) <= 150_000_000]
    good.sort(key=lambda f: (abs(int(f["height"]) - 720), -int(f.get("bitrate") or 0)))
    return good[0]["src"] if good else None


def _nasa_file(nasa_id: str) -> str | None:
    hrefs = [i["href"] for i in http().get(f"https://images-api.nasa.gov/asset/{nasa_id}", timeout=25)
             .json()["collection"]["items"]]
    for suffix in ("~medium.mp4", "~large.mp4", "~small.mp4", "~mobile.mp4", "~preview.mp4", "~orig.mp4"):
        for h in hrefs:
            if h.endswith(suffix):
                return h.replace("http://", "https://").replace(" ", "%20")
    return None


def _probe(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _cut(raw: Path, out: Path, start: float, length: float) -> bool:
    """A silent 1920x1080, 30 fps piece of the source. Sources narrower than 16:9 are cropped to fill."""
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(raw),
                        "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,setsar=1",
                        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", str(out)],
                       capture_output=True, text=True)
    return r.returncode == 0 and out.exists() and _probe(out) >= length * 0.8


def find_clips(segments: list[dict], workdir: Path, choose=None, max_total: int = 5, piece: float = 9.5,
               max_bytes: int = 150_000_000) -> list[list[dict]]:
    """Real footage for the segments: at most one source clip per segment and `max_total` per video, each cut
    into up to two silent pieces. Returns one list per segment ([] = stills only). Never raises."""
    results: list[list[dict]] = [[] for _ in segments]
    try:
        cands = []
        for seg in segments:
            qs = (seg.get("image_queries") or [seg.get("image_query") or seg["heading"]])[:2]
            found, seen = [], set()
            for q in qs:
                for c in dvids_videos(q, 3) + nasa_videos(q, 3) + commons_videos(q, 3):
                    key = c.get("id") or c.get("url")
                    if key not in seen:
                        seen.add(key)
                        found.append(c)
            cands.append(found[:8])
        if not any(cands):
            return results
        picks = {}
        if choose:
            picks = choose([{"segment": i, "heading": s["heading"], "narration": s["narration"][:300],
                             "candidates": [{"i": k, "title": c["title"], "desc": c["desc"]} for k, c in enumerate(cs)]}
                            for i, (s, cs) in enumerate(zip(segments, cands)) if cs]) or {}
        used, total, sess = set(), 0, http()
        for i, cs in enumerate(cands):
            if total >= max_total:
                break
            order = picks.get(i) or picks.get(str(i)) or ([] if choose else [0])
            for k in [k for k in order if isinstance(k, int) and 0 <= k < len(cs)][:2]:
                c = cs[k]
                key = c.get("id") or c.get("url")
                if key in used:
                    continue
                try:
                    url = c.get("url") or (_dvids_file(c["id"]) if c["src"] == "dvids" else _nasa_file(c["id"]))
                    if not url:
                        continue
                    raw = workdir / f"raw_{i:02d}{Path(url.split('?')[0]).suffix or '.mp4'}"
                    size = 0
                    with sess.get(url, timeout=60, stream=True) as r:
                        r.raise_for_status()
                        with open(raw, "wb") as fh:
                            for chunk in r.iter_content(1 << 20):
                                size += len(chunk)
                                if size > max_bytes:
                                    break
                                fh.write(chunk)
                    if size > max_bytes or size < 200_000:
                        raw.unlink(missing_ok=True)
                        continue
                    dur = _probe(raw)
                    if dur < 5:
                        raw.unlink(missing_ok=True)
                        continue
                    length = min(piece, dur - 0.5)
                    # skip title cards at the start: first piece from 18% in, second from 58%
                    starts = [max(0.0, min(dur * 0.18, dur - length))]
                    if dur > length * 3:
                        starts.append(min(dur * 0.58, dur - length))
                    got = []
                    for n, st in enumerate(starts):
                        out = workdir / f"clip_{i:02d}_{n}.mp4"
                        if _cut(raw, out, st, length):
                            got.append({"path": str(out), "credit": c["credit"], "page": c["page"],
                                        "title": c["title"], "length": length})
                    raw.unlink(missing_ok=True)
                    if got:
                        results[i] = got
                        used.add(key)
                        total += 1
                        break
                except Exception as e:  # noqa: BLE001
                    log.warning("clip download failed (%s): %s", c.get("title", "")[:40], e)
            log.info("segment %d footage: %s", i, "; ".join(g["title"][:40] for g in results[i][:1]) or "none")
    except Exception as e:  # noqa: BLE001
        log.warning("footage step skipped: %s", e)
    return results
