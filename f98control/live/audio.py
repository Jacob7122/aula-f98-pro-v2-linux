"""What the computer is playing: capture with parec, then analysis.

Capture and Analyzer are adapted from the same author's AULA F99 app (MIT). Only the monitor of the
default output is ever opened, never a microphone.
"""
import math
import os
import select
import subprocess
import threading
import time
import weakref

import numpy as np

from .base import LiveError

RATE = 24000            # mono s16
WINDOW = 2048           # samples analysed per frame (85 ms)
BANDS = 20
SINK_POLL = 3.0

NO_TOOL = ("Music lighting needs the programs parec and pactl. Install the PulseAudio tools "
           "(libpulse or pulseaudio-utils), then try again.")
NO_SINK = "No sound output was found. Check that a speaker or headset is selected in the sound settings."


def default_sink():
    try:
        r = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=2,
                           stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise LiveError(NO_TOOL) from None
    except (OSError, subprocess.TimeoutExpired):
        raise LiveError("The sound system is not answering.") from None
    name = r.stdout.strip()
    if r.returncode or not name:
        raise LiveError(NO_SINK)
    return name


def _end(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    proc.stdout.close()


class Capture:
    """A parec child read by a small thread, so frames never wait for the sound system."""

    def __init__(self):
        self.error = None
        self._buf, self._heard = b"", time.monotonic()
        self._lock, self._quit = threading.Lock(), threading.Event()
        self._proc = self._final = self._thread = None
        self._open(default_sink())
        self._thread = threading.Thread(target=self._run, name="f98-audio", daemon=True)
        self._thread.start()

    def _open(self, sink):
        self._drop()
        self.sink = sink
        try:
            # stream.capture.sink keeps PipeWire from ever falling back to a microphone if the output vanishes
            self._proc = subprocess.Popen(
                ["parec", f"--device={sink}.monitor", "--format=s16le", f"--rate={RATE}", "--channels=1", "--raw",
                 "--latency-msec=30", "--client-name=F98 Control", "--stream-name=Music lighting",
                 "--property=stream.capture.sink=true"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            raise LiveError(NO_TOOL) from None
        except OSError as e:
            raise LiveError(f"Could not listen to the sound output: {e.strerror}.") from None
        self._final = weakref.finalize(self, _end, self._proc)     # also runs when the app exits

    def _drop(self):
        if self._final:
            self._final()
        self._proc = self._final = None

    def _run(self):
        failures, poll = 0, time.monotonic() + SINK_POLL
        try:
            while not self._quit.is_set():
                ready = select.select([self._proc.stdout], [], [], 0.1)[0]
                data = os.read(self._proc.stdout.fileno(), 65536) if ready else None
                now = time.monotonic()
                if data:
                    failures = 0
                    with self._lock:
                        self._buf = (self._buf + data)[-4 * WINDOW - len(self._buf + data) % 2:]
                        self._heard = now
                elif data == b"":
                    failures += 1
                    if failures > 3:
                        raise LiveError("Listening to the sound output stopped working.")
                    if self._quit.wait(0.3):
                        break
                    self._open(default_sink())
                if now >= poll:
                    poll = now + SINK_POLL
                    try:
                        sink = default_sink()
                    except LiveError:
                        continue
                    if sink != self.sink and not self._quit.is_set():
                        self._open(sink)
        except LiveError as e:
            self.error = str(e)
        except Exception as e:
            self.error = f"Listening to the sound output failed: {e}"
        finally:
            self._drop()

    def latest(self):
        """The newest WINDOW samples as -1..1; silence when nothing has arrived lately."""
        if self.error:
            raise LiveError(self.error)
        with self._lock:
            buf = self._buf if time.monotonic() - self._heard < 0.25 else b""
        out = np.zeros(WINDOW)
        n = min(len(buf) // 2, WINDOW)
        if n:
            out[-n:] = np.frombuffer(buf, "<i2")[-n:] / 32768
        return out

    def close(self):
        self._quit.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join()
        self._drop()


class Analyzer:
    """Samples -> smoothed 0..1 features: bands, level, bass, mid, treble; plus beat and silent."""
    BEAT_GAP = 0.38     # beats drive bright pulses, so they stay under 3 a second

    def __init__(self):
        self.win = np.hanning(WINDOW)
        self.scale = 2 / self.win.sum()
        edges = np.geomspace(45, 10000, BANDS + 1) * WINDOW / RATE
        self.lo = np.round(edges[:-1]).astype(int)
        self.hi = np.maximum(np.round(edges[1:]).astype(int), self.lo + 1)
        self.tilt = np.linspace(0, 10, BANDS)       # dB; music has less energy in the treble
        self.bands = np.zeros(BANDS)
        self.level = self.bass = self.mid = self.treble = 0.0
        self.beat, self.silent = False, True
        self._avg, self._since, self._loud = 0.0, 9.0, 0.1

    def update(self, samples, gain=1.0, smooth=4, auto=True, dt=1 / 16):
        rms = math.sqrt(float(np.mean(samples * samples))) if len(samples) else 0.0
        self.silent = rms < 5e-4                    # -66 dBFS
        if self.silent:
            raw, level = np.zeros(BANDS), 0.0
        else:
            if auto:                                # follow the volume: up at once, down over some seconds
                self._loud = max(rms, self._loud + (rms - self._loud) * min(dt / 6, 1))
                gain = gain * min(max(0.16 / self._loud, 0.4), 12)
            boost = 20 * math.log10(gain)
            p = np.abs(np.fft.rfft(samples * self.win) * self.scale) ** 2 / 1.5
            c = np.concatenate(([0.0], np.cumsum(p)))
            db = 10 * np.log10(c[self.hi] - c[self.lo] + 1e-12) + self.tilt + boost
            raw = np.clip((db + 55) / 45, 0, 1) ** 1.6
            level = min(max((20 * math.log10(rms) + boost + 50) / 42, 0), 1) ** 1.6
        s, t = min(max(smooth, 0), 10) / 10, dt / 0.05
        up, down = 1 - (0.75 * s) ** t, 1 - (0.94 * s ** 0.5) ** t
        self.bands = self.bands + (raw - self.bands) * np.where(raw > self.bands, up, down)
        self.level += (level - self.level) * (up if level > self.level else down)
        self.bass, self.mid, self.treble = (float(b.mean()) for b in (
            self.bands[:5], self.bands[5:13], self.bands[13:]))
        # a beat is a jump of the unsmoothed low end (or of everything) over its recent average
        punch = 0.7 * float(raw[:5].max()) + 0.3 * float(raw.mean())
        self._since += dt
        self.beat = punch > self._avg * 1.25 + 0.06 and self._since >= self.BEAT_GAP
        if self.beat:
            self._since = 0.0
        self._avg += (punch - self._avg) * min(dt / 0.35, 1)
        return self
