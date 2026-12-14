"""A named person on the thumbnail (14 Dec 2026, owner's request; Edge Cognition news explainers).

When the video is about something a named person said or announced (NVIDIA's chief executive launching a Jetson
board, say), a real, freely licensed photo of that person goes on the thumbnail as a framed card with their name,
in the place where the presenter's cut-out normally sits. Every rule below has to pass, otherwise the thumbnail is
made exactly as before:

1. The format is listed in video.thumbnail_person (e.g. [news]); guides and lessons never get a person.
2. A model names ONE person whose own statement or announcement the video is about, or nobody.
3. That full name is spoken in the fact-checked script AND appears in the evidence (checked here, not by the model).
4. Wikimedia Commons has a photo under a reuse licence whose title or description carries the full name.
5. A face detector finds exactly one clear face in it (no group shots, no photos of a stage from far away).
6. The same photo is shown inside the video, in the segment that names the person, and credited in the
   description, so the thumbnail promises nothing the video does not show.

No AI-made likeness is ever used, and the photo is never mirrored or altered beyond cropping.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from PIL import Image, ImageDraw

from . import render, visuals
from .common import http, log

SYS = ("You decide whether a named real person belongs on the thumbnail of a fact-checked explainer video. "
       "Answer with a person ONLY when the video is about something that one person personally said, claimed, "
       "announced or decided, and the script names them while reporting it (a chief executive who presented the "
       "product on stage, a researcher whose claim the video tests, an official who made the ruling). Answer null "
       "when the video is about a product, a test, a company, a recall or a method and no individual's own words "
       "or announcement are the story, when the person is only mentioned in passing, or when you are unsure. "
       "Never suggest someone who is not named in the script. A wrong face misleads viewers, so null is a good answer.")


def _tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[^\W\d_]+", name.casefold()) if len(t) > 1]


def named_in(name: str, text: str) -> bool:
    """True when every word of the full name appears in the text as a whole word, in order, close together."""
    toks = _tokens(name)
    if len(toks) < 2:
        return False
    return re.search(r"\b" + r"\W+(?:\w+\W+)?".join(map(re.escape, toks)) + r"\b", text.casefold()) is not None


def spoken_segment(name: str, script: dict) -> int | None:
    for i, seg in enumerate(script.get("segments") or []):
        if named_in(name, seg.get("narration") or ""):
            return i
    return None


def in_evidence(name: str, evidence: list[dict]) -> bool:
    return any(named_in(name, " ".join([e.get("claim") or "", *(e.get("quotes") or [])])) for e in evidence)


def one_face(path: Path) -> tuple[int, int, int, int] | None:
    """The (x, y, w, h) of the only clear face in the photo; None for no face, a small face or several people."""
    import cv2
    img = cv2.imread(str(path))
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    m = max(40, int(0.08 * min(h, w)))
    cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    faces = sorted((tuple(int(v) for v in f) for f in cas.detectMultiScale(gray, 1.1, 6, minSize=(m, m))),
                   key=lambda f: -f[2])
    if not faces or faces[0][2] < 0.12 * min(h, w):
        return None
    if len(faces) > 1 and faces[1][2] > 0.55 * faces[0][2]:      # a second person about as prominent: not a portrait
        return None
    return faces[0]


def card(photo: Path, face: tuple[int, int, int, int], name: str, out: Path) -> Path:
    """A 580x720 panel for the right side of the thumbnail: the photo cropped around the face at full frame
    height, fading into the background on its left edge, with a small name tag. (The first version, a framed card
    with a name strip, looked like an ID badge stuck on the corner; 14 Dec 2026.)"""
    pw, ph = 580, 720
    im = Image.open(photo).convert("RGB")
    W, H = im.size
    fx, fy, fw, fh = face
    bh = min(H, 2.6 * fh)                                           # the face fills well over a third of the height
    bw = bh * pw / ph
    if bw > W:
        bw, bh = W, W * ph / pw
    left = min(max(0, fx + fw / 2 - bw * 0.56), W - bw)             # the face sits right of the panel's fading edge
    top = min(max(0, fy + fh / 2 - bh * 0.42), H - bh)
    crop = im.crop((round(left), round(top), round(left + bw), round(top + bh))).resize((pw, ph), Image.LANCZOS)
    mask = Image.new("L", (pw, ph), 255)
    md = ImageDraw.Draw(mask)
    fade = 210
    for x in range(fade):
        md.line([(x, 0), (x, ph)], fill=int(255 * (x / fade) ** 1.6))
    crop = crop.convert("RGBA")
    crop.putalpha(mask)
    d = ImageDraw.Draw(crop, "RGBA")
    label, size = name.upper(), 34
    while size > 20 and d.textlength(label, font=render.font(size, "Bold")) > 330:
        size -= 2
    f = render.font(size, "Bold")
    lw = d.textlength(label, font=f)
    x1, y1 = pw - 28, ph - 34
    d.rounded_rectangle([x1 - lw - 32, y1 - size - 22, x1, y1], 10, fill=(10, 16, 34, 225))
    d.text((x1 - lw - 16, y1 - size - 16), label, font=f, fill="white")
    crop.save(out, "PNG")
    return out


def _download(url: str, path: Path) -> bool:
    for wait in (1.5, 8.0, 25.0):                                  # the image host rate-limits bursts (HTTP 429)
        time.sleep(wait)
        r = http().get(url, timeout=40)
        if r.status_code == 429:
            continue
        if r.ok and len(r.content) > 30_000:
            path.write_bytes(r.content)
            return True
        return False
    return False


def find(cfg: dict, script: dict, evidence: list[dict], workdir: Path, fmt_key: str | None, ask=None) -> dict | None:
    """{"name", "segment", "card", "photo"} when every rule in this module's docstring passes, else None."""
    allowed = cfg["video"].get("thumbnail_person") or []
    if fmt_key not in allowed:
        return None
    if ask is None:
        from . import research
        ask = lambda sys, user: research.ask_json(cfg["models"]["picker"], sys, user, 600)   # noqa: E731
    spoken = "\n".join(f"[{i}] {s.get('narration', '')}" for i, s in enumerate(script.get("segments") or []))
    reply = ask(SYS, f"Title: {script.get('title')}\nThumbnail words: {script.get('thumbnail_text')}\n\n"
                     f"Script as spoken:\n{spoken}\n\n"
                     'Return {"person": "Full Name" or null, "reason": "one sentence"}.') or {}
    name = (reply.get("person") or "").strip() if isinstance(reply.get("person"), str) else ""
    log.info("thumbnail person: model says %s (%s)", name or None, reply.get("reason"))
    if not name:
        return None
    seg = spoken_segment(name, script)
    if seg is None or not in_evidence(name, evidence):
        log.info("thumbnail person: %s is not named in both the script and the evidence; no person", name)
        return None
    for k, c in enumerate(visuals.commons(f'"{name}"', 12, landscape=False)):
        if not named_in(name, f"{c.get('title', '')} {c.get('desc', '')}"):
            continue
        path = workdir / f"person_{k}.jpg"
        try:
            if not _download(c["url"], path):
                continue
            face = one_face(path)
            if not face:
                log.info("thumbnail person: %s rejected (no single clear face)", c["title"][:60])
                continue
            made = card(path, face, name, workdir / "person_card.png")
        except Exception as e:
            log.warning("thumbnail person: %s failed: %s", c.get("title", "")[:60], e)
            continue
        log.info("thumbnail person: %s, photo %s (%s)", name, c["title"][:60], c["credit"])
        return {"name": name, "segment": seg, "card": str(made), "photo": {**c, "path": str(path)}}
    log.info("thumbnail person: no usable licensed photo of %s; thumbnail made as usual", name)
    return None
