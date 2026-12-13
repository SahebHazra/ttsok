"""Sequential chunk playback with pause / resume / jump, using any CLI player."""
import shutil
import signal
import subprocess
import threading


def find_player():
    for name, extra in (("paplay", []), ("aplay", ["-q"]),
                        ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),
                        ("mpv", ["--no-video", "--really-quiet"])):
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

    @property
    def running(self):
        return self._running

    # ---- controls -------------------------------------------------------
    def play(self, index=0):
        with self._lock:
            self._goto, self._stop, self.paused = index, False, False
            self._interrupt_locked()
            if not self._running:
                self._running = True
                threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        with self._lock:
            self._stop, self.paused = True, False
            self._interrupt_locked()

    def toggle_pause(self):
        with self._lock:
            self.paused = not self.paused
            self._signal_locked(signal.SIGSTOP if self.paused else signal.SIGCONT)
        return self.paused

    # ---- internals ------------------------------------------------------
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
            ok = s.wait_ready(idx, self._interrupted)
            with self._lock:
                if self._interrupted():
                    continue
                if ok:
                    self._proc = subprocess.Popen(
                        [*self.cmd, str(s.paths[idx])],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if self.paused:
                        self._signal_locked(signal.SIGSTOP)
                proc = self._proc if ok else None
            if proc is None:
                self.on_event("error", idx)       # failed chunk: skip it
                idx += 1
                continue
            self.on_event("playing", idx)
            proc.wait()
            with self._lock:
                self._proc = None
                advance = not self._interrupted()
            if advance:
                idx += 1
        if finished:
            self.on_event("finished", self.index)
