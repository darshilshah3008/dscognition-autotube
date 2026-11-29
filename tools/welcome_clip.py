"""Build the presenter welcome clip (assets/presenter/01_welcome.mp4) from the founder's real recorded voice and his
presenter photo. The daily run plays it right after the opening hook (video.presenter_intro).

    python tools/welcome_clip.py --voice assets/presenter/voice_intro.wav \
        --photo assets/presenter/01_blazer_serious.png --caption "..." --out assets/presenter/01_welcome.mp4

Made to sit smoothly between two segments: a 0.25 s fade in and out, a very slow zoom, the channel's navy and
saffron, his words as a caption in the same style as the video's captions, and his voice levelled to the same
loudness as the narration (presenter_intro normalises it again to -16 LUFS).
"""
import argparse
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from autotube.render import ACCENT, NAVY, W, H, _sticker, font, loudness  # noqa: E402


def frame(photo: Path, name: str, role: str, caption: str) -> Image.Image:
    bg = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(bg)
    for y in range(H):   # navy gradient, a little lighter towards the top right
        c = tuple(int(v + 22 * (1 - y / H)) for v in NAVY)
        d.line([(0, y), (W, y)], fill=c)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([60, 80, 900, 920], fill=(*ACCENT, 70))
    bg = bg.convert("RGBA")
    bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(120)))
    st = _sticker(Image.open(photo).convert("RGBA"), 900, 9)
    bg.alpha_composite(st, (120, H - st.height + 40))
    d = ImageDraw.Draw(bg)
    x = 1010
    d.rectangle([x, 330, x + 12, 520], fill=ACCENT)
    d.text((x + 40, 318), name, font=font(96, "Bold"), fill="white")
    d.text((x + 44, 440), role, font=font(48, "Medium"), fill=ACCENT)
    if caption:
        f = font(56, "Bold")
        words, lines, cur = caption.split(), [], ""
        for w_ in words:   # wrap to the right-hand column
            t = (cur + " " + w_).strip()
            if d.textlength(t, font=f) > W - x - 120 and cur:
                lines.append(cur)
                cur = w_
            else:
                cur = t
        lines.append(cur)
        y = 620
        for ln in lines[:3]:
            lw = d.textlength(ln, font=f)
            d.rounded_rectangle([x + 20, y - 6, x + 20 + lw + 44, y + 78], 12, fill=(0, 0, 0, 200))
            d.text((x + 42, y), ln, font=f, fill="white")
            y += 96
    return bg.convert("RGB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="assets/presenter/voice_intro.wav")
    ap.add_argument("--photo", default="assets/presenter/01_blazer_serious.png")
    ap.add_argument("--name", default="Darshil Shah")
    ap.add_argument("--role", default="Founder, DS Cognition Hub")
    ap.add_argument("--caption", default="")
    ap.add_argument("--out", default="assets/presenter/01_welcome.mp4")
    a = ap.parse_args()
    voice, out = ROOT / a.voice, ROOT / a.out
    still = out.with_suffix(".png")
    frame(ROOT / a.photo, a.name, a.role, a.caption).save(still)
    pre, post = 0.25, 0.35
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(voice)], capture_output=True, text=True, check=True).stdout) + pre + post
    n = round(dur * 30)
    li = loudness(voice)   # one measured gain to -16 LUFS (a one-pass loudnorm overshoots on a 2.5 s line)
    gain = f"volume={(-16 - li):.2f}dB,alimiter=limit=0.84" if li is not None else "anull"
    vf = (f"[0:v]scale=2112:1188,zoompan=z='1+0.035*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:"
          f"s={W}x{H}:fps=30,fade=t=in:st=0:d=0.25,fade=t=out:st={dur - 0.25:.3f}:d=0.25,format=yuv420p[v];"
          f"[1:a]adelay={int(pre * 1000)}:all=1,apad,atrim=0:{dur:.3f},afade=t=out:st={dur - 0.2:.3f}:d=0.2,"
          f"{gain},aresample=48000[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(still), "-i", str(voice),
                    "-filter_complex", vf, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", "-c:v", "libx264",
                    "-preset", "medium", "-crf", "20", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-ac", "2",
                    "-movflags", "+faststart", str(out)], check=True)
    still.unlink()
    print(f"{out} ({dur:.2f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
