"""English audio track and English subtitles for the Hindi video.

YouTube lets one video carry several audio tracks. This builds an English narration that follows the Hindi
video's timing exactly: each segment's English speech is fitted into the time its Hindi segment takes, and the
presenter clip keeps its own sound. The result, `audio_en.mp3`, is as long as the video and is attached in
YouTube Studio (Languages -> Add language -> English -> Audio); the API cannot attach audio tracks.
The matching `captions_en.srt` is uploaded automatically.
"""
import logging
import subprocess
from pathlib import Path

from . import tts

log = logging.getLogger("autotube.dub")
MAX_SPEEDUP, MAX_SLOWDOWN = 1.40, 0.90


def _fit(src: Path, out: Path, tempo: float, slot: float) -> None:
    """Change speed without changing pitch, then pad or trim to exactly `slot` seconds."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                    "-af", f"atempo={tempo:.4f},apad", "-t", f"{slot:.3f}",
                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)], check=True)


def build(cfg: dict, script_en: dict, timeline: list[tuple], wd: Path, fake: bool = False):
    """timeline: ("seg", index, start, length) and ("clip", path, start, length) in playing order.
    Returns (audio_path, srt_path)."""
    d = cfg.get("english_dub") or {}
    voice, rate = d.get("voice", "en-IN-PrabhatNeural"), d.get("rate", "+0%")
    pieces, cues_all = [], []
    for n, (kind, ref, start, length) in enumerate(timeline):
        piece = wd / f"dub_{n:02d}.wav"
        if kind == "clip":          # the presenter's welcome keeps its original sound
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ref), "-vn", "-af", "apad",
                            "-t", f"{length:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(piece)],
                           check=True)
        else:
            seg = script_en["segments"][ref]
            mp3 = wd / f"dub_{n:02d}.mp3"
            dur, cues = tts.speak(seg["narration"], voice, rate, mp3, fake=fake)
            room = max(1.0, length - 0.2)
            if dur / MAX_SPEEDUP > length and not fake:   # far too long: have the voice itself speak faster
                dur, cues = tts.speak(seg["narration"], voice, "+25%", mp3, fake=fake)
            tempo = min(MAX_SPEEDUP, max(MAX_SLOWDOWN, dur / room))
            if dur / tempo > length:
                log.warning("english segment %d is %.1fs too long even at %.2fx; its last words are cut",
                            ref + 1, dur / tempo - length, tempo)
            _fit(mp3, piece, tempo, length)
            for c in cues:
                for s in tts.split_cue(c):
                    a, b = start + s["start"] / tempo, min(start + s["end"] / tempo, start + length)
                    if b - a > 0.05:
                        cues_all.append({"start": a, "end": b, "text": s["text"]})
            mp3.unlink(missing_ok=True)
        pieces.append(piece)
    lst = wd / "dub.ffconcat"
    lst.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.resolve().as_posix()}'\n" for p in pieces))
    audio = wd / "audio_en.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "160k",
                    str(audio)], check=True)
    for p in pieces + [lst]:
        p.unlink(missing_ok=True)
    srt = wd / "captions_en.srt"
    tts.write_srt(cues_all, srt)
    return audio, srt
