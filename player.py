"""Sequential chunk playback with pause / resume / jump / live speed change.

Works with any CLI player (ffplay, mpv, paplay, aplay): pausing freezes the
process, and a speed change restarts the *current part* from the same spot
using a trimmed WAV, so no player needs seek support.
"""
import shutil
import signal
import subprocess
import threading
import time

import config


def find_player():
    for name, extra in (("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),
                        ("mpv", ["--no-video", "--really-quiet"]),
                        ("paplay", []),
                        ("aplay", ["-q"])):
        path = shutil.which(name)
        if path:
            return [path, *extra]
    return None


class Player:
    def __init__(self, session, cmd):
        self.session = session
        self.cmd = cmd
        self.on_event = lambda kind, idx: None   # kinds: chunk, playing, error, finished
        self.index = 0
        self.paused = False
        self._lock = threading.Lock()
        self._proc = None
        self._goto = None
        self._stop = False
        self._running = False
        # position tracking inside the current part (in seconds of the ORIGINAL audio)
        self._pending_seek = 0.0
        self._cur_raw_pos = 0.0
        self._cur_speed = 1.0
        self._acc = 0.0
        self._since = None

    @property
    def running(self):
        return self._running

    # ---- controls -------------------------------------------------------
    def play(self, index=0):
        with self._lock:
            self._goto, self._stop, self.paused = index, False, False
            self._pending_seek = 0.0
            self._interrupt_locked()
            if not self._running:
                self._running = True
                threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        with self._lock:
            self._stop, self.paused = True, False
            self._pending_seek = 0.0
            self._interrupt_locked()

    def toggle_pause(self):
        with self._lock:
            self.paused = not self.paused
            now = time.monotonic()
            if self._proc is not None:
                if self.paused:
                    if self._since is not None:
                        self._acc += now - self._since
                        self._since = None
                    self._signal_locked(signal.SIGSTOP)
                else:
                    self._since = now
                    self._signal_locked(signal.SIGCONT)
            return self.paused

    def retune(self):
        """Speed changed: continue the current part from the same spot at the new speed.
        Keeps the paused/playing state."""
        with self._lock:
            if not self._running or self._stop:
                return False
            pos = self._position_locked()
            if self._proc is not None:                   # measured from a live process
                pos = max(0.0, pos - config.SEEK_REWIND)
            self._pending_seek = pos
            self._goto = self.index
            self._interrupt_locked()
            return True

    # ---- internals ------------------------------------------------------
    def _position_locked(self):
        if self._proc is None:
            return self._pending_seek
        run = self._acc + (time.monotonic() - self._since if self._since is not None else 0.0)
        return self._cur_raw_pos + run * self._cur_speed

    def _signal_locked(self, sig):
        p = self._proc
        if p and p.poll() is None:
            try:
                p.send_signal(sig)
            except OSError:
                pass

    def _interrupt_locked(self):
        p = self._proc
        if p and p.poll() is None:
            try:
                p.terminate()
                p.send_signal(signal.SIGCONT)   # a stopped process must be resumed to die
            except OSError:
                pass

    def _interrupted(self):
        return self._stop or self._goto is not None

    def _set_seek(self, value):
        with self._lock:
            self._pending_seek = value

    def _run(self):
        idx = 0
        s = self.session
        while True:
            with self._lock:
                if self._goto is not None:
                    idx, self._goto = self._goto, None
                if self._stop or not (0 <= idx < len(s.chunks)):
                    self._running = False
                    finished = not self._stop
                    break
                self.index = idx
            s.set_cursor(idx)
            self.on_event("chunk", idx)
            path, speed = s.wait_playable(idx, self._interrupted)
            with self._lock:
                if self._interrupted():
                    continue
                seek = self._pending_seek
            if path is None:                      # generation failed: skip this part
                self.on_event("error", idx)
                self._set_seek(0.0)
                idx += 1
                continue
            play_file = path
            if seek > 0.05:
                play_file = s.make_tail(path, speed, seek)
                if play_file is None:             # nothing left of this part
                    self._set_seek(0.0)
                    idx += 1
                    continue

            proc = None
            while proc is None:                   # while paused, wait here (no process yet)
                with self._lock:
                    if self._interrupted():
                        break
                    if not self.paused:
                        proc = self._proc = subprocess.Popen(
                            [*self.cmd, str(play_file)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        self._cur_raw_pos, self._cur_speed = seek, speed
                        self._acc, self._since = 0.0, time.monotonic()
                if proc is None:
                    time.sleep(0.05)
            if proc is None:
                if play_file != path:
                    play_file.unlink(missing_ok=True)
                continue

            self.on_event("playing", idx)
            proc.wait()
            with self._lock:
                self._proc, self._since = None, None
                advance = not self._interrupted()
                if advance:
                    self._pending_seek = 0.0
            if play_file != path:
                play_file.unlink(missing_ok=True)
            if advance:
                idx += 1
        if finished:
            self.on_event("finished", self.index)
