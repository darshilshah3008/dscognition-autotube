"""One-off test: can a free open-source model (Chatterbox Multilingual, MIT) speak in the owner's voice on a
GitHub runner, and how long does it take? Writes out/voice/*.wav and prints seconds of audio per second of work."""
import time, pathlib, torch, torchaudio as ta

_load = torch.load
torch.load = lambda *a, **k: _load(*a, **{**k, "map_location": torch.device("cpu")})   # the runner has no GPU

from chatterbox.mtl_tts import ChatterboxMultilingualTTS

REF = str(pathlib.Path(__file__).with_name("reference.wav"))
OUT = pathlib.Path("out/voice"); OUT.mkdir(parents=True, exist_ok=True)
LINES = [
    ("hinglish_1", "hi", "नमस्कार, मैं दर्शिल शाह हूँ। मैं एक embedded software engineer हूँ, और यह channel मैं AI tools की मदद से बनाता हूँ।"),
    ("hinglish_2", "hi", "India का defence sector अब private companies और startups के लिए खुल रहा है। सवाल यह है कि इसमें आपके लिए मौका कहाँ है?"),
    ("english_1", "en", "Edge AI is where AI meets real hardware. The model runs on the device itself, not in a data center."),
]
t0 = time.time(); model = ChatterboxMultilingualTTS.from_pretrained(device="cpu"); print(f"model loaded in {time.time()-t0:.0f}s")
for name, lang, text in LINES:
    t = time.time(); wav = model.generate(text, language_id=lang, audio_prompt_path=REF)
    ta.save(str(OUT / f"{name}.wav"), wav, model.sr)
    secs = wav.shape[-1] / model.sr
    print(f"{name}: {secs:.1f}s of audio in {time.time()-t:.0f}s of work ({(time.time()-t)/secs:.1f}x real time)")
