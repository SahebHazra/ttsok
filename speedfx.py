"""Pitch-preserving speed change (WSOLA) applied to a WAV file.

Players just get a normal WAV, so speed behaves the same with
ffplay / mpv / paplay / aplay.  Needs numpy.
"""
import os
import shutil
import wave

try:
    import numpy as np
    AVAILABLE = True
except ImportError:                      # speed control is disabled without numpy
    np = None
    AVAILABLE = False


def _stretch_channel(x, speed, sr):
    n = len(x)
    N = int(sr * 0.032) // 4 * 4          # ~32 ms frames
    ov = 4 if speed > 1.8 else 2          # more overlap at high speed so no audio is skipped
    Hs = N // ov
    L = N - Hs                            # overlap length compared when picking the join
    tol = int(sr * 0.008)                 # +-8 ms search window
    if n < 4 * N:
        return x.copy()
    win = np.hanning(N + 1)[:-1].astype(np.float32)
    out_len = int(n / speed)
    out = np.zeros(out_len + 4 * N, np.float32)
    wsum = np.zeros_like(out)
    xp = np.concatenate([np.zeros(tol, np.float32), x, np.zeros(3 * tol + 2 * N, np.float32)])

    out[:N] += win * xp[tol:tol + N]
    wsum[:N] += win
    prev = 0
    for k in range(1, out_len // Hs + 1):
        target = int(round(k * Hs * speed))
        if target >= n:
            break
        tmpl = xp[prev + Hs + tol: prev + Hs + tol + L]         # natural continuation
        lo = target - tol
        region = xp[lo + tol: lo + tol + 2 * tol + L]
        s = lo + int(np.argmax(np.correlate(region, tmpl, "valid")))
        out[k * Hs:k * Hs + N] += win * xp[s + tol: s + tol + N]
        wsum[k * Hs:k * Hs + N] += win
        prev = s
    return out[:out_len] / np.maximum(wsum[:out_len], 0.05)


def stretch_wav(src, dst, speed):
    """Write dst = src played `speed` times faster (pitch unchanged)."""
    tmp = dst.with_name(dst.stem + ".part.wav")
    with wave.open(str(src), "rb") as r:
        ch, sw, sr, nframes = r.getnchannels(), r.getsampwidth(), r.getframerate(), r.getnframes()
        raw = r.readframes(nframes)
    if not AVAILABLE or sw != 2 or abs(speed - 1.0) < 0.01:
        shutil.copyfile(src, tmp)
    else:
        data = np.frombuffer(raw, dtype="<i2").reshape(-1, ch).astype(np.float32) / 32768.0
        cols = [_stretch_channel(np.ascontiguousarray(data[:, c]), speed, sr) for c in range(ch)]
        out = np.clip(np.stack(cols, axis=1), -1.0, 1.0)
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(ch)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((out * 32767).astype("<i2").tobytes())
    os.replace(tmp, dst)
