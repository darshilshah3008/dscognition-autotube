"""Frame composition (Pillow) and video assembly (ffmpeg)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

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


def overlay(heading: str, sources: list[str], credit: str, channel: str, title_mode: bool = False) -> Image.Image:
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
        lines.append("Image: " + credit)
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


def render_segment(i: int, seg: dict, img: dict | None, audio: Path, dur: float, cues: list[dict] | None,
                   channel: str, workdir: Path, title_mode: bool = False) -> Path:
    """One still frame per caption chunk, encoded in a single fast ffmpeg pass (static content compresses quickly)."""
    out = workdir / f"seg_{i:02d}.mp4"
    total = dur + 0.45  # small breath between segments
    bg = background(img["path"] if img else None, i, (W, H)).convert("RGBA")
    srcs = sorted({domain(u) for u in seg.get("source_urls", []) if u})
    base = Image.alpha_composite(bg, overlay(seg["heading"], srcs, img["credit"] if img else "", channel, title_mode))
    # timeline of (start, end, caption text or None) covering [0, total]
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
    lines, last = ["ffconcat version 1.0"], None
    for k, (a, b, text) in enumerate(spans):
        fp = workdir / f"fr_{i:02d}_{k:02d}.png"
        frame = Image.alpha_composite(base, caption(text)) if text else base
        frame.convert("RGB").save(fp)
        lines += [f"file '{fp.resolve().as_posix()}'", f"duration {b - a:.3f}"]
        last = fp
    lines.append(f"file '{last.resolve().as_posix()}'")  # concat demuxer needs the last file repeated
    lst = workdir / f"seg_{i:02d}.ffconcat"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
                    "-vf", "fps=30,format=yuv420p", "-af", "apad", "-t", f"{total:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "20", "-g", "60",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)], check=True)
    for fp in workdir.glob(f"fr_{i:02d}_*.png"):
        fp.unlink()
    return out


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


def thumbnail(text: str, img: dict | None, channel: str, out: Path) -> Path:
    tw, th = 1280, 720
    bg = background(img["path"] if img else None, 3, (tw, th)).convert("RGBA")
    if img:
        try:
            bg = ImageOps.fit(Image.open(img["path"]).convert("RGB"), (tw, th)).convert("RGBA")
        except Exception:
            pass
    shade = Image.new("RGBA", (tw, th))
    sd = ImageDraw.Draw(shade)
    for x in range(tw):
        sd.line([(x, 0), (x, th)], fill=(5, 10, 25, int(235 * max(0, 1 - x / (tw * 0.85)))))
    bg = Image.alpha_composite(bg, shade)
    d = ImageDraw.Draw(bg)
    size = 120
    while size > 60:
        f = font(size, "Bold")
        lines = wrap(d, text.upper() if text.isascii() else text, f, int(tw * 0.62))
        if len(lines) <= 3:
            break
        size -= 8
    y = (th - len(lines) * int(size * 1.2)) // 2
    for k, line in enumerate(lines):
        col = ACCENT if k == 0 else (255, 255, 255)
        d.text((56, y), line, font=f, fill=col, stroke_width=6, stroke_fill=(0, 0, 0))
        y += int(size * 1.2)
    bf = font(30, "Bold")
    bw = d.textlength(channel.upper(), font=bf)
    d.rounded_rectangle([50, th - 92, 50 + bw + 36, th - 42], 10, fill=(*ACCENT, 255))
    d.text((68, th - 88), channel.upper(), font=bf, fill=NAVY)
    bg.convert("RGB").save(out, "JPEG", quality=90)
    return out
