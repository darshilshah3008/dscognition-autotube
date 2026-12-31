"""Frame composition (Pillow) and video assembly (ffmpeg)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .common import ASSETS, FONTS, domain, log

W, H = 1920, 1080
BW, BH = 2112, 1188          # background canvas, 10% larger for a slow pan
ACCENT = (255, 153, 51)      # saffron
NAVY = (10, 20, 40)


def font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"Poppins-{weight}.ttf"), size)


def wrap(draw, text: str, f, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def designed_bg(size, seed: int) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, NAVY)
    d = ImageDraw.Draw(img)
    for y in range(h):  # vertical gradient
        k = y / h
        d.line([(0, y), (w, y)], fill=(int(10 + 25 * k), int(20 + 30 * k), int(40 + 60 * k)))
    for i in range(0, w, 80):  # subtle grid
        d.line([(i, 0), (i, h)], fill=(30, 45, 75))
    for j in range(0, h, 80):
        d.line([(0, j), (w, j)], fill=(30, 45, 75))
    d.ellipse([w * 0.55 + seed % 7 * 20, -h * 0.3, w * 1.3, h * 0.9], outline=(*ACCENT, ), width=3)
    return img


def background(image_path: str | None, seed: int, size=(BW, BH)) -> Image.Image:
    if not image_path:
        return designed_bg(size, seed)
    try:
        src = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    except Exception:
        return designed_bg(size, seed)
    fill = ImageOps.fit(src, size).filter(ImageFilter.GaussianBlur(40))
    fill = Image.blend(fill, Image.new("RGB", size, NAVY), 0.45)
    fg = ImageOps.contain(src, size)
    fill.paste(fg, ((size[0] - fg.width) // 2, (size[1] - fg.height) // 2))
    return fill


def overlay(heading: str, sources: list[str], credit: str, channel: str, title_mode: bool = False,
            part: tuple[int, int, str] | None = None) -> Image.Image:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # top gradient for legibility
    for y in range(420):
        d.line([(0, y), (W, y)], fill=(5, 10, 25, int(200 * (1 - y / 420))))
    for y in range(H - 300, H):
        d.line([(0, y), (W, y)], fill=(5, 10, 25, int(190 * (y - (H - 300)) / 300)))
    # channel tag
    tag = channel.upper()
    tf = font(30, "Bold")
    tw = d.textlength(tag, font=tf)
    d.rounded_rectangle([60, 50, 60 + tw + 40, 102], 10, fill=(*ACCENT, 235))
    d.text((80, 55), tag, font=tf, fill=NAVY)
    if part:  # "सवाल 2/3" chip + progress dots, so viewers always know where they are in the video
        n, total, label = part
        chip = f"{label} {n}/{total}"
        cx = 60 + tw + 40 + 18
        cw = d.textlength(chip, font=tf)
        d.rounded_rectangle([cx, 50, cx + cw + 36, 102], 10, fill=(255, 255, 255, 235))
        d.text((cx + 18, 55), chip, font=tf, fill=NAVY)
        dx = cx + cw + 36 + 22
        for k in range(1, total + 1):
            d.ellipse([dx, 64, dx + 24, 88], fill=(*ACCENT, 255) if k <= n else (255, 255, 255, 90))
            dx += 36
    # heading
    hf = font(92 if title_mode else 64, "Bold")
    y = 130 if not title_mode else 300
    for line in wrap(d, heading, hf, W - 160)[:3]:
        d.text((64, y + 3), line, font=hf, fill=(0, 0, 0, 160))
        d.text((60, y), line, font=hf, fill="white")
        y += int(hf.size * 1.3)
    d.rectangle([60, y + 6, 260, y + 14], fill=ACCENT)
    # source + image credit (small, top-right)
    sf = font(24, "Medium")
    lines = []
    if sources:
        lines.append("Source: " + ", ".join(sources[:3]))
    if credit:
        lines.append(credit if credit.startswith("Shown: ") else "Credit: " + credit)
    yy = 54
    for ln in lines:
        ln = ln if len(ln) < 95 else ln[:92] + "…"
        lw = d.textlength(ln, font=sf)
        d.text((W - 60 - lw, yy), ln, font=sf, fill=(235, 235, 235, 230))
        yy += 34
    return ov


def caption(text: str) -> Image.Image:
    """Burned-in caption drawn with Pillow (correct Devanagari shaping via raqm)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font(46, "Bold")
    lines = wrap(d, text, f, 1500)[:2]
    lh = int(f.size * 1.45)
    y = H - 70 - lh * len(lines)
    for ln in lines:
        lw = d.textlength(ln, font=f)
        x = (W - lw) / 2
        d.rounded_rectangle([x - 22, y - 6, x + lw + 22, y + lh - 4], 10, fill=(0, 0, 0, 170))
        d.text((x, y), ln, font=f, fill="white")
        y += lh
    return im


def fit_words(d, text: str, weight: str, size: int, smallest: int, width: int):
    """(text, font): one line made smaller until it fits, then cut only between words, never inside one."""
    text, f = " ".join(str(text).split()), font(size, weight)
    while d.textlength(text, font=f) > width and f.size > smallest:
        f = font(max(smallest, f.size - 8), weight)
    while d.textlength(text, font=f) > width and " " in text:
        text = text.rstrip(" …").rsplit(" ", 1)[0] + " …"
        if " " not in text.rstrip(" …"):
            break
    return text, f


def stat_card(stat: dict) -> Image.Image:
    """Large on-screen number (already verified as spoken) with a short label. A long label is wrapped onto two
    lines and then made smaller; it is never cut in the middle of a word (29 Dec 2026: a 40-character cut showed
    "Germany के बाहर Bosch के सबसे बड़े softw")."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lf = font(40, "Medium")
    # the value was cut at 18 characters, which put "67 sparse vs 33 de" on screen (31 Dec 2026)
    value, vf = fit_words(d, stat["value"], "Bold", 120, 60, 1100)
    label = " ".join(str(stat.get("label", "")).split())
    lines = wrap(d, label, lf, 860) if label else []
    while len(lines) > 2 and lf.size > 26:
        lf = font(lf.size - 4, "Medium")
        lines = wrap(d, label, lf, 860)
    if len(lines) > 2:      # still too long at the smallest size: keep whole words and mark the cut
        lines = lines[:2]
        lines[1] = lines[1].rsplit(" ", 1)[0] + " …"
    lh = int(lf.size * 1.3)
    bw = int(max([d.textlength(value, font=vf)] + [d.textlength(ln, font=lf) for ln in lines])) + 80
    extra = lh * max(0, len(lines) - 1)
    x, bh = 60, int(vf.size * 1.25) + 100 + extra
    y = 540 - extra         # the card grows upwards so it never reaches the captions below it
    d.rounded_rectangle([x, y, x + bw, y + bh], 18, fill=(5, 10, 25, 215))
    d.rectangle([x, y, x + 10, y + bh], fill=ACCENT)
    d.text((x + 40, y + 10), value, font=vf, fill=ACCENT)
    for k, ln in enumerate(lines):
        d.text((x + 42, y + 38 + int(vf.size * 1.12) + k * lh), ln, font=lf, fill="white")
    return im


def _media_order(imgs: list[dict], clips: list[dict] | None, n_shots: int) -> list[tuple[str, dict | None]]:
    """What each shot shows: footage and stills alternate, starting with footage; each piece of footage is used once."""
    clips, out, ci, ii = list(clips or []), [], 0, 0
    for k in range(n_shots):
        if ci < len(clips) and (k % 2 == 0 or not imgs):
            out.append(("clip", clips[ci]))
            ci += 1
        else:
            out.append(("img", imgs[ii % len(imgs)] if imgs else None))
            ii += 1
    return out


def render_segment(i: int, seg: dict, imgs: list[dict], audio: Path, dur: float, cues: list[dict] | None,
                   channel: str, workdir: Path, title_mode: bool = False, shot_len: float = 9.0,
                   clips: list[dict] | None = None) -> Path:
    """A segment is cut into ~9 s shots; each shot shows real footage (when `clips` has any) or a different
    image with a slow zoom. Footage and stills alternate, footage first.
    Heading, sources, the stat card and captions are composited once per caption chunk and overlaid."""
    out = workdir / f"seg_{i:02d}.mp4"
    total = dur + 0.25  # short breath between segments
    n_shots = max(1, round(total / shot_len))
    bounds = [total * k / n_shots for k in range(n_shots + 1)]
    srcs = sorted({domain(u) for u in seg.get("source_urls", []) if u})
    stat = stat_card(seg["key_stat"]) if seg.get("key_stat") and not title_mode else None
    spans, t = [], 0.0  # (start, end, caption or None) covering [0, total]
    for c in cues or []:
        a, b = max(t, c["start"]), min(c["end"], total)
        if b - a < 0.05:
            continue
        if a - t > 0.05:
            spans.append((t, a, None))
        spans.append((a, b, c["text"]))
        t = b
    if total - t > 0.01:
        spans.append((t, total, None))
    shots = []
    media = _media_order(imgs, clips, n_shots)
    shown: dict = {}      # how often each still has already been on screen in this segment
    for k in range(n_shots):
        s0, s1 = bounds[k], bounds[k + 1]
        kind, img = media[k]
        frames = max(1, round((s1 - s0) * 30))
        ov = overlay(seg["heading"], srcs, img["credit"] if img else "", channel, title_mode, seg.get("part_chip"))
        if stat is not None:
            ov = Image.alpha_composite(ov, stat)
        if kind == "clip":
            # footage is looped if it is shorter than the shot, and darkened a little so text stays readable
            inputs = ["-stream_loop", "-1", "-i", img["path"]]
            vf = f"[0:v]fps=30,scale={W}:{H},setsar=1,eq=brightness=-0.05:saturation=1.05[v0]"
        else:
            bg_p = workdir / f"bg_{i:02d}_{k}.jpg"
            background(img["path"] if img else None, i + k, (BW, BH)).save(bg_p, quality=92)
            inputs = ["-loop", "1", "-framerate", "30", "-i", str(bg_p)]
            z = "1+0.07*on/{n}".format(n=frames) if k % 2 == 0 else "1.07-0.07*on/{n}".format(n=frames)
            fx, fy = 0.5, 0.5
            # A segment with fewer stills than shots used to show the same picture, framed the same way, for 30-40 s
            # (29 Dec 2026). The 2nd, 3rd... time a still comes back it is shown closer and on a different part of
            # the picture, drifting slowly, so each shot is a new framing of it.
            rep = shown.get(img["path"] if img else None, 0)
            shown[img["path"] if img else None] = rep + 1
            if rep and img:
                fx, fy = [(0.22, 0.30), (0.78, 0.62), (0.30, 0.72), (0.72, 0.26)][(rep - 1) % 4]
                z = ("1.22+0.08*on/{n}" if rep % 2 else "1.34-0.08*on/{n}").format(n=frames)
            vf = (f"[0:v]zoompan=z='{z}':x='(iw-iw/zoom)*{fx}':y='(ih-ih/zoom)*{fy}':d={frames}:s={W}x{H}:fps=30[v0]")
        n = 0
        for (a, b, text) in spans:
            a2, b2 = max(a, s0), min(b, s1)
            if b2 - a2 < 0.04:
                continue
            fp = workdir / f"ov_{i:02d}_{k}_{n}.png"
            (Image.alpha_composite(ov, caption(text)) if text else ov).save(fp)
            inputs += ["-loop", "1", "-framerate", "30", "-i", str(fp)]
            vf += f";[v{n}][{n + 1}:v]overlay=0:0:enable='between(t,{a2 - s0:.3f},{b2 - s0:.3f})'[v{n + 1}]"
            n += 1
        vf += f";[v{n}]format=yuv420p[v]"
        sp = workdir / f"shot_{i:02d}_{k}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", vf, "-map", "[v]",
                        "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30",
                        "-g", "60", "-an", str(sp)], check=True)
        shots.append(sp)
    lst = workdir / f"seg_{i:02d}.ffconcat"
    lst.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.resolve().as_posix()}'\n" for p in shots))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
                    "-af", "apad", "-t", f"{len(shots) and sum(max(1, round((bounds[k + 1] - bounds[k]) * 30)) for k in range(n_shots)) / 30:.3f}",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)], check=True)
    for pat in (f"shot_{i:02d}_*.mp4", f"ov_{i:02d}_*.png", f"bg_{i:02d}_*.jpg"):
        for fp in workdir.glob(pat):
            fp.unlink()
    return out


def short(seg: dict, imgs: list[dict], audio: Path, dur: float, cues: list[dict] | None, hook: str,
          channel: str, more: str, workdir: Path, shot_len: float = 5.0, name: str = "short",
          clips: list[dict] | None = None, tail: float = 0.6, fill: bool = False, host: Path | None = None,
          host_seconds: float = 2.6) -> Path:
    """host: a presenter cut-out (assets/presenter/*.png) shown large at the bottom right for the first
    host_seconds, under the captions, so a face is on screen in the second the viewer decides to stay.
    tail: silence after the voice. A looping Short uses almost none, so the end runs straight into the start.
    fill: footage and photos cover the whole vertical frame (lightly darkened so the text stays readable) with a
    stronger zoom, instead of sitting in a band across the middle; more of the screen moves in the first second.
    Vertical 1080x1920 Short made from the cold-open segment: blurred fill, the photo in the middle with a
    slow zoom, the thumbnail hook on top, large captions, and a line pointing to the full video."""
    SW, SH = 1080, 1920
    yellow = (255, 214, 0)
    out = workdir / f"{name}.mp4"
    total = dur + tail
    n_shots = max(1, round(total / shot_len))
    bounds = [total * k / n_shots for k in range(n_shots + 1)]

    def frame(img: dict | None, k: int) -> Image.Image:
        base = None
        if img:
            try:
                base = Image.open(img["path"]).convert("RGB")
            except Exception:
                base = None
        if base is None:
            base = background(None, k, (SW, SH)).convert("RGB")
        z = 1.2
        bw, bh = int(SW * z), int(SH * z)
        if fill:
            return ImageEnhance.Brightness(ImageOps.fit(base, (bw, bh))).enhance(0.82)
        bg = ImageOps.fit(base, (bw, bh)).filter(ImageFilter.GaussianBlur(40))
        bg = ImageEnhance.Brightness(bg).enhance(0.45)
        pw, ph = int(SW * z), int(SW * z * 0.80)
        bg.paste(ImageOps.fit(base, (pw, ph)), (0, int(bh * 0.295)))
        return bg

    def top_layer(credit: str) -> Image.Image:
        ov = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        tf = font(34, "Bold")
        tag = channel.upper()
        tw = d.textlength(tag, font=tf)
        d.rounded_rectangle([(SW - tw) / 2 - 22, 150, (SW + tw) / 2 + 22, 208], 10, fill=(*ACCENT, 240))
        d.text(((SW - tw) / 2, 156), tag, font=tf, fill=NAVY)
        size = 110
        while size > 60:
            hf = font(size, "Bold")
            lines = wrap(d, hook, hf, SW - 120)
            if len(lines) <= 2:
                break
            size -= 8
        y = 232
        for k, ln in enumerate(lines[:2]):
            lw = d.textlength(ln, font=hf)
            x = (SW - lw) / 2
            if k == 0:
                d.rounded_rectangle([x - 26, y + int(size * .10), x + lw + 26, y + int(size * 1.24)], 14, fill=yellow)
                d.text((x, y), ln, font=hf, fill=(12, 12, 12))
            else:
                d.text((x, y), ln, font=hf, fill="white", stroke_width=7, stroke_fill=(0, 0, 0))
            y += int(size * 1.28)
        mf = font(44, "Bold")
        label, _, sub = more.partition("\n")      # optional second line, e.g. the subscribe prompt
        mw = d.textlength(label, font=mf)
        d.rounded_rectangle([(SW - mw) / 2 - 30, 1556, (SW + mw) / 2 + 30, 1636], 40, fill=(225, 29, 46, 240))
        d.text(((SW - mw) / 2, 1564), label, font=mf, fill="white")
        if sub:
            sf = font(36, "Bold")
            sw_ = d.textlength(sub, font=sf)
            d.text(((SW - sw_) / 2, 1652), sub, font=sf, fill="white", stroke_width=5, stroke_fill=(0, 0, 0))
        if credit:
            cf = font(22, "Medium")
            c = credit if credit.startswith("Shown: ") else "Credit: " + credit
            c = c if len(c) <= 80 else c[:79] + "…"
            d.text((24, int(SH * 0.295) + 10), c, font=cf, fill=(240, 240, 240, 230), stroke_width=2, stroke_fill=(0, 0, 0, 200))
        return ov

    def cap(text: str) -> Image.Image:
        im = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        f = font(58, "Bold")
        lines = wrap(d, text, f, SW - 110)[:3]
        lh = int(f.size * 1.4)
        y = 1290 + (3 - len(lines)) * lh // 2
        for ln in lines:
            lw = d.textlength(ln, font=f)
            x = (SW - lw) / 2
            d.rounded_rectangle([x - 22, y - 4, x + lw + 22, y + lh - 6], 12, fill=(0, 0, 0, 190))
            d.text((x, y), ln, font=f, fill="white")
            y += lh
        return im

    spans, t = [], 0.0
    for c in cues or []:
        a, b = max(t, c["start"]), min(c["end"], total)
        if b - a < 0.05:
            continue
        if a - t > 0.05:
            spans.append((t, a, None))
        spans.append((a, b, c["text"]))
        t = b
    if total - t > 0.01:
        spans.append((t, total, None))
    shots = []
    media = _media_order(imgs, clips, n_shots)
    for k in range(n_shots):
        s0, s1 = bounds[k], bounds[k + 1]
        kind, img = media[k]
        ov = top_layer(img["credit"] if img else "")
        frames = max(1, round((s1 - s0) * 30))
        if kind == "clip" and fill:
            inputs = ["-stream_loop", "-1", "-i", img["path"]]
            vf = (f"[0:v]fps=30,scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},setsar=1,"
                  f"eq=brightness=-0.08[v0]")
        elif kind == "clip":
            # same layout as the stills: blurred, darkened fill with the footage in the middle band
            inputs = ["-stream_loop", "-1", "-i", img["path"]]
            vf = (f"[0:v]fps=30,split[sa][sb];"
                  f"[sa]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},boxblur=24:2,"
                  f"eq=brightness=-0.28[sbg];"
                  f"[sb]scale={SW}:864:force_original_aspect_ratio=increase,crop={SW}:864,setsar=1[sfg];"
                  f"[sbg][sfg]overlay=0:566[v0]")
        else:
            bg_p = workdir / f"sbg_{k}.jpg"
            frame(img, k).save(bg_p, quality=90)
            zz = 0.14 if fill else 0.06
            z = f"1+{zz}*on/{frames}" if k % 2 == 0 else f"{1 + zz}-{zz}*on/{frames}"
            inputs = ["-loop", "1", "-framerate", "30", "-i", str(bg_p)]
            vf = f"[0:v]zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={SW}x{SH}:fps=30[v0]"
        n = 0
        if host and k == 0 and host_seconds > 0:
            try:   # the presenter's face pops in for the first seconds, drawn before (under) the captions
                hl = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
                st = _sticker(Image.open(host).convert("RGBA"), 660, 9)
                hl.alpha_composite(st, (SW - st.width + 40, 1540 - st.height))
                fp = workdir / f"sov_{k}_host.png"
                hl.save(fp)
                inputs += ["-loop", "1", "-framerate", "30", "-i", str(fp)]
                hs = min(host_seconds, s1 - s0)
                # fades in and out (no hard cut): 0.2 s in, 0.35 s out
                vf += (f";[{n + 1}:v]format=rgba,fade=t=in:st=0:d=0.2:alpha=1,"
                       f"fade=t=out:st={max(0.3, hs - 0.35):.3f}:d=0.35:alpha=1[hf{n}]"
                       f";[v{n}][hf{n}]overlay=0:0:enable='lt(t,{hs:.3f})'[v{n + 1}]")
                n += 1
            except Exception as e:  # noqa: BLE001  the face is a bonus; never cost the Short
                log.warning("short host face skipped: %s", e)
        for (a, b, text) in spans:
            a2, b2 = max(a, s0), min(b, s1)
            if b2 - a2 < 0.04:
                continue
            fp = workdir / f"sov_{k}_{n}.png"
            (Image.alpha_composite(ov, cap(text)) if text else ov).save(fp)
            inputs += ["-loop", "1", "-framerate", "30", "-i", str(fp)]
            vf += f";[v{n}][{n + 1}:v]overlay=0:0:enable='between(t,{a2 - s0:.3f},{b2 - s0:.3f})'[v{n + 1}]"
            n += 1
        vf += f";[v{n}]format=yuv420p[v]"
        sp = workdir / f"sshot_{k}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", vf, "-map", "[v]",
                        "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30",
                        "-g", "60", "-an", str(sp)], check=True)
        shots.append((sp, frames))
    lst = workdir / "short.ffconcat"
    lst.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.resolve().as_posix()}'\n" for p, _ in shots))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
                    "-af", "apad", "-t", f"{sum(f for _, f in shots) / 30:.3f}", "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(out)], check=True)
    for pat in ("sshot_*.mp4", "sov_*.png", "sbg_*.jpg", "short.ffconcat"):
        for fp in workdir.glob(pat):
            fp.unlink()
    return out


def probe_duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       check=True, capture_output=True, text=True)
    return float(r.stdout.strip())


def presenter_clips() -> list[Path]:
    """Presenter (AI avatar) intro clips: assets/presenter/*.mp4, one per outfit."""
    return sorted((ASSETS / "presenter").glob("*.mp4"))


def loudness(path: Path) -> float | None:
    """Integrated loudness (LUFS) of a file's audio, or None when it cannot be measured."""
    import json as _json
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
                        "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    try:
        return float(_json.loads(r.stderr[r.stderr.rindex("{"):])["input_i"])
    except Exception:  # noqa: BLE001
        return None


def presenter_intro(clip: Path, channel: str, workdir: Path) -> tuple[Path, float]:
    """Re-encode a presenter clip to the exact format of the rendered segments so it can be
    stream-copied in front of them. The frame is scaled to cover 1920x1080 and gets the channel bar."""
    bar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(bar)
    # the bar stops at 60% of the width: an avatar clip made on a free plan carries the maker's watermark at the
    # bottom right, and that mark must stay fully visible
    d.rectangle([0, H - 96, int(W * 0.6), H], fill=(*NAVY, 235))
    d.rectangle([0, H - 96, int(W * 0.6), H - 90], fill=(*ACCENT, 255))
    d.text((48, H - 74), channel, font=font(44), fill="white")
    bar_png = workdir / "presenter_bar.png"
    bar.save(bar_png)
    out = workdir / "seg_intro.mp4"
    # one measured gain to -16 LUFS: a one-pass loudnorm overshoots on a clip this short (it made a 3 s voice clip
    # -11 LUFS, much louder than the narration around it)
    li = loudness(clip)
    gain = f"volume={(-16 - li):.2f}dB,alimiter=limit=0.84" if li is not None and li > -70 else "anull"
    vf = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1[b];"
          f"[b][1:v]overlay=0:0,format=yuv420p[v];"
          f"[0:a]{gain},aresample=48000,apad=pad_dur=0.25[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clip), "-i", str(bar_png), "-filter_complex", vf,
                    "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30",
                    "-g", "60", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-shortest", str(out)],
                   check=True)
    return out, probe_duration(out)


def concat(parts: list[Path], out: Path, music_file: str | None, music_db: float) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts))
    raw = out.with_name(out.stem + "_raw.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(raw)], check=True)
    music = Path(music_file) if music_file else None
    if music and not music.is_absolute():
        music = ASSETS.parent / music
    if music and music.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-stream_loop", "-1", "-i", str(music),
                        "-filter_complex", f"[1:a]volume={music_db}dB[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", str(out)], check=True)
        raw.unlink()
    else:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-c", "copy", "-movflags", "+faststart",
                        str(out)], check=True)
        raw.unlink()
    log.info("rendered %s", out)
    return out


def presenter_cutouts() -> list[Path]:
    """Background-free presenter photos (assets/presenter/*.png) for thumbnails, one per outfit."""
    return sorted((ASSETS / "presenter").glob("*.png"))


def _sticker(cut: Image.Image, height: int, border: int = 9) -> Image.Image:
    """Scale a cutout and give it a white outline and a soft shadow so it pops off the background."""
    cut = cut.convert("RGBA")
    cut = cut.resize((round(cut.width * height / cut.height), height), Image.LANCZOS)
    pad = border * 4
    canvas = Image.new("RGBA", (cut.width + pad * 2, cut.height + pad), (0, 0, 0, 0))
    alpha = Image.new("L", canvas.size, 0)
    alpha.paste(cut.getchannel("A"), (pad, pad))
    shadow = alpha.filter(ImageFilter.MaxFilter(border * 2 + 1)).filter(ImageFilter.GaussianBlur(14))
    canvas.paste(Image.new("RGBA", canvas.size, (0, 0, 0, 255)), (6, 8), shadow.point(lambda v: int(v * 0.7)))
    outline = alpha.filter(ImageFilter.MaxFilter(border * 2 + 1)).filter(ImageFilter.GaussianBlur(1))
    canvas.paste(Image.new("RGBA", canvas.size, (255, 255, 255, 255)), (0, 0), outline)
    canvas.paste(cut, (pad, pad), cut)
    return canvas


# ------------------------------------------------------------------ emotion-led thumbnails (29 Nov 2026)
# The thumbnail's look follows the feeling of its words, not only a rotating layout: colour grade, the colour of
# the key word, a graphic (a red edge glow, a big question mark, a saffron glow, a split, a spotlight) and which photo of
# the presenter is used. The packaging step names the emotion; guess_emotion() is the fallback.
# (A circle and arrow on the subject were tried and dropped: without object detection they landed on
# clutter such as branches or a hand.)
EMOTIONS = ("alarm", "doubt", "pride", "rivalry", "curiosity")
_ALARM_WORDS = ("DELAY", "DELAYED", "LATE", "LOSS", "LOST", "FAIL", "FAILED", "FAILS", "CAPPED", "BEHIND", "CRASH",
                "BAN", "BANNED", "THREAT", "WARNING", "STUCK", "RECALL", "PAUSED", "DANGER", "ATTACK", "SHORT",
                "SHORTAGE", "GAP", "BLOCKED", "CUT", "CUTS", "DOWN", "RISK", "SHOCK", "ONLY", "NO", "NOT", "STALLED")
_PRIDE_WORDS = ("FIRST", "RECORD", "WIN", "WINS", "READY", "SUCCESS", "HISTORIC", "BOOST", "BIGGEST", "DONE", "TOP",
                "DEBUT", "BEATS", "LEADS", "MADE IN INDIA")
# photo tags (words in the cut-out's file name) that fit each emotion, and ones that clash with it
_FACE_FITS = {"alarm": ("serious", "shock", "surprised", "concern", "worried"),
              "doubt": ("doubt", "sceptic", "skeptic", "thinking", "serious"),
              "pride": ("smile", "proud", "happy"),
              "rivalry": ("serious", "point", "confident"),
              "curiosity": ("surprised", "point", "thinking", "smile")}
_FACE_CLASH = {"alarm": ("smile", "happy"), "doubt": ("smile", "happy"), "rivalry": ("smile", "happy")}
_ACCENT = {"alarm": (235, 35, 45), "doubt": (255, 222, 0), "pride": (255, 153, 51), "rivalry": (255, 222, 0),
           "curiosity": (255, 222, 0)}


def guess_emotion(text: str, title: str = "") -> str:
    """The thumbnail's emotion from its words (whole words only, so LAPTOP is not TOP), when the packaging step
    did not name one. `title` is accepted for symmetry but not used: titles carry '#Shorts' and long phrasing."""
    import re
    words = set(re.findall(r"[A-Z0-9]+", text.upper()))
    if words & {"VS", "VERSUS", "AGAINST"}:
        return "rivalry"
    if words & set(_ALARM_WORDS):
        return "alarm"
    if words & {w for w in _PRIDE_WORDS if " " not in w} or "MADE IN INDIA" in text.upper():
        return "pride"
    if "?" in text:
        return "doubt"
    return "curiosity"


def pick_cutout(cuts: list[Path], emotion: str | None, day: int) -> Path | None:
    """The presenter photo for this thumbnail: one whose file name says its expression fits the emotion (e.g.
    '_serious' for alarm), else one that does not clash with it (no smile on an alarming story), else the day's
    rotation."""
    if not cuts:
        return None
    fits = [c for c in cuts if any(t in c.stem.lower() for t in _FACE_FITS.get(emotion or "", ()))]
    if fits:
        return fits[day % len(fits)]
    calm = [c for c in cuts if not any(t in c.stem.lower() for t in _FACE_CLASH.get(emotion or "", ()))]
    pool = calm or cuts
    return pool[day % len(pool)]


def _tint(im: Image.Image, colour: tuple, amount: float) -> Image.Image:
    return Image.blend(im, Image.new(im.mode, im.size, colour + ((255,) if im.mode == "RGBA" else ())), amount)


def _edge_glow(bg: Image.Image, colour: tuple, strength: int) -> Image.Image:
    """Colour pushed in from the frame edges (a red alarm glow, or a dark spotlight), the centre left clear."""
    w, h = bg.size
    m = Image.new("L", (w, h), strength)
    ImageDraw.Draw(m).rounded_rectangle([int(w * 0.12), int(h * 0.14), int(w * 0.88), int(h * 0.86)], 120, fill=0)
    m = m.filter(ImageFilter.GaussianBlur(90))
    return Image.composite(Image.new(bg.mode, bg.size, colour), bg, m)


def _grade(bg: Image.Image, emotion: str) -> Image.Image:
    """Colour grade of the topic photo for the emotion (the photo stays clearly recognisable)."""
    if emotion == "alarm":
        return _edge_glow(ImageEnhance.Contrast(_tint(bg, (190, 20, 20), 0.14)).enhance(1.12), (200, 0, 0), 200)
    if emotion == "curiosity":
        return _edge_glow(ImageEnhance.Contrast(bg).enhance(1.08), (0, 0, 0), 190)
    if emotion == "doubt":
        return _tint(ImageEnhance.Color(bg).enhance(0.75), (20, 40, 95), 0.16)
    if emotion == "pride":
        return ImageEnhance.Brightness(_tint(bg, (255, 150, 40), 0.14)).enhance(1.05)
    if emotion == "rivalry":
        w, h = bg.size
        mask = Image.new("L", bg.size, 0)
        ImageDraw.Draw(mask).polygon([(0, 0), (int(w * 0.56), 0), (int(w * 0.44), h), (0, h)], fill=255)
        out = Image.composite(_tint(bg, (20, 70, 200), 0.32), _tint(bg, (200, 25, 25), 0.32), mask)
        d = ImageDraw.Draw(out)
        d.line([(int(w * 0.56), 0), (int(w * 0.44), h)], fill=(0, 0, 0), width=22)
        d.line([(int(w * 0.56), 0), (int(w * 0.44), h)], fill=(255, 255, 255), width=10)
        return out
    return bg


def _behind_face(bg: Image.Image, emotion: str, face_box: tuple[int, int, int, int] | None) -> None:
    """Graphics that sit behind the presenter: a glow for pride, a giant question mark for doubt."""
    if not face_box:
        return
    x0, y0, x1, y1 = face_box
    cx, cy = (x0 + x1) // 2, y0 + (y1 - y0) // 3
    if emotion == "pride":
        glow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
        g = ImageDraw.Draw(glow)
        for r, a in ((360, 70), (270, 100), (180, 140)):
            g.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 170, 40, a))
        bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)))
    elif emotion == "doubt":
        layer = Image.new("RGBA", bg.size, (0, 0, 0, 0))
        f = font(520, "Bold")
        qx = cx + (120 if cx < bg.width / 2 else -120)
        ImageDraw.Draw(layer).text((qx, cy - 40), "?", font=f, anchor="mm", fill=(255, 222, 0, 150),
                                   stroke_width=14, stroke_fill=(0, 0, 0, 150))
        bg.alpha_composite(layer)


def thumbnail(text: str, img: dict | None, channel: str, out: Path, presenter: Path | None = None,
              variant: int = 0, tricolour: bool = True, presenter_scale: float = 1.0,
              emotion: str | None = None, style: int = 0, inset: bool = False) -> Path:
    """`inset` (14 Dec 2026): `presenter` is the cut-out of a named person (autotube/person.py), not the founder.
    It is placed like the founder's, but always on the right, upright and never mirrored.
    Mass-channel thumbnail: the topic photo at full strength, 1-3 huge words in capitals (white and
    yellow, heavy black outline) and the presenter's face. `variant` changes the composition from video to
    video: face on the right, on the left (mirrored) or in the centre, chest-up or close-up, slightly tilted.
    `presenter_scale` below 1 makes the face smaller, so the hardware and the words get more of the frame.
    `style` (6 Dec 2026) moves the words: an odd value puts them at the bottom of the frame, not the top, and on a
    thumbnail with no presenter it also sets left, right or centred words. Until then every thumbnail without a
    face had the same words in the same top-left corner, which is what a templated channel looks like."""
    tw, th = 1280, 720
    yellow, red = (255, 222, 0), (225, 29, 46)
    pos = ("right", "left", "center")[variant % 3] if presenter else "none"
    close = (variant // 3) % 2 == 1
    tilt = (0, -4, 3, 0, 4, -3)[variant % 6]
    if presenter and inset:
        pos, close, tilt = "right", False, 0
    focus = {"right": 0.35, "left": 0.65, "center": 0.5, "none": 0.5}[pos]
    bg = background(img["path"] if img else None, 3, (tw, th)).convert("RGB")
    if img:
        try:
            bg = ImageOps.fit(Image.open(img["path"]).convert("RGB"), (tw, th), centering=(focus, 0.4))
            bg = ImageEnhance.Contrast(ImageEnhance.Color(bg).enhance(1.4)).enhance(1.18)
        except Exception:
            pass
    emotion = emotion if emotion in EMOTIONS else None
    if emotion:
        bg = _grade(bg, emotion)
    bg = bg.convert("RGBA")
    face_box = None
    shade = Image.new("RGBA", (tw, th))
    sd = ImageDraw.Draw(shade)
    low = int(style) % 2 == 1 and pos != "center"      # words at the bottom of the frame
    for y in range(th):  # darker where the words sit: the top, or the bottom
        a = max(0.0, (y - th * 0.38) / (th * 0.62)) if low else max(0.0, 1 - y / (th * 0.62))
        sd.line([(0, y), (tw, y)], fill=(0, 0, 0, int((175 if low else 150) * a)))
    bg = Image.alpha_composite(bg, shade)
    x0, text_w, max_size, align = 44, int(tw * 0.92), 190, "left"
    if pos == "none":
        align = ("left", "right", "center")[(int(style) // 2) % 3]
        if align == "center":
            max_size = 170
    if presenter:
        try:
            cut = Image.open(presenter).convert("RGBA")
            if pos == "left":
                cut = ImageOps.mirror(cut)
            scale = min(1.0, max(0.4, float(presenter_scale)))
            hgt = int(({"right": 660, "left": 660, "center": 500}[pos] + (170 if close else 0)) * scale)
            grow = (1 - scale) * 0.45                   # width the smaller face gives back to the words
            st = _sticker(cut, hgt, 8)
            if tilt:
                st = st.rotate(tilt, resample=Image.BICUBIC, expand=True)
            drop = int((60 + (150 if close else 0)) * scale)   # close-up: more of the chest falls below the frame
            if pos == "right":
                # a named person's cut-out stays whole inside the frame, so a long name on its tag is never cut off
                at = (tw - int(st.width * (0.97 if inset else 0.80)), th - st.height + drop)
                text_w = int(tw * (0.60 + grow))
            elif pos == "left":
                at = (-int(st.width * 0.20), th - st.height + drop)
                x0, text_w, align = int(tw * (0.42 - grow)), int(tw * (0.55 + grow)), "right"
            else:
                at = ((tw - st.width) // 2, th - st.height + drop)
                text_w, max_size, align = int(tw * 0.94), 130, "center"
            face_box = (max(0, at[0]), max(0, at[1]), min(tw, at[0] + st.width), th)
            if emotion:
                _behind_face(bg, emotion, face_box)
            bg.alpha_composite(st, at)
        except Exception as e:
            log.warning("thumbnail presenter skipped: %s", e)
            pos = "none"
    d = ImageDraw.Draw(bg)
    text = text.upper() if text.isascii() else text
    max_lines = 1 if pos == "center" else 2
    size = max_size
    while size > 64:
        f = font(size, "Bold")
        lines = wrap(d, text, f, text_w)
        if len(lines) <= (max_lines if size >= 100 else max_lines + 1) and \
                all(d.textlength(ln, font=f) <= text_w for ln in lines):
            break
        size -= 8
    accent = _ACCENT.get(emotion, yellow) if emotion else yellow
    if pos == "center" and len(lines) == 1 and len(text.split()) >= 2:
        # one line in two colours: last word in the accent colour
        words = text.split()
        head, tail = " ".join(words[:-1]) + " ", words[-1]
        wh, wt = d.textlength(head, font=f), d.textlength(tail, font=f)
        x = (tw - wh - wt) / 2
        sw = max(8, size // 14)
        d.text((x, 30), head, font=f, fill="white", stroke_width=sw, stroke_fill=(0, 0, 0))
        d.text((x + wh, 30), tail, font=f, fill=accent, stroke_width=sw, stroke_fill=(0, 0, 0))
    else:
        lh = int(size * 1.08)
        y = th - (64 if tricolour else 46) - lh * len(lines) if low else 34
        for k, line in enumerate(lines):
            lw = d.textlength(line, font=f)
            x = {"left": x0, "right": tw - 44 - lw, "center": (tw - lw) / 2}[align]
            d.text((x, y), line, font=f, fill="white" if k % 2 == 0 else accent,
                   stroke_width=max(8, size // 14), stroke_fill=(0, 0, 0))
            y += lh
    bf = font(28, "Bold")
    bw = d.textlength(channel.upper(), font=bf)
    bx = tw - 40 - bw - 32 if pos == "left" or (pos == "none" and align == "right" and not low) else 40
    by = 38 if low else th - 86                        # the badge takes the corner the words leave free
    d.rounded_rectangle([bx, by, bx + bw + 32, by + 48], 10, fill=red)
    d.text((bx + 16, by + 4), channel.upper(), font=bf, fill="white")
    for k, col in enumerate([(255, 153, 51), (255, 255, 255), (19, 136, 8)] if tricolour else []):   # tricolour strip
        d.rectangle([0, th - 18 + k * 6, tw, th - 12 + k * 6], fill=col)
    bg.convert("RGB").save(out, "JPEG", quality=92)
    return out
