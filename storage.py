"""Save a session as one merged MP3 (WAV fallback) plus a README of the parts."""
import shutil
import subprocess
import wave
from datetime import datetime

import config

def merge_wavs(paths, out):
    with wave.open(str(out), "wb") as w:
        for k, p in enumerate(paths):
            with wave.open(str(p), "rb") as r:
                if k == 0:
                    w.setparams(r.getparams())
                w.writeframes(r.readframes(r.getnframes()))

def _to_mp3(wav_path, mp3_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav_path),
           "-codec:a", "libmp3lame", "-q:a", str(config.MP3_QUALITY), str(mp3_path)]
    try:
        ok = subprocess.run(cmd, capture_output=True).returncode == 0
    except OSError:
        ok = False
    if ok and mp3_path.exists() and mp3_path.stat().st_size > 0:
        return True
    mp3_path.unlink(missing_ok=True)     # never leave a broken mp3
    return False

def save_session(session, root):
    parts = [(i, session.chunks[i], session.paths[i])        # original, un-stretched audio
             for i in range(len(session.chunks)) if session.ready[i]]
    if not parts:
        return None
    now = datetime.now()
    dest = root / now.strftime("%A-%d-%m") / f"ttsok-({now.strftime('%H-%M-%S')})"
    dest.mkdir(parents=True, exist_ok=True)
    wav = dest / "full.wav"
    merge_wavs([p for _, _, p in parts], wav)
    mp3 = dest / "full.mp3"
    if _to_mp3(wav, mp3):
        wav.unlink(missing_ok=True)
        audio = mp3
    else:                                # no ffmpeg -> keep lossless WAV
        audio = wav
    lines = ["TTS Audio Parts Info", f"Generated on {now.strftime('%c')}",
             f"Audio: {audio.name}", ""]
    for i, text, _ in parts:
        w = text.split()
        lines.append(f"Part{i + 1}  -->  {' '.join(w[:10])} ...........  -->  {' '.join(w[-10:])}")
    (dest / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return audio