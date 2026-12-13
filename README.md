# TTS OK (Python)

Modern customtkinter GUI for the Piper text-to-speech player.

## Setup
    sudo apt install python3-tk xclip      # xclip optional (selection support)
    pip install -r requirements.txt        # customtkinter + numpy (speed control)
    python3 main.py
    python3 main.py --selection            # read the current selection immediately (hotkey friendly)

Uses your existing `piper` binary and paplay/aplay/ffplay/mpv.
Overrides: `PIPER_BIN=/path/to/piper`, `TTS_VOICES_DIR=/path/to/Voices`.
Chunk sizes, prefetch, default voice, save folder and `SEEK_REWIND` are in `config.py`.

Speed slider: works while playing or paused and keeps your place in the current part.

## Layout
    main.py        entry point
    config.py      settings
    gui.py         customtkinter window
    engine.py      Piper synthesis, background prefetch, cache
    player.py      playback, pause/resume, prev/next
    speedfx.py     pitch-preserving speed change on the WAV (works with any player)
    text_utils.py  cleaning + sentence-aware chunking
    storage.py     merged WAV + README saving
