"""Settings. Environment variables override the defaults."""
import os
import shutil
from pathlib import Path

HOME = Path.home()
PIPER_BIN = os.environ.get("PIPER_BIN") or shutil.which("piper") or "/usr/local/bin/piper"
VOICES_DIR = Path(os.environ.get("TTS_VOICES_DIR", HOME / "Scripts/Models/TTS/piper-tts/Voices"))
DEFAULT_VOICE = "ryan-medium"          # substring matched against voice names
SAVE_ROOT = HOME / "Music" / "ttsok"

FIRST_CHUNK_WORDS = 40    # small first chunk -> audio starts quickly
CHUNK_WORDS = 120         # later chunks are bigger -> more natural flow
PREFETCH = 2              # chunks generated ahead of the one playing

# When the speed changes mid-part, resume this many seconds *before* the measured spot.
# (Players start/buffer slightly late, so a tiny overlap is better than skipping a word.)
SEEK_REWIND = 0.25

SPEED_MIN = 0.5
SPEED_MAX = 2.0

MP3_QUALITY = 5   # LAME VBR: 0 = best (~245 kbps), 9 = smallest. 5 (~120 kbps) is plenty for speech.
