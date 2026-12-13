# TTS OK (Python)

Python + Tkinter rewrite of the Bash/zenity Piper player.

## Setup
    sudo apt install python3-tk xclip      # xclip optional (selection support)
    python3 main.py
    python3 main.py --selection            # read current selection immediately

No pip packages needed. Uses the existing `piper` binary and paplay/aplay/ffplay/mpv.

Overrides: `PIPER_BIN=/path/to/piper`, `TTS_VOICES_DIR=/path/to/Voices`.
Other settings (chunk sizes, prefetch, save folder) are in `config.py`.

## Layout
    main.py        entry point
    config.py      settings
    text_utils.py  cleaning + sentence-aware chunking
    engine.py      Piper synthesis, background prefetch, cache
    player.py      playback, pause/resume, next/prev
    storage.py     merged WAV + README saving
    gui.py         Tkinter window
