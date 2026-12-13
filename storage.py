"""Save a session as one merged WAV plus a README of the parts."""
import wave
from datetime import datetime


def merge_wavs(paths, out):
    with wave.open(str(out), "wb") as w:
        for k, p in enumerate(paths):
            with wave.open(str(p), "rb") as r:
                if k == 0:
                    w.setparams(r.getparams())
                w.writeframes(r.readframes(r.getnframes()))


def save_session(session, root):
    parts = [(i, session.chunks[i], session.play_path(i))
             for i in range(len(session.chunks))
             if session.ready[i] and session.play_path(i).exists()]
    if not parts:
        return None
    now = datetime.now()
    dest = root / now.strftime("%A-%d-%m") / f"ttsok-({now.strftime('%H-%M-%S')})"
    dest.mkdir(parents=True, exist_ok=True)
    merge_wavs([p for _, _, p in parts], dest / "full.wav")
    lines = ["TTS Audio Parts Info", f"Generated on {now.strftime('%c')}", ""]
    for i, text, _ in parts:
        w = text.split()
        lines.append(f"Part{i + 1}  -->  {' '.join(w[:10])} ...........  -->  {' '.join(w[-10:])}")
    (dest / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest
