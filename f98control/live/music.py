"""Music lighting."""
import math

import numpy as np

from .audio import BANDS, Analyzer, Capture
from .base import (BRIGHTNESS, FPS, H, PX, PY, TAU, W, Engine, FlashLimiter, Option, bump, gather, hypot2, light, noise,
                   palette_options, pick, smooth)


class Music(Engine):
    id, name = "music", "Music"
    description = "Reacts to whatever the computer is playing."
    options = [Option("style", "Style", "choice", "bars",
                      (("bars", "Spectrum bars"), ("pulse", "Centre pulse"), ("waves", "Waves"), ("glow", "Calm glow"))),
               *palette_options("neon"),
               Option("sensitivity", "Sensitivity", "range", 100, min=25, max=300, step=5, unit="%"),
               Option("auto", "Adjust to the volume", "toggle", True),
               Option("smoothing", "Smoothing", "range", 4, min=0, max=9),
               Option("idle", "Soft glow when silent", "toggle", True), BRIGHTNESS]

    capture = Capture           # tests put a stand-in here

    def __init__(self, seed=0, **values):
        super().__init__(seed, **values)
        self._cap = None

    def open(self):
        self.a, self.limit = Analyzer(), FlashLimiter()
        self.before, self.quiet, self.phase = None, 1.0, 0.0
        self.peaks, self.rings, self.slow = np.zeros(BANDS), [], np.zeros(3)
        self._cap = type(self).capture()

    def close(self):
        cap, self._cap = self._cap, None
        if cap:
            cap.close()

    def render(self, t):
        dt = 1 / FPS if self.before is None else min(max(t - self.before, 0.001), 0.2)
        self.before = t
        v = self.values
        a = self.a.update(self._cap.latest(), v["sensitivity"] / 100, v["smoothing"], v["auto"], dt)
        self.quiet = min(self.quiet + dt / 1.5, 1) if a.silent or a.level < 0.01 else max(self.quiet - dt / 0.25, 0)
        self.message = "Nothing is playing." if self.quiet >= 1 else ""
        self.phase += dt * (0.6 + 2.2 * a.level)
        rgb = getattr(self, "_" + v["style"])(a, dt)
        if v["idle"] and self.quiet > 0:
            breath = 0.30 + 0.07 * np.sin(t * 0.8 + PX * 0.35)
            rgb = np.maximum(rgb, pick(self.lut(), PX / W) * light(breath * self.quiet)[:, None])
        return self.limit(t, gather(np.clip(rgb, 0, 1)))

    def _bars(self, a, dt):
        """Spectrum bars from the bottom row, each with a peak that sinks slowly."""
        self.peaks = np.maximum(a.bands, self.peaks - 0.45 * dt)
        at = PX / W * BANDS - 0.5
        level, peak = (np.interp(at, np.arange(BANDS), b) for b in (a.bands, self.peaks))
        up = H - PY - 0.4                                   # keys above the bottom row
        full = H - 0.2
        fill = np.clip(level * full * 1.1 - up, 0, 1) * smooth(0.01, 0.06, level)
        tip = 0.85 * bump(peak * full * 1.1 - 0.6 - up, 0.55) * smooth(0.04, 0.12, peak)
        shade = 0.62 + 0.38 * np.clip(up / np.maximum(level * full, 0.5), 0, 1)     # brighter towards the top
        c = pick(self.lut(), PX / W)
        return c * np.maximum(light(fill * shade), light(tip))[:, None] + c * light(0.13 * (1 - self.quiet))

    def _pulse(self, a, dt):
        """A core that swells with the bass and sends out a ring on each beat."""
        if a.beat and a.level > 0.02:
            self.rings.append([0.6, 0.55 + 0.45 * a.level])
        d = hypot2(PX - W / 2, (PY - H / 2) * 1.35)
        reach = W / 2 + 1
        size = 0.6 + 8.0 * a.bass
        core = (1 - smooth(size * 0.45, size + 1.2, d)) * min(0.25 + a.bass * 1.3 + a.level * 0.3, 1) * smooth(0, .05, a.level)
        lut = self.lut()
        rgb = pick(lut, d / reach) * light(core)[:, None]
        for r in self.rings:
            r[0] += dt * 10.5
            ring = bump(d - r[0], 1.05) * r[1] * max(1 - r[0] / (reach + 1), 0) ** 0.6
            rgb = np.maximum(rgb, light(ring)[:, None] * pick(lut, d / reach))
        self.rings = [r for r in self.rings if r[0] < reach + 1]
        return rgb + pick(lut, np.ones(1)) * light(0.12 * (1 - self.quiet))

    def _waves(self, a, dt):
        """Two ribbons, for low and high sounds, that swing wider as their part gets louder."""
        lut = self.lut()
        amps = 0.65 * a.bass + 0.35 * a.mid, 0.35 * a.mid + 0.65 * a.treble
        v = np.stack([bump(PY - H / 2 - (0.3 + 3.0 * amp) * np.sin(PX * k + self.phase * speed + start), 0.7 + 0.5 * amp)
                      * smooth(0, 0.3, amp) * min(0.55 + amp, 1)
                      for amp, k, speed, start in zip(amps, (0.30, 0.46), (-1.5, 2.1), (0.0, 2.1))])
        front = v.argmax(0)                                 # the stronger ribbon hides the other: no muddy mixes
        c = pick(lut, np.where(front == 0, 0.0, 1.0) + np.where(front == 0, 0.3, -0.3) * PX / W)
        return c * light(v.max(0))[:, None] + pick(lut, PX / W) * light(0.14 * (1 - self.quiet))

    def _glow(self, a, dt):
        """The whole board breathes slowly with the loudness; colours lean with the sound."""
        now = np.array([a.level, a.bass, a.treble])
        self.slow += (now - self.slow) * np.where(now > self.slow, 1 - math.exp(-dt / 0.5), 1 - math.exp(-dt / 1.6))
        level, bass, treble = self.slow
        cloud = noise(self.seed, PX * 0.16 + self.phase * 0.12, PY * 0.22, self.phase * 0.18)
        hue = 0.5 + 0.9 * (cloud - 0.5) + 0.5 * (treble - bass) + 0.12 * math.sin(self.phase * 0.23 * TAU / 4)
        return pick(self.lut(), hue) * light((0.12 + 0.95 * level) * (0.55 + 0.6 * cloud))[:, None]
