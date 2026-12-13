"""Piper synthesis: one worker thread generates chunks ahead of playback."""
import hashlib
import os
import subprocess
import threading
from pathlib import Path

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

    def synth(self, text, model, speed, out: Path) -> bool:
        tmp = out.with_name(out.stem + ".part.wav")   # never leave half-written files
        cmd = [self.piper, "-m", str(model), "--output_file", str(tmp)]
        if abs(speed - 1.0) > 0.01:
            cmd += ["--length_scale", f"{1.0 / speed:.3f}"]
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
    """A list of chunks + background generation that stays `prefetch` ahead."""

    def __init__(self, chunks, model, speed, cache_dir, piper_bin, prefetch=2):
        self.chunks = chunks
        self.model = Path(model)
        self.speed = speed
        self.prefetch = prefetch
        cache_dir = Path(cache_dir)
        self.paths = [
            cache_dir / (hashlib.sha1(f"{model}|{speed:.3f}|{c}".encode()).hexdigest()[:20] + ".wav")
            for c in chunks
        ]
        self.ready = [_valid(p) for p in self.paths]   # cache hit = instant replay
        self.failed = [False] * len(chunks)
        self._synth = Synthesizer(piper_bin)
        self._cond = threading.Condition()
        self._cursor = 0
        self._all = False
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def set_cursor(self, i):
        with self._cond:
            self._cursor = i
            self._cond.notify_all()

    def wait_ready(self, i, abort=lambda: False) -> bool:
        with self._cond:
            while not (self.ready[i] or self.failed[i] or self._closed or abort()):
                self._cond.wait(0.15)
            return self.ready[i]

    def ensure_all(self, abort=lambda: False):
        """Generate every remaining chunk (used before saving)."""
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

    def _next_needed(self):
        lo = 0 if self._all else self._cursor
        hi = len(self.chunks) if self._all else min(len(self.chunks), self._cursor + self.prefetch + 1)
        for i in range(lo, hi):
            if not self.ready[i] and not self.failed[i]:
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
            path = self.paths[i]
            ok = _valid(path) or self._synth.synth(self.chunks[i], self.model, self.speed, path)
            with self._cond:
                if self._closed:
                    return
                self.ready[i], self.failed[i] = ok, not ok
                self._cond.notify_all()
