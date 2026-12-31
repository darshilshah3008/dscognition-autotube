"""Take the background hiss out of the cloned voice (31 Dec 2026).

The owner heard "a lot of noise in the back". The 14-second voice sample has a steady hiss about 21 dB under the speech
(his HeyGen clips: 49 dB), and the model copies it: in the published videos the pauses inside a sentence sat at -40
to -46 dB and the gaps between sentences were digital silence, so the hiss switched on and off with every sentence.

Two gentle steps, chosen by adding the same hiss to a clean recording of him and comparing with the original: a light
spectral clean, then turning the pauses down. A strong clean removes more hiss but wears the voice away.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .common import log

RATE, FRAME = 24000, 960          # 40 ms frames


def read(path: Path):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def levels(x):
    """Loudness of each 40 ms frame, in dB."""
    import numpy as np
    n = len(x) // FRAME
    return 20 * np.log10(np.sqrt((x[:n * FRAME].reshape(n, FRAME) ** 2).mean(1)) + 1e-6)


def separation(x) -> float:
    """How far the quietest parts lie under the speech, in dB. About 20 is audible hiss; 45 or more is clean."""
    import numpy as np
    lv = levels(x)
    return float(np.percentile(lv, 90) - np.percentile(lv, 5))


def clean(src: Path, dst: Path, seconds: float | None = None) -> tuple[float, float] | None:
    """Write a cleaned copy of `src` (its first `seconds`) with the same length. Returns the separation before and
    after, or None when it could not be cleaned: the caller then uses the original, a hiss is better than no voice."""
    try:
        import noisereduce
        import numpy as np
        x = read(src)
        if seconds:
            x = x[:int(seconds * RATE)]
        if len(x) < RATE // 2:
            return None
        lv = levels(x)
        n = len(lv)
        quiet = x[:n * FRAME].reshape(n, FRAME)[lv <= np.percentile(lv, 8)].ravel()       # the pauses: hiss alone
        y = noisereduce.reduce_noise(y=x, sr=RATE, y_noise=quiet, stationary=True, prop_decrease=0.9, n_fft=1024,
                                     n_std_thresh_stationary=0.5).astype(np.float32)
        # pauses: anything 15 dB or more under the speech is turned down, slowly enough not to clip word endings
        threshold = min(1.0, max(1e-5, 10 ** ((np.percentile(levels(y), 90) - 15) / 20)))
        tmp = dst.with_name(dst.stem + "_tmp.wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af",
                        f"agate=threshold={threshold:.6f}:ratio=4:range=0.02:attack=4:release=140:knee=6:detection=rms",
                        "-c:a", "pcm_s16le", str(tmp)], input=y.tobytes(), check=True)
        out = read(tmp)
        if abs(len(out) - len(x)) > FRAME:
            raise RuntimeError(f"length changed from {len(x)} to {len(out)} samples")
        tmp.replace(dst)
        return separation(x), separation(out)
    except Exception as e:  # noqa: BLE001
        log.warning("voice not cleaned (%s: %s); using it as it is", type(e).__name__, e)
        return None
