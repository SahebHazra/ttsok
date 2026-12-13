"""customtkinter front-end wired to the Session / Player backend.

All heavy work runs in background threads; the UI only reads an event queue.
"""
import queue
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

import config
import speedfx
from engine import Session
from player import Player, find_player
from storage import save_session
from text_utils import chunk_text, clean_text

ctk.set_appearance_mode("dark")          # "light" | "dark" | "system"
ctk.set_default_color_theme("blue")

ACCENT = "#4F8EF7"
CARD = ("#EDEEF2", "#1C1E26")
BG = ("#F6F7FA", "#13141A")
MUTED = ("gray40", "gray60")


def discover_voices(root):
    return {p.stem: p for p in sorted(Path(root).rglob("*.onnx"))}


def read_text_source(widget, order=("primary", "clipboard")):
    """Selection / clipboard text (xclip first, Tk as fallback)."""
    if shutil.which("xclip"):
        for sel in order:
            try:
                out = subprocess.run(["xclip", "-o", "-selection", sel],
                                     capture_output=True, text=True, timeout=2).stdout
            except Exception:
                out = ""
            if out.strip():
                return out
    for sel in (s.upper() for s in order):
        try:
            out = widget.selection_get(selection=sel)
        except Exception:
            out = ""
        if out.strip():
            return out
    return ""


class App(ctk.CTk):
    def __init__(self, autoplay=False):
        super().__init__(fg_color=BG)
        self.title("TTS OK")
        self.geometry("780x680")
        self.minsize(640, 560)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.events = queue.Queue()
        self.cache_dir = Path(tempfile.mkdtemp(prefix="ttsok_"))
        self.player_cmd = find_player()
        self.voices = discover_voices(config.VOICES_DIR)
        self.session = None
        self.player = None
        self.mode = "idle"                   # idle | playing | paused
        self._closing = False
        self._speed_job = None

        self._build_settings()
        self._build_editor()
        self._build_player()
        self._build_statusbar()
        self._check_setup()

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self._poll)
        if autoplay and not self.problems:
            self.after(300, self.start)

    # ------------------------------------------------------------ layout
    def _card(self, row):
        f = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16)
        f.grid(row=row, column=0, sticky="nsew", padx=18, pady=(0, 12))
        return f

    def _build_settings(self):
        card = self._card(0)
        card.grid_configure(pady=(18, 12))
        card.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(card, text="TTS OK", font=ctk.CTkFont(size=22, weight="bold")
                     ).grid(row=0, column=0, columnspan=4, sticky="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(card, text="Text to natural speech, offline", text_color=MUTED
                     ).grid(row=1, column=0, columnspan=4, sticky="w", padx=18)

        ctk.CTkLabel(card, text="Voice", text_color=MUTED
                     ).grid(row=2, column=0, padx=(18, 8), pady=14, sticky="w")
        names = list(self.voices) or ["(no voices found)"]
        self.voice = ctk.CTkOptionMenu(card, values=names, width=230, corner_radius=10,
                                       fg_color=ACCENT, button_color=ACCENT)
        self.voice.set(next((n for n in names if config.DEFAULT_VOICE in n), names[0]))
        self.voice.grid(row=2, column=1, pady=14, sticky="w")

        box = ctk.CTkFrame(card, fg_color="transparent")
        box.grid(row=2, column=2, padx=18, sticky="e")
        ctk.CTkLabel(box, text="Speed", text_color=MUTED).pack(side="left", padx=(0, 8))
        self.speed = ctk.CTkSlider(box, from_=0.6, to=1.6, number_of_steps=20, width=150,
                                   command=self._on_speed)
        self.speed.set(1.0)
        self.speed.pack(side="left")
        self.speed_lbl = ctk.CTkLabel(box, text="1.00x", width=48)
        self.speed_lbl.pack(side="left", padx=(8, 0))
        if not speedfx.AVAILABLE:
            self.speed.configure(state="disabled")
            self.speed_lbl.configure(text="pip install numpy", width=110)

    def _build_editor(self):
        card = self._card(1)
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(0, weight=1)

        self.text = ctk.CTkTextbox(card, wrap="word", corner_radius=12, font=ctk.CTkFont(size=15),
                                   border_width=1, border_color=("gray75", "gray28"))
        self.text.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=14, pady=(14, 8))
        self.text.bind("<KeyRelease>", lambda e: self._update_count())
        self.text.bind("<Control-Return>", lambda e: (self.start(), "break")[1])

        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 12))
        for label, cmd in (("Paste selection", lambda: self._fill(("primary", "clipboard"))),
                           ("Paste clipboard", lambda: self._fill(("clipboard", "primary"))),
                           ("Clear", self._clear)):
            ctk.CTkButton(bar, text=label, command=cmd, width=120, height=32, corner_radius=10,
                          fg_color="transparent", border_width=1, border_color=("gray65", "gray35"),
                          text_color=("gray15", "gray85"), hover_color=("gray85", "gray25")
                          ).pack(side="left", padx=(0, 8))

        right = ctk.CTkFrame(card, fg_color="transparent")
        right.grid(row=1, column=1, sticky="e", padx=14, pady=(0, 12))
        self.linebreak = ctk.CTkSwitch(right, text="Line break = sentence end")
        self.linebreak.select()
        self.linebreak.pack(side="left", padx=(0, 14))
        self.count_lbl = ctk.CTkLabel(right, text="0 words", text_color=MUTED)
        self.count_lbl.pack(side="left")

    def _build_player(self):
        card = self._card(2)
        card.grid_columnconfigure(0, weight=1)
        self.now_lbl = ctk.CTkLabel(card, text="Nothing playing", anchor="w",
                                    font=ctk.CTkFont(size=14), text_color=MUTED)
        self.now_lbl.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 6))
        self.progress = ctk.CTkProgressBar(card, height=8, corner_radius=4, progress_color=ACCENT)
        self.progress.set(0)
        self.progress.grid(row=1, column=0, sticky="ew", padx=18)
        self.part_lbl = ctk.CTkLabel(card, text="Part 0 / 0", text_color=MUTED, anchor="w")
        self.part_lbl.grid(row=2, column=0, sticky="w", padx=18, pady=(4, 0))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=3, column=0, pady=(6, 16))

        def small(text, cmd, **kw):
            b = ctk.CTkButton(row, text=text, command=cmd, width=46, height=46, corner_radius=23,
                              font=ctk.CTkFont(size=15), fg_color=("gray80", "gray25"),
                              hover_color=("gray70", "gray32"), text_color=("gray10", "gray90"), **kw)
            return b

        small("|<", lambda: self.jump(-1)).pack(side="left", padx=8)
        self.play_btn = ctk.CTkButton(row, text="Play", command=self.toggle, width=84, height=56,
                                      corner_radius=28, font=ctk.CTkFont(size=16, weight="bold"),
                                      fg_color=ACCENT, hover_color="#3C79E0")
        self.play_btn.pack(side="left", padx=8)
        small(">|", lambda: self.jump(1)).pack(side="left", padx=8)
        small("Stop", self.stop).pack(side="left", padx=(20, 8))
        self.save_btn = small("Save", self.save)
        self.save_btn.pack(side="left", padx=8)

    def _build_statusbar(self):
        self.status = ctk.CTkLabel(self, text="Ready", anchor="w", text_color=MUTED)
        self.status.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 10))

    def _check_setup(self):
        self.problems = []
        if not shutil.which(config.PIPER_BIN):
            self.problems.append(f"Piper not found at {config.PIPER_BIN} (set PIPER_BIN).")
        if not self.player_cmd:
            self.problems.append("No audio player found (install paplay, aplay, ffplay or mpv).")
        if not self.voices:
            self.problems.append(f"No .onnx voices under {config.VOICES_DIR} (set TTS_VOICES_DIR).")
        if self.problems:
            self.play_btn.configure(state="disabled")
            self.status.configure(text="Setup problem - see message")
            self.after(200, lambda: messagebox.showerror("TTS OK - setup", "\n".join(self.problems)))

    # ------------------------------------------------------------ helpers
    def _on_speed(self, v):
        self.speed_lbl.configure(text=f"{float(v):.2f}x")
        if self._speed_job:
            self.after_cancel(self._speed_job)
        self._speed_job = self.after(400, self._apply_speed)     # wait until slider settles

    def _apply_speed(self):
        self._speed_job = None
        if not self.session:
            return
        spd = round(self.speed.get(), 2)
        self.session.set_speed(spd)
        if self.mode in ("playing", "paused") and self.player:
            self.player.retune()                                 # same spot, new speed
            if self.mode == "paused":
                self.status.configure(text=f"Paused - speed {spd:.2f}x, press Resume")

    def _update_count(self):
        self.count_lbl.configure(text=f"{len(self.text.get('1.0', 'end').split())} words")

    def _fill(self, order):
        txt = read_text_source(self, order).strip()
        if txt:
            self.text.delete("1.0", "end")
            self.text.insert("1.0", txt)
            self._update_count()
            self.status.configure(text="Text loaded")
        else:
            self.status.configure(text="Selection and clipboard are empty")

    def _clear(self):
        self.text.delete("1.0", "end")
        self._update_count()

    def _set_mode(self, mode):
        self.mode = mode
        self.play_btn.configure(text={"idle": "Play", "playing": "Pause", "paused": "Resume"}[mode])

    def _stop_all(self):
        if self.player:
            self.player.stop()
        if self.session:
            self.session.close()
        self.player = self.session = None

    # ------------------------------------------------------------ actions
    def toggle(self):
        if self.mode == "idle":
            self.start()
        elif self.player:
            paused = self.player.toggle_pause()
            self._set_mode("paused" if paused else "playing")
            self.status.configure(text="Paused" if paused else "Playing")

    def start(self):
        if self.problems:
            return
        raw = self.text.get("1.0", "end").strip()
        if not raw:
            raw = read_text_source(self).strip()
            if raw:
                self.text.insert("1.0", raw)
                self._update_count()
        if not raw:
            self.status.configure(text="Nothing to read - type text or select some first")
            return
        chunks = chunk_text(clean_text(raw, bool(self.linebreak.get())),
                            config.FIRST_CHUNK_WORDS, config.CHUNK_WORDS)
        if not chunks:
            return
        self._stop_all()
        session = Session(chunks, self.voices[self.voice.get()], round(self.speed.get(), 2),
                          self.cache_dir, config.PIPER_BIN, config.PREFETCH)
        player = Player(session, self.player_cmd)
        player.on_event = lambda kind, idx, p=player: self.events.put((p, kind, idx))
        self.session, self.player = session, player
        self.progress.set(0)
        self.part_lbl.configure(text=f"Part 0 / {len(chunks)}")
        self._set_mode("playing")
        self.status.configure(text="Preparing audio...")
        session.start()
        player.play(0)

    def jump(self, delta):
        if not self.player:
            return
        n = len(self.session.chunks)
        if self.player.running and self.mode != "idle":
            i = min(max(self.player.index + delta, 0), n - 1)
        else:                                  # stopped/finished: Next replays, Prev -> last part
            i = 0 if delta > 0 else n - 1
        self.player.play(i)
        self._set_mode("playing")

    def stop(self):
        if self.player:
            self.player.stop()
            self._set_mode("idle")
            self.status.configure(text="Stopped")

    def save(self):
        if not self.session:
            self.status.configure(text="Nothing to save yet")
            return
        s = self.session
        self.save_btn.configure(state="disabled")
        self.status.configure(text="Finishing audio and saving...")

        def work():
            s.ensure_all(lambda: self._closing)
            dest = save_session(s, config.SAVE_ROOT)
            self.events.put((None, "saved", str(dest) if dest else ""))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ events
    def _poll(self):
        try:
            while True:
                pl, kind, val = self.events.get_nowait()
                if pl is not None and pl is not self.player:
                    continue                      # stale event from an old session
                n = len(self.session.chunks) if self.session else 0
                if kind == "chunk":
                    self.part_lbl.configure(text=f"Part {val + 1} / {n}")
                    if self.mode == "playing":
                        self.status.configure(text=f"Preparing part {val + 1}/{n}...")
                elif kind == "playing":
                    self.progress.set((val + 1) / n)
                    if self.mode == "playing":
                        self.status.configure(text=f"Playing part {val + 1}/{n}")
                    words = self.session.chunks[val].split()
                    self.now_lbl.configure(text=" ".join(words[:14]) + (" ..." if len(words) > 14 else ""),
                                           text_color=("gray10", "gray95"))
                elif kind == "error":
                    self.status.configure(text=f"Part {val + 1} failed to generate - skipped")
                elif kind == "finished":
                    self._set_mode("idle")
                    self.status.configure(text="Finished. Next = replay, Prev = last part")
                elif kind == "saved":
                    self.save_btn.configure(state="normal")
                    self.status.configure(text=f"Saved to {val}" if val else "Nothing to save")
        except queue.Empty:
            pass
        if not self._closing:
            self.after(100, self._poll)

    def close(self):
        self._closing = True
        self._stop_all()
        shutil.rmtree(self.cache_dir, ignore_errors=True)
        self.destroy()

    def run(self):
        self.mainloop()
