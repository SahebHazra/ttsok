"""Tkinter front-end. All heavy work happens in background threads."""
import queue
import shutil
import subprocess
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import config
from engine import Session
from player import Player, find_player
from storage import save_session
from text_utils import chunk_text, clean_text


def discover_voices(root):
    return {p.stem: p for p in sorted(Path(root).rglob("*.onnx"))}


def read_text_source(root, order=("primary", "clipboard")):
    """Selection / clipboard text, like the old xclip logic."""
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
            out = root.selection_get(selection=sel)
        except tk.TclError:
            out = ""
        if out.strip():
            return out
    return ""


class App:
    def __init__(self, autoplay=False):
        self.root = tk.Tk()
        self.root.title("TTS OK")
        self.root.geometry("700x580")
        self.root.minsize(540, 440)
        self.events = queue.Queue()
        self.cache_dir = Path(tempfile.mkdtemp(prefix="ttsok_"))
        self.player_cmd = find_player()
        self.voices = discover_voices(config.VOICES_DIR)
        self.session = None
        self.player = None
        self._closing = False
        self._build()
        self._check_setup()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self._poll)
        if autoplay and not self.problems:
            self.root.after(250, self.play)

    # ---- UI -------------------------------------------------------------
    def _build(self):
        r = self.root
        top = ttk.Frame(r)
        top.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(top, text="Voice").pack(side="left")
        names = list(self.voices) or ["(no voices found)"]
        self.voice = tk.StringVar(value=next((n for n in names if config.DEFAULT_VOICE in n), names[0]))
        ttk.Combobox(top, textvariable=self.voice, values=names, state="readonly",
                     width=30).pack(side="left", padx=6)
        ttk.Label(top, text="Speed").pack(side="left", padx=(14, 0))
        self.speed = tk.DoubleVar(value=1.0)
        self.speed_lbl = ttk.Label(top, text="1.00x", width=6)
        ttk.Scale(top, from_=0.6, to=1.6, variable=self.speed, length=130,
                  command=lambda v: self.speed_lbl.config(text=f"{float(v):.2f}x")
                  ).pack(side="left", padx=6)
        self.speed_lbl.pack(side="left")

        box = ttk.Frame(r)
        box.pack(fill="both", expand=True, padx=10, pady=4)
        self.text = tk.Text(box, wrap="word", undo=True, font=("TkDefaultFont", 11))
        sb = ttk.Scrollbar(box, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<Control-Return>", lambda e: (self.play(), "break")[1])

        tools = ttk.Frame(r)
        tools.pack(fill="x", padx=10)
        ttk.Button(tools, text="Paste selection",
                   command=lambda: self._fill(("primary", "clipboard"))).pack(side="left")
        ttk.Button(tools, text="Paste clipboard",
                   command=lambda: self._fill(("clipboard", "primary"))).pack(side="left", padx=4)
        ttk.Button(tools, text="Clear", command=lambda: self.text.delete("1.0", "end")).pack(side="left")
        self.linebreak = tk.BooleanVar(value=True)
        ttk.Checkbutton(tools, text="Line break = sentence end",
                        variable=self.linebreak).pack(side="right")

        ctrl = ttk.Frame(r)
        ctrl.pack(fill="x", padx=10, pady=8)
        self.btn_play = ttk.Button(ctrl, text="Play", command=self.play)
        self.btn_pause = ttk.Button(ctrl, text="Pause", command=self.toggle_pause)
        self.btn_prev = ttk.Button(ctrl, text="Prev", command=lambda: self.jump(-1))
        self.btn_next = ttk.Button(ctrl, text="Next", command=lambda: self.jump(1))
        self.btn_stop = ttk.Button(ctrl, text="Stop", command=self.stop)
        self.btn_save = ttk.Button(ctrl, text="Save", command=self.save)
        for b in (self.btn_play, self.btn_pause, self.btn_prev, self.btn_next, self.btn_stop):
            b.pack(side="left", padx=2)
        self.btn_save.pack(side="right")

        self.progress = ttk.Progressbar(r, maximum=1, value=0)
        self.progress.pack(fill="x", padx=10)
        self.status = tk.StringVar(value="Ready")
        ttk.Label(r, textvariable=self.status).pack(anchor="w", padx=10, pady=(4, 0))
        self.now = tk.StringVar()
        ttk.Label(r, textvariable=self.now, foreground="gray40").pack(anchor="w", padx=10, pady=(0, 8))

    def _check_setup(self):
        self.problems = []
        if not shutil.which(config.PIPER_BIN):
            self.problems.append(f"Piper not found at {config.PIPER_BIN} (set PIPER_BIN).")
        if not self.player_cmd:
            self.problems.append("No audio player found (install paplay, aplay, ffplay or mpv).")
        if not self.voices:
            self.problems.append(f"No .onnx voices under {config.VOICES_DIR} (set TTS_VOICES_DIR).")
        if self.problems:
            self.btn_play.state(["disabled"])
            self.status.set("Setup problem - see message")
            messagebox.showerror("TTS OK - setup", "\n".join(self.problems))

    def _fill(self, order):
        txt = read_text_source(self.root, order)
        if txt.strip():
            self.text.delete("1.0", "end")
            self.text.insert("1.0", txt.strip())
        else:
            self.status.set("Selection and clipboard are empty")

    # ---- actions --------------------------------------------------------
    def _stop_all(self):
        if self.player:
            self.player.stop()
        if self.session:
            self.session.close()
        self.player = self.session = None

    def play(self):
        if self.problems:
            return
        raw = self.text.get("1.0", "end").strip()
        if not raw:
            raw = read_text_source(self.root).strip()
            if raw:
                self.text.insert("1.0", raw)
        if not raw:
            self.status.set("Nothing to read - type text or select some first")
            return
        chunks = chunk_text(clean_text(raw, self.linebreak.get()),
                            config.FIRST_CHUNK_WORDS, config.CHUNK_WORDS)
        if not chunks:
            return
        self._stop_all()
        session = Session(chunks, self.voices[self.voice.get()], round(self.speed.get(), 2),
                          self.cache_dir, config.PIPER_BIN, config.PREFETCH)
        player = Player(session, self.player_cmd)
        player.on_event = lambda kind, idx, p=player: self.events.put((p, kind, idx))
        self.session, self.player = session, player
        self.progress.configure(maximum=len(chunks), value=0)
        self.btn_pause.config(text="Pause")
        session.start()
        player.play(0)

    def toggle_pause(self):
        if self.player:
            paused = self.player.toggle_pause()
            self.btn_pause.config(text="Resume" if paused else "Pause")
            self.status.set("Paused" if paused else "Playing")

    def jump(self, delta):
        if not self.player:
            return
        n = len(self.session.chunks)
        if self.player.running:
            i = min(max(self.player.index + delta, 0), n - 1)
        else:                                  # finished: Next replays, Prev -> last part
            i = 0 if delta > 0 else n - 1
        self.player.play(i)
        self.btn_pause.config(text="Pause")

    def stop(self):
        if self.player:
            self.player.stop()
            self.btn_pause.config(text="Pause")
            self.status.set("Stopped")

    def save(self):
        if not self.session:
            self.status.set("Nothing to save yet")
            return
        s = self.session
        self.btn_save.state(["disabled"])
        self.status.set("Finishing audio and saving...")

        def work():
            s.ensure_all(lambda: self._closing)
            dest = save_session(s, config.SAVE_ROOT)
            self.events.put((None, "saved", str(dest) if dest else ""))

        threading.Thread(target=work, daemon=True).start()

    # ---- event loop -----------------------------------------------------
    def _poll(self):
        try:
            while True:
                pl, kind, val = self.events.get_nowait()
                if pl is not None and pl is not self.player:
                    continue                      # stale event from an old session
                n = len(self.session.chunks) if self.session else 0
                if kind == "chunk":
                    self.progress.configure(value=val + 1)
                    self.status.set(f"Preparing part {val + 1}/{n}...")
                elif kind == "playing":
                    self.status.set(f"Playing part {val + 1}/{n}")
                    words = self.session.chunks[val].split()
                    self.now.set(" ".join(words[:14]) + (" ..." if len(words) > 14 else ""))
                elif kind == "error":
                    self.status.set(f"Part {val + 1} failed to generate - skipped")
                elif kind == "finished":
                    self.status.set("Finished. Next = replay, Prev = last part")
                    self.btn_pause.config(text="Pause")
                elif kind == "saved":
                    self.btn_save.state(["!disabled"])
                    self.status.set(f"Saved to {val}" if val else "Nothing to save")
        except queue.Empty:
            pass
        if not self._closing:
            self.root.after(100, self._poll)

    def close(self):
        self._closing = True
        self._stop_all()
        shutil.rmtree(self.cache_dir, ignore_errors=True)
        self.root.destroy()

    def run(self):
        self.root.mainloop()
