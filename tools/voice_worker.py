"""Speaks sentences in the owner's cloned voice with Chatterbox Multilingual (open source, MIT licence).

Runs in its own Python environment (.voice) so its packages cannot disturb the pipeline's. autotube/tts.py starts
it once per run and talks to it over stdin/stdout: one JSON request per line in, one "@@ {json}" reply per line out.
  request: {"text": "...", "lang": "hi", "out": "/path/piece.wav"}      reply: {"ok": true, "secs": 7.9}
"""
import json
import sys

import torch
import torchaudio as ta

_load = torch.load
torch.load = lambda *a, **k: _load(*a, **{**k, "map_location": torch.device("cpu")})   # GitHub runners have no GPU

from chatterbox.mtl_tts import ChatterboxMultilingualTTS   # noqa: E402


def say(obj: dict) -> None:
    sys.stdout.write("@@ " + json.dumps(obj) + "\n")
    sys.stdout.flush()


def main() -> None:
    ref = sys.argv[1]
    try:
        model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    except Exception as e:  # noqa: BLE001
        say({"ready": False, "error": str(e)[:300]})
        return
    say({"ready": True})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            wav = model.generate(req["text"], language_id=req.get("lang", "hi"), audio_prompt_path=ref)
            ta.save(req["out"], wav, model.sr)
            say({"ok": True, "secs": wav.shape[-1] / model.sr})
        except Exception as e:  # noqa: BLE001
            say({"ok": False, "error": str(e)[:300]})


if __name__ == "__main__":
    main()
