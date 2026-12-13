#!/usr/bin/env python3
"""TTS OK - modern GUI sample (UI only, no TTS backend).

    pip install customtkinter
    python3 ttsok_gui_demo.py

Playback is simulated so you can judge the look and feel.
Search for "TODO" to see where to hook in Session / Player.
"""
import customtkinter as ctk

ctk.set_appearance_mode("dark")          # "light" | "dark" | "system"
ctk.set_default_color_theme("blue")

ACCENT = "#4F8EF7"
CARD = ("#EDEEF2", "#1C1E26")
BG = ("#F6F7FA", "#13141A")
MUTED = ("gray40", "gray60")

VOICES = [
    "en_US-ryan-medium", "en_US-ryan-high", "en_US-amy-medium",
    "en_US-lessac-medium", "hi_IN-pratham-medium",
]


class TTSApp(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=BG)
        self.title("TTS OK")
        self.geometry("780x680")
        self.minsize(640, 560)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.state = "idle"          # idle | playing | paused
        self.pos = 0.0
        self._tick_id = None

        self._build_settings()
        self._build_editor()
        self._build_player()
        self._build_statusbar()

    # ------------------------------------------------------------ layout
    def _card(self, row, **grid):
        f = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16)
        f.grid(row=row, column=0, sticky="nsew", padx=18, pady=(0, 12), **grid)
        return f

    def _build_settings(self):
        card = self._card(0)
        card.grid_configure(pady=(18, 12))
        card.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(card, text="TTS OK", font=ctk.CTkFont(size=22, weight="bold")
                     ).grid(row=0, column=0, columnspan=4, sticky="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(card, text="Text to natural speech, offline", text_color=MUTED
                     ).grid(row=1, column=0, columnspan=4, sticky="w", padx=18)

        ctk.CTkLabel(card, text="Voice", text_color=MUTED).grid(row=2, column=0, padx=(18, 8), pady=14, sticky="w")
        self.voice = ctk.CTkOptionMenu(card, values=VOICES, width=210, corner_radius=10,
                                       fg_color=ACCENT, button_color=ACCENT)
        self.voice.set(VOICES[0])
        self.voice.grid(row=2, column=1, pady=14, sticky="w")

        speed_box = ctk.CTkFrame(card, fg_color="transparent")
        speed_box.grid(row=2, column=2, padx=18, sticky="e")
        ctk.CTkLabel(speed_box, text="Speed", text_color=MUTED).pack(side="left", padx=(0, 8))
        self.speed = ctk.CTkSlider(speed_box, from_=0.6, to=1.6, number_of_steps=20,
                                   width=150, command=self._on_speed)
        self.speed.set(1.0)
        self.speed.pack(side="left")
        self.speed_lbl = ctk.CTkLabel(speed_box, text="1.00x", width=48)
        self.speed_lbl.pack(side="left", padx=(8, 0))

    def _build_editor(self):
        card = self._card(1)
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(0, weight=1)

        self.text = ctk.CTkTextbox(card, wrap="word", corner_radius=12,
                                   font=ctk.CTkFont(size=15), border_width=1,
                                   border_color=("gray75", "gray28"))
        self.text.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=14, pady=(14, 8))
        self.text.insert("1.0", "Paste or type the text you want to hear...")
        self.text.bind("<KeyRelease>", lambda e: self._update_count())

        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 12))
        for label, cmd in (("Paste selection", self._paste_selection),
                           ("Paste clipboard", self._paste_clipboard),
                           ("Clear", self._clear)):
            ctk.CTkButton(bar, text=label, command=cmd, width=120, height=32, corner_radius=10,
                          fg_color="transparent", border_width=1,
                          border_color=("gray65", "gray35"),
                          text_color=("gray15", "gray85"),
                          hover_color=("gray85", "gray25")).pack(side="left", padx=(0, 8))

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

        def small(text, cmd):
            return ctk.CTkButton(row, text=text, command=cmd, width=46, height=46, corner_radius=23,
                                 font=ctk.CTkFont(size=15), fg_color=("gray80", "gray25"),
                                 hover_color=("gray70", "gray32"), text_color=("gray10", "gray90"))

        small("|<", self._prev).pack(side="left", padx=8)
        self.play_btn = ctk.CTkButton(row, text="Play", command=self._toggle, width=84, height=56,
                                      corner_radius=28, font=ctk.CTkFont(size=16, weight="bold"),
                                      fg_color=ACCENT, hover_color="#3C79E0")
        self.play_btn.pack(side="left", padx=8)
        small(">|", self._next).pack(side="left", padx=8)
        small("Stop", self._stop).pack(side="left", padx=(20, 8))
        small("Save", self._save).pack(side="left", padx=8)

    def _build_statusbar(self):
        self.status = ctk.CTkLabel(self, text="Ready", anchor="w", text_color=MUTED)
        self.status.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 10))

    # ----------------------------------------------------------- handlers
    def _on_speed(self, v):
        self.speed_lbl.configure(text=f"{float(v):.2f}x")

    def _update_count(self):
        self.count_lbl.configure(text=f"{len(self.text.get('1.0', 'end').split())} words")

    def _paste_selection(self):
        # TODO: read_text_source(order=("primary", "clipboard"))
        self.status.configure(text="Pasted selection (demo)")

    def _paste_clipboard(self):
        try:
            data = self.clipboard_get()
        except Exception:
            self.status.configure(text="Clipboard is empty")
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", data.strip())
        self._update_count()

    def _clear(self):
        self.text.delete("1.0", "end")
        self._update_count()

    def _toggle(self):
        if self.state == "idle":
            # TODO: build Session(chunks, ...), Player(session, cmd), player.play(0)
            self.pos = 0.0
            self.state = "playing"
            self.now_lbl.configure(text="Hello world, this is the first part of your text ...",
                                   text_color=("gray10", "gray95"))
            self._tick()
        elif self.state == "playing":
            self.state = "paused"             # TODO: player.toggle_pause()
        else:
            self.state = "playing"
            self._tick()
        self._refresh()

    def _prev(self):
        self.pos = max(0.0, self.pos - 0.25)  # TODO: player.play(index - 1)

    def _next(self):
        self.pos = min(1.0, self.pos + 0.25)  # TODO: player.play(index + 1)

    def _stop(self):
        self.state, self.pos = "idle", 0.0    # TODO: player.stop()
        self.progress.set(0)
        self.now_lbl.configure(text="Nothing playing", text_color=MUTED)
        self._refresh()

    def _save(self):
        self.status.configure(text="Saved to ~/Music/ttsok/... (demo)")  # TODO: save_session()

    # --------------------------------------------------------- demo ticker
    def _tick(self):
        if self.state != "playing":
            return
        self.pos += 0.01
        if self.pos >= 1.0:
            self.state, self.pos = "idle", 1.0
            self.now_lbl.configure(text="Finished", text_color=MUTED)
            self._refresh()
            return
        self.progress.set(self.pos)
        self.part_lbl.configure(text=f"Part {int(self.pos * 4) + 1} / 4")
        self._tick_id = self.after(100, self._tick)

    def _refresh(self):
        self.play_btn.configure(text={"idle": "Play", "playing": "Pause", "paused": "Resume"}[self.state])
        self.status.configure(text={"idle": "Ready", "playing": "Playing", "paused": "Paused"}[self.state])
        self.progress.set(self.pos)


if __name__ == "__main__":
    TTSApp().mainloop()
