"""Make expression variants of the presenter's real photos (serious, surprised, sceptical, pointing) with an
image-editing model on Hugging Face (FLUX.1 Kontext), for emotion-led thumbnails.

Runs on GitHub Actions (the "Presenter expressions" workflow), because the runners can reach Hugging Face.
Nothing here is used by the daily pipeline directly: the results go to the expressions-preview branch, a person
checks that each one still looks like the presenter, and only approved ones are cut out and added to
assets/presenter/ with the expression in the file name (e.g. 12_jacket_serious.png).

    python tools/expressions.py --out out/expressions [--sources a.png b.png] [--only serious,surprised]

Set HF_TOKEN for a larger free GPU allowance; without it the anonymous allowance may run out after a few images,
in which case the images made so far are kept and the run says so.
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
KEEP = ("This must stay the same real person: keep his round face shape, full cheeks, jawline, eyes, eyebrows, nose, "
        "skin tone and hairstyle exactly as they are. He is clean-shaven with only light stubble: do NOT add a beard "
        "or a moustache and do not make the face thinner. Keep the same clothes, lighting and camera angle. "
        "Photorealistic photo, not a drawing.")
# 29 Nov 2026: a first run with "same beard" in this text gave him a full beard and a thinner face. Every result
# must be checked against the original photo before use.
PROMPTS = {
    "serious": "Change only his facial expression to serious and concerned: no smile, lips closed, a slight frown, "
               "eyes looking straight at the camera. " + KEEP,
    "surprised": "Change only his facial expression to genuinely surprised: eyebrows raised high, eyes wide open, "
                 "mouth slightly open, looking at the camera. " + KEEP,
    "doubt": "Change only his facial expression to sceptical: one eyebrow raised, lips pressed together and pulled "
             "slightly to one side, eyes looking at the camera with doubt. " + KEEP,
    "point": "Make him point with his right hand towards the left edge of the picture at chest height, index finger "
             "extended, with a serious, confident face looking at the camera. " + KEEP,
}
SPACES = ("black-forest-labs/FLUX.1-Kontext-Dev", "mcp-tools/FLUX.1-Kontext-Dev")


def flat(src: Path, dst: Path) -> Path:
    """The cut-out on a plain grey background (the model works on ordinary photos)."""
    im = Image.open(src).convert("RGBA")
    bg = Image.new("RGBA", im.size, (150, 150, 150, 255))
    bg.alpha_composite(im)
    bg.convert("RGB").save(dst, "JPEG", quality=95)
    return dst


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/expressions")
    ap.add_argument("--sources", nargs="*", default=[
        "assets/presenter/11_real_jacket_smile.png", "assets/presenter/01_suit.png",
        "assets/presenter/10_real_beach_smile.png"])
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    from gradio_client import Client, handle_file

    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    wanted = [k for k in PROMPTS if not a.only or k in a.only.split(",")]
    token = os.environ.get("HF_TOKEN") or None
    client, space = None, None
    for sp in SPACES:
        for kw in (("token",), ("hf_token",)) if token else ((),):
            try:   # gradio_client 2.x calls it token, 1.x hf_token
                client = Client(sp, **({kw[0]: token} if kw else {}))
                space = sp
                break
            except TypeError:
                continue
            except Exception as e:  # noqa: BLE001
                print(f"space {sp} not available: {e}")
                break
        if client:
            break
    if not client:
        print("no image-editing space reachable")
        return 1
    print(f"using {space}, token: {'yes' if token else 'no (anonymous allowance)'}")
    done, failed = [], []
    for src in a.sources:
        src = ROOT / src
        base = flat(src, out / f"{src.stem}__input.jpg")
        for expr in wanted:
            name = f"{src.stem}__{expr}"
            try:
                try:
                    res = client.predict(input_image=handle_file(str(base)), prompt=PROMPTS[expr], seed=a.seed,
                                         randomize_seed=False, guidance_scale=2.5, steps=28, api_name="/infer")
                except (TypeError, ValueError) as e:
                    if not done and not failed:
                        print("call failed, the space's interface is:")
                        client.view_api()
                    raise e
                img = res[0] if isinstance(res, (list, tuple)) else res
                path = img.get("path") if isinstance(img, dict) else img
                dst = out / f"{name}.png"
                Image.open(path).save(dst)
                done.append(name)
                print(f"OK   {name}")
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                failed.append({"name": name, "error": msg[:300]})
                print(f"FAIL {name}: {msg[:300]}")
                if "quota" in msg.lower() or "exceeded" in msg.lower():
                    print("GPU allowance used up; keeping what was made. Add an HF_TOKEN secret for more.")
                    break
        else:
            continue
        break
    (out / "summary.json").write_text(json.dumps({"space": space, "done": done, "failed": failed}, indent=2))
    for p in out.glob("*__input.jpg"):
        p.unlink()
    print(f"{len(done)} made, {len(failed)} failed")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
