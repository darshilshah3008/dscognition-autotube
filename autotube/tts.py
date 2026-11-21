"""Narration with Microsoft Edge neural voices (free, no key) + caption cues."""
from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path

import edge_tts

from .common import log


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


async def _speak(text: str, voice: str, rate: str, mp3: Path, pitch: str = "+0Hz") -> list[dict]:
    cues = []
    com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="SentenceBoundary")
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "SentenceBoundary":
                cues.append({"start": ch["offset"] / 1e7, "end": (ch["offset"] + ch["duration"]) / 1e7, "text": ch["text"]})
    return cues


def speak(text: str, voice: str, rate: str, mp3: Path, fake: bool = False, pitch: str = "+0Hz") -> tuple[float, list[dict]]:
    """Returns (seconds, sentence cues relative to clip start)."""
    if fake:  # offline test mode: silent audio sized to ~150 wpm
        secs = max(3.0, len(text.split()) / 2.5)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                        "-t", f"{secs:.2f}", "-c:a", "libmp3lame", "-q:a", "6", str(mp3)], check=True)
        return secs, [{"start": 0.0, "end": secs, "text": text}]
    # Microsoft's free voice service sometimes refuses requests for minutes at a time ("No audio was received";
    # on 21 Nov one segment failed 6 tries in 4.5 minutes and the day's Edge video was lost). So: 10 tries over
    # about 15 minutes, and from the 4th try on, plain settings (normal rate and pitch, same voice) in case the
    # service is rejecting the prosody parameters rather than the request.
    tries = 10
    for attempt in range(tries):
        plain = attempt >= 3
        try:
            cues = asyncio.run(asyncio.wait_for(
                _speak(text, voice, "+0%" if plain else rate, mp3, "+0Hz" if plain else pitch), timeout=120))
            if mp3.stat().st_size > 2000:
                if plain:
                    log.warning("tts worked with plain settings (normal rate and pitch) on try %d", attempt + 1)
                return duration(mp3), cues
            raise RuntimeError("empty audio")
        except Exception as e:
            if attempt == tries - 1:
                break
            wait = min(150, 10 * 2 ** attempt)
            log.warning("tts attempt %d failed (%s); retrying in %ds", attempt + 1, e or type(e).__name__, wait)
            time.sleep(wait)
    raise RuntimeError(f"TTS failed after {tries} attempts")


def split_cue(cue: dict, max_chars: int = 84) -> list[dict]:
    """Break a long sentence cue into caption-sized pieces with proportional timing."""
    words, chunks, cur = cue["text"].split(), [], []
    for w in words:
        if cur and len(" ".join(cur + [w])) > max_chars:
            chunks.append(" ".join(cur))
            cur = []
        cur.append(w)
    if cur:
        chunks.append(" ".join(cur))
    total = sum(len(c) for c in chunks) or 1
    t, out = cue["start"], []
    span = cue["end"] - cue["start"]
    for c in chunks:
        d = span * len(c) / total
        out.append({"start": t, "end": t + d, "text": c})
        t += d
    return out


def _ts(t: float) -> str:
    h, rem = divmod(max(0.0, t), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)) % 1000:03d}"


def write_srt(cues: list[dict], path: Path) -> None:
    lines = []
    for i, c in enumerate(cues, 1):
        lines += [str(i), f"{_ts(c['start'])} --> {_ts(c['end'])}", c["text"], ""]
    path.write_text("\n".join(lines), encoding="utf-8")
