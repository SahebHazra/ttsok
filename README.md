# TTS OK (Python)

Modern customtkinter GUI for the Piper text-to-speech player.

## Setup
    sudo apt install python3-tk xclip      # xclip optional (selection support)
    sudo apt install ffmpeg                # ffmpeg is optional (MP3 saving; falls back to WAV).
    pip install -r requirements.txt        # customtkinter + numpy (speed control)
    python3 main.py
    python3 main.py --selection            # read the current selection immediately (hotkey friendly)


player preference is mpv > ffplay > paplay/aplay; numpy is only required for speed control when using paplay/aplay; new Plain text switch converts markdown input before speaking.

Uses your existing `piper` binary and paplay/aplay/ffplay/mpv.
Overrides: `PIPER_BIN=/path/to/piper`, `TTS_VOICES_DIR=/path/to/Voices`.
Chunk sizes, prefetch, default voice, save folder and `SEEK_REWIND` are in `config.py`.

Buttons
- Stop / Generate (one button): shows "Stop" while audio is playing or paused, "Generate" when idle.
  Generate builds audio for the current text and starts playing as soon as the first part is ready.
- Play: plays what was already generated. Editing the text does NOT regenerate; a hint says to press Generate.
- Speed (0.5x - 2.0x): works while playing or paused and keeps your place in the current part.
- Save: writes the ORIGINAL generated audio (never the speed-adjusted copy) as full.mp3 (needs ffmpeg, otherwise full.wav) plus README.txt.
- Plain text switch: strips Markdown (headings, links, bold, lists, code blocks) before reading.

## Layout
    main.py        entry point
    config.py      settings
    gui.py         customtkinter window
    engine.py      Piper synthesis, background prefetch, cache
    player.py      playback, pause/resume, prev/next
    speedfx.py     pitch-preserving speed change on the WAV (works with any player)
    text_utils.py  Markdown stripping, cleaning + sentence-aware chunking
    storage.py     merged MP3 (WAV fallback) + README saving
