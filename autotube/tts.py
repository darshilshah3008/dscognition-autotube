"""Narration + caption cues. Two voices:
  - Microsoft Edge neural voices (free, no key): the stock voice, and the fallback.
  - the owner's cloned voice (voice_clone in the config): Chatterbox Multilingual, open source, run on the runner
    itself by tools/voice_worker.py. Free, but about ten times slower than real time on a GitHub runner.
An AI voice either way: the descriptions and the upload declare it."""
from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

import edge_tts

from . import cleanvoice
from .common import ROOT, log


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


CLONE: dict | None = None      # set by configure(); None means the stock voice everywhere
_worker = None
_lines: queue.Queue = queue.Queue()
USED = {"clone": 0, "stock": 0}   # segments spoken by each voice in this run (logged at the end by run.py)


def configure(cfg: dict) -> None:
    """Turn the cloned voice on for this run if the config asks for it and everything it needs is in place.
    Anything missing leaves the stock voice in use: a video in the stock voice is better than no video."""
    global CLONE
    vc = cfg.get("voice_clone") or {}
    if not vc.get("enabled"):
        return
    py = Path(os.environ.get("VOICE_PYTHON") or ROOT / ".voice" / "bin" / "python")
    ref = ROOT / str(vc.get("reference") or "assets/presenter/voice_reference.wav")
    if not py.exists() or not ref.exists():
        log.warning("cloned voice is on in the config but %s is missing; using the stock voice",
                    py if not py.exists() else ref)
        return
    if vc.get("clean", True):      # the model copies the sample's background, so the sample is cleaned first
        (ROOT / "out").mkdir(exist_ok=True)
        tidy = ROOT / "out" / "voice_reference_clean.wav"
        got = cleanvoice.clean(ref, tidy, float(vc.get("reference_seconds") or 0) or None)
        if got:
            ref = tidy
            log.info("voice sample cleaned: background %.0f dB under the speech, was %.0f", got[1], got[0])
    CLONE = {"clean": bool(vc.get("clean", True)), "python": str(py), "reference": str(ref), "replaces": str(vc.get("replaces") or ""),
             "language": str(vc.get("language") or "hi"), "tempo": float(vc.get("tempo") or 1.0)}
    log.info("cloned voice on: it replaces %s (language %s, tempo %.2f)", CLONE["replaces"] or "every voice",
             CLONE["language"], CLONE["tempo"])


def _reply(proc, timeout: float) -> dict:
    """The worker's next "@@ {json}" line; other lines (library chatter) are skipped. Lines arrive through a
    reader thread: select() on the pipe misses lines Python has already buffered (30 Dec 2026: the worker's
    "ready" line sat in the buffer and the run waited 15 minutes for it)."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            line = _lines.get(timeout=5)
        except queue.Empty:
            if proc.poll() is not None:
                raise RuntimeError("the voice worker stopped") from None
            continue
        if line.startswith("@@ "):
            return json.loads(line[3:])
    raise RuntimeError(f"no answer from the voice worker in {timeout:.0f}s")


def _start_worker():
    global _worker
    if _worker is None:
        t = time.time()
        (ROOT / "out").mkdir(exist_ok=True)
        errlog = open(ROOT / "out" / "voice_worker.log", "w")   # the model's own messages, kept with the run's outputs
        _worker = subprocess.Popen([CLONE["python"], str(ROOT / "tools" / "voice_worker.py"), CLONE["reference"]],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errlog,
                                   text=True, bufsize=1)
        threading.Thread(target=lambda: [_lines.put(ln) for ln in _worker.stdout], daemon=True).start()
        first = _reply(_worker, 900)          # first start downloads the model (about 3 GB) unless it is cached
        if not first.get("ready"):
            raise RuntimeError(f"voice model did not load: {first.get('error')}")
        log.info("cloned voice ready in %.0fs", time.time() - t)
    return _worker


def sentences(text: str, limit: int = 260, least: int = 70) -> list[str]:
    """Sentences for the cloned voice: one request each, so every caption cue has a measured length and no request
    is long enough for the model to drift. A sentence over the limit is cut at commas."""
    out = []
    for s in re.split(r"(?<=[.!?।])\s+", text.strip()):
        s = s.strip()
        if not s:
            continue
        if len(s) <= limit:
            out.append(s)
            continue
        cur = ""
        for part in re.split(r"(?<=[,;:])\s+", s):
            if cur and len(cur) + len(part) + 1 > limit:
                out.append(cur)
                cur = part
            else:
                cur = f"{cur} {part}".strip()
        if cur:
            out.append(cur)
    # The model rambles on very short requests (30 Dec 2026: 7 seconds of sound for "14 जुलाई को लॉन्च।"), so short
    # sentences are spoken together with a neighbour: every request is at least `least` characters where it can be.
    merged = []
    for s in out:
        if merged and (len(merged[-1]) < least or len(s) < least) and len(merged[-1]) + len(s) + 1 <= limit:
            merged[-1] = f"{merged[-1]} {s}"
        else:
            merged.append(s)
    return merged


def _clone_speak(text: str, mp3: Path) -> tuple[float, list[dict]]:
    proc = _start_worker()
    tempo, gap = CLONE["tempo"], 0.18
    pieces, cues, t, heard = [], [], 0.0, []
    for i, s in enumerate(sentences(text)):
        wav = mp3.with_name(f"{mp3.stem}_c{i:02d}.wav")
        secs = 0.0
        for attempt in range(2):
            proc.stdin.write(json.dumps({"text": s, "lang": CLONE["language"], "out": str(wav)}) + "\n")
            proc.stdin.flush()
            ans = _reply(proc, 900)
            if not ans.get("ok"):
                raise RuntimeError(f"voice worker: {ans.get('error')}")
            secs = float(ans["secs"])
            # a plausible reading is roughly 8 to 25 characters a second; far outside that the model has skipped
            # words or run on after the sentence, so ask once more
            # (figures are read out as words, so the upper limit is generous)
            if len(s) / 30 <= secs <= len(s) / 4 + 4:
                break
            log.warning("cloned voice gave %.1fs for %d characters (try %d): %s", secs, len(s), attempt + 1, s[:60])
        else:
            raise RuntimeError("cloned voice gave an implausible length twice")
        got = cleanvoice.clean(wav, wav) if CLONE.get("clean") else None
        if got:
            heard.append(got)
        d = secs / tempo
        cues.append({"start": t, "end": t + d, "text": s})
        t += d + gap
        pieces.append(wav)
    if not pieces:
        raise RuntimeError("nothing to speak")
    if heard:
        log.info("voice: background %.0f dB under the speech after cleaning, %.0f before (worst sentence)",
                 min(b for _, b in heard), min(a for a, _ in heard))
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for w in pieces:
        cmd += ["-i", str(w)]
    chain = "".join(f"[{i}:a]aresample=24000,atempo={tempo:.3f},apad=pad_dur={gap}[a{i}];" for i in range(len(pieces)))
    chain += "".join(f"[a{i}]" for i in range(len(pieces))) + f"concat=n={len(pieces)}:v=0:a=1,loudnorm=I=-16:TP=-1.5[out]"
    subprocess.run(cmd + ["-filter_complex", chain, "-map", "[out]", "-ar", "24000", "-ac", "1",
                          "-c:a", "libmp3lame", "-q:a", "3", str(mp3)], check=True)
    for w in pieces:
        w.unlink(missing_ok=True)
    return duration(mp3), cues


def speak(text: str, voice: str, rate: str, mp3: Path, fake: bool = False, pitch: str = "+0Hz") -> tuple[float, list[dict]]:
    """Returns (seconds, sentence cues relative to clip start)."""
    global CLONE
    if CLONE and not fake and (not CLONE["replaces"] or voice == CLONE["replaces"]):
        try:
            out = _clone_speak(text, mp3)
            USED["clone"] += 1
            return out
        except Exception as e:  # noqa: BLE001
            # one voice per video matters less than having a video: the rest of this run uses the stock voice
            log.warning("cloned voice failed (%s); the rest of this run uses the stock voice", e)
            CLONE = None
    if not fake:
        USED["stock"] += 1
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
