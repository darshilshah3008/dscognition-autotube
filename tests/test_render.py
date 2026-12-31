"""A whole video from the sample script, end to end: no network pictures, no API calls, silent narration.

    python tests/test_render.py            # DS Cognition Hub
    python tests/test_render.py edge       # Edge Cognition

Takes a few minutes and needs ffmpeg. It catches what the quick checks cannot: a video that does not render.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent


def probe(path: Path) -> dict:
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                                      "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout)


def main(channel: str) -> None:
    lang = "en" if channel else "hi"
    sample = json.loads((ROOT / "tests" / ("sample_edge.json" if channel else "sample_script.json")).read_text(encoding="utf-8"))
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_TOKEN", "_KEY", "_TOKEN_EDGE"))}   # nothing to log in with
    env["AUTOTUBE_CHANNEL"] = channel
    before = set((ROOT / "out").glob("*"))
    with tempfile.TemporaryDirectory() as tmp:
        photo = Path(tmp) / "photo.jpg"
        im = Image.new("RGB", (1920, 1080), (90, 120, 150))
        ImageDraw.Draw(im).ellipse([600, 200, 1300, 900], fill=(220, 160, 60))
        im.save(photo)
        script = Path(tmp) / "sample.json"
        script.write_text(json.dumps({**sample, "test_image": str(photo)}, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([sys.executable, "run.py", "--offline", str(script), "--dry-run", "--fake-tts"], cwd=ROOT, env=env,
                           capture_output=True, text=True, timeout=1500)
    assert r.returncode == 0, r.stderr[-3000:]
    new = sorted(set((ROOT / "out").glob("*")) - before)
    assert new, "run.py made no output folder"
    video = new[-1] / lang / f"video_{lang}.mp4"
    info = probe(video)
    kinds = {s["codec_type"] for s in info["streams"]}
    size = next((s["width"], s["height"]) for s in info["streams"] if s["codec_type"] == "video")
    assert kinds >= {"video", "audio"} and size == (1920, 1080), info
    assert float(info["format"]["duration"]) > 30, info
    # the photo really is on screen: the plain background is dark blue and has no orange disc
    frame = new[-1] / "check.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "2", "-i", str(video), "-frames:v", "1", str(frame)], check=True)
    px = list(Image.open(frame).convert("RGB").resize((96, 54)).crop((30, 10, 66, 44)).getdata())
    orange = sum(1 for a, b, c in px if a > 110 and a > c + 50)
    assert orange > len(px) * 0.15, f"the picture is missing from the video ({orange} of {len(px)})"
    print("ok render", channel or "ds", f"{float(info['format']['duration']):.0f}s", size)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
