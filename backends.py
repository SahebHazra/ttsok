"""Player backends: native tempo when the player supports it, WSOLA fallback.

  mpv         -> speed/pause/position over IPC (instant, exact)   [no numpy]
  ffplay      -> -af atempo + -ss on restart (no stretch wait)    [no numpy]
  paplay/aplay-> plain WAV; Session stretches with numpy (old path)
"""
import itertools
import json
import os
import shutil
import socket
import tempfile


def _atempo(speed):
    """Older ffmpeg caps atempo at 2.0 -> chain filters (2.5x = 2.0 * 1.25)."""
    parts, s = [], float(speed)
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    parts.append(f"atempo={s:.4f}")
    return ",".join(parts)


class WavBackend:
    """Any plain WAV player; speed handled by speedfx (numpy)."""
    native = live = exact = False

    def __init__(self, cmd, label):
        self._cmd, self.label = cmd, label

    def cmd(self, path, speed=1.0, seek=0.0):
        return [*self._cmd, str(path)]


class FfplayBackend:
    native, live, exact = True, False, False
    label = "ffplay (atempo)"

    def __init__(self, bin):
        self.bin = bin

    def cmd(self, path, speed=1.0, seek=0.0):
        c = [self.bin, "-nodisp", "-autoexit", "-loglevel", "quiet"]
        if abs(speed - 1.0) >= 0.01:
            c += ["-af", _atempo(speed)]
        if seek > 0.05:
            c += ["-ss", f"{seek:.3f}"]          # input option: before the file
        return [*c, str(path)]


class MpvBackend:
    native = live = exact = True
    label = "mpv (native speed)"

    def __init__(self, bin):
        self.bin = bin
        self.sock = os.path.join(tempfile.mkdtemp(prefix="ttsok_mpv_"), "ipc")
        self._ids = itertools.count(1)

    def cmd(self, path, speed=1.0, seek=0.0):
        try:
            os.unlink(self.sock)                 # stale socket from a crash
        except OSError:
            pass
        c = [self.bin, "--no-video", "--really-quiet",
             f"--input-ipc-server={self.sock}", f"--speed={speed:.3f}"]
        if seek > 0.05:
            c.append(f"--start={seek:.3f}")
        return [*c, str(path)]

    # ---- IPC: unix socket, JSON lines, matched by request_id -------------
    def _rpc(self, *command, timeout=0.25):
        rid = next(self._ids)
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(timeout)
                s.connect(self.sock)
                s.sendall((json.dumps({"command": list(command),
                                       "request_id": rid}) + "\n").encode())
                buf = b""
                while True:
                    chunk = s.recv(4096)
                    if not chunk:
                        return False, None
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        try:
                            msg = json.loads(line)
                        except ValueError:
                            continue
                        if msg.get("request_id") == rid:   # skip async events
                            return msg.get("error") == "success", msg.get("data")
        except (OSError, ValueError):
            return False, None                   # caller falls back to restart

    def set_speed(self, speed):
        return self._rpc("set_property", "speed", round(float(speed), 2))[0]

    def set_pause(self, paused):
        return self._rpc("set_property", "pause", bool(paused))[0]

    def position(self):
        ok, v = self._rpc("get_property", "time-pos", timeout=0.1)
        return float(v) if ok and isinstance(v, (int, float)) else None


def find_backend():
    mpv = shutil.which("mpv")
    if mpv:
        return MpvBackend(mpv)
    ffplay = shutil.which("ffplay")
    if ffplay:
        return FfplayBackend(ffplay)
    for name, extra in (("paplay", []), ("aplay", ["-q"])):
        p = shutil.which(name)
        if p:
            return WavBackend([p, *extra], f"{name} (numpy speed)")
    return None