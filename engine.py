"""Piper synthesis (always normal speed) + per-speed stretched copies.

One worker thread stays `prefetch` chunks ahead of playback.
"""
import hashlib
import itertools
import os
import shutil
import subprocess
import threading
import wave
from pathlib import Path

import speedfx

MIN_WAV = 44  # bytes of a bare WAV header


def _valid(path: Path) -> bool:
    try:
        return path.stat().st_size > MIN_WAV
    except OSError:
        return False


class Synthesizer:
    def __init__(self, piper_bin):
        self.piper = str(piper_bin)
        self._lock = threading.Lock()
        self._procs = set()
        self._killed = False

    def synth(self, text, model, out: Path) -> bool:
        tmp = out.with_name(out.stem + ".part.wav")   # never leave half-written files
        cmd = [self.piper, "-m", str(model), "--output_file", str(tmp)]
        with self._lock:
            if self._killed:
                return False
            try:
                p = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                return False
            self._procs.add(p)
        try:
            p.communicate(text.encode("utf-8"))
        finally:
            with self._lock:
                self._procs.discard(p)
        if p.returncode == 0 and _valid(tmp):
            os.replace(tmp, out)
            return True
        tmp.unlink(missing_ok=True)
        return False

    def kill(self):
        with self._lock:
            self._killed = True
            for p in list(self._procs):
                try:
                    p.kill()
                except OSError:
                    pass


class Session:
    """Chunks + background generation. `speed` can be changed at any time."""

    def __init__(self, chunks, model, speed, cache_dir, piper_bin, prefetch=2, native_speed=False):
        self.chunks = chunks
        self.model = Path(model)
        self.native = native_speed          # player does tempo itself -> never stretch
        self.speed = round(speed, 2) if (native_speed or speedfx.AVAILABLE) else 1.0
        self.prefetch = prefetch
        cache_dir = Path(cache_dir)
        self.cache_dir = cache_dir
        self._tails = itertools.count()
        self.paths = [      # raw (normal speed) audio, cached by voice + text only
            cache_dir / (hashlib.sha1(f"{model}|{c}".encode()).hexdigest()[:20] + ".wav")
            for c in chunks
        ]
        self.ready = [_valid(p) for p in self.paths]
        self.failed = [False] * len(chunks)
        self._synth = Synthesizer(piper_bin)
        self._cond = threading.Condition()
        self._cursor = 0
        self._all = False
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    # ---- public ----------------------------------------------------------
    def start(self):
        self._thread.start()

    def set_cursor(self, i):
        with self._cond:
            self._cursor = i
            self._cond.notify_all()

    def set_speed(self, speed):
        if not (self.native or speedfx.AVAILABLE):
            return
        with self._cond:
            self.speed = round(speed, 2)
            self._cond.notify_all()

    def play_path(self, i, speed=None) -> Path:
        """File the player should play for chunk i at the given (default: current) speed."""
        spd = self.speed if speed is None else speed
        raw = self.paths[i]
        if self.native or abs(spd - 1.0) < 0.01:
            return raw
        return raw.with_name(f"{raw.stem}.x{spd:.2f}.wav")

    def wait_playable(self, i, abort=lambda: False):
        """Block until chunk i is playable at the current speed.
        Returns (path, speed), or (None, None) if failed/aborted."""
        with self._cond:
            while True:
                if self._closed or abort() or self.failed[i]:
                    return None, None
                p = self.play_path(i)
                if self.ready[i] and _valid(p):
                    return p, self.speed
                self._cond.wait(0.15)

    def make_tail(self, path, speed, raw_pos):
        """Copy of `path` starting at `raw_pos` seconds of the ORIGINAL audio.
        None = (almost) nothing left. Lets any player 'seek' without seek support."""
        try:
            with wave.open(str(path), "rb") as r:
                sr, n, params = r.getframerate(), r.getnframes(), r.getparams()
                skip = int(raw_pos / speed * sr)
                if skip >= n - sr // 20:
                    return None
                r.setpos(skip)
                data = r.readframes(n - skip)
        except Exception:
            return path                                    # fall back: play the whole part
        out = self.cache_dir / f"tail-{next(self._tails)}.wav"
        with wave.open(str(out), "wb") as w:
            w.setparams(params)
            w.writeframes(data)
        return out

    def generate_all(self):
        """Ask the worker to generate the original audio of every part (after the playback window)."""
        with self._cond:
            self._all = True
            self._cond.notify_all()

    def ensure_raw(self, abort=lambda: False):
        """Block until every part's ORIGINAL audio exists (used before saving)."""
        with self._cond:
            self._all = True
            self._cond.notify_all()
            while not (self._closed or abort() or
                       all(r or f for r, f in zip(self.ready, self.failed))):
                self._cond.wait(0.2)

    def close(self):
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._synth.kill()

    # ---- worker ----------------------------------------------------------
    def _done(self, i):
        return self.failed[i] or (self.ready[i] and _valid(self.play_path(i)))

    def _next_needed(self):
        n = len(self.chunks)
        for i in range(self._cursor, min(n, self._cursor + self.prefetch + 1)):
            if not self._done(i):             # playback window: raw + current-speed copy
                return i
        if self._all:                         # then everything else, original audio only
            for i in range(n):
                if not (self.ready[i] or self.failed[i]):
                    return i
        return None

    def _run(self):
        while True:
            with self._cond:
                i = None
                while not self._closed:
                    i = self._next_needed()
                    if i is not None:
                        break
                    self._cond.wait()
                if self._closed:
                    return
                speed = self.speed
            raw = self.paths[i]
            try:
                ok = self.ready[i] or _valid(raw) or self._synth.synth(self.chunks[i], self.model, raw)
                if ok:
                    dst = self.play_path(i, speed)
                    if dst != raw and not _valid(dst):
                        try:
                            speedfx.stretch_wav(raw, dst, speed)
                        except Exception:                  # fall back to normal speed audio
                            tmp = dst.with_name(dst.stem + ".part.wav")
                            shutil.copyfile(raw, tmp)
                            os.replace(tmp, dst)
            except Exception:
                ok = False
            with self._cond:
                if self._closed:
                    return
                self.ready[i], self.failed[i] = ok, not ok
                self._cond.notify_all()
