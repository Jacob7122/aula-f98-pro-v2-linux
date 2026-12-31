"""Ready-made animations. Every moving part makes a whole number of turns, so each clip loops seamlessly."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import scenes
from .model import Clip, ScreenSpec

TAU = 2 * math.pi


def _timing(spec: ScreenSpec, frames: int, ms: float) -> tuple[int, float]:
    """Fewer frames on a small screen memory, slowed down to keep about the same loop length."""
    n = min(frames, spec.max_frames)
    units = max(1, min(spec.max_delay_units, round(frames * ms / n / spec.delay_unit_ms)))
    return n, units * spec.delay_unit_ms


def _grid(spec: ScreenSpec):
    """x and y from the centre, with the shorter side reaching from -1 to 1."""
    half = min(spec.width, spec.height) / 2
    y, x = np.mgrid[0:spec.height, 0:spec.width].astype(np.float32)
    return (x - (spec.width - 1) / 2) / half, (y - (spec.height - 1) / 2) / half


def _pixels(a: np.ndarray) -> np.ndarray:
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def _clip(name: str, spec: ScreenSpec, frames: list, ms: float) -> Clip:
    return Clip(frames, [ms] * len(frames), name, (spec.width, spec.height), len(frames))


def plasma(spec: ScreenSpec) -> Clip:
    n, ms = _timing(spec, 80, 50)
    x, y = _grid(spec)
    phase_rgb = np.array([0.0, 0.9, 2.1], np.float32)
    frames = []
    for i in range(n):
        t = TAU * i / n
        cx, cy = 0.6 * math.sin(t), 0.6 * math.cos(2 * t)
        v = (np.sin(2.6 * x + t) + np.sin(2.2 * y - t) + np.sin(1.8 * (x + y) + 2 * t)
             + np.sin(4 * np.sqrt((x - cx) ** 2 + (y - cy) ** 2 + 0.05) - t))
        frames.append(_pixels(0.5 + 0.5 * np.sin(1.3 * v[..., None] + t + phase_rgb)))
    return _clip("Plasma", spec, frames, ms)


def starfield(spec: ScreenSpec) -> Clip:
    n, ms = _timing(spec, 90, 40)
    w, h = spec.width, spec.height
    rng = np.random.default_rng(98)
    count = max(80, w * h // 60)
    x, y = rng.uniform(-1, 1, (2, count))
    depth, laps = rng.uniform(0, 1, count), rng.integers(1, 3, count)
    tint = np.array([[1, 1, 1], [0.7, 0.82, 1], [1, 0.88, 0.7]])[rng.integers(0, 3, count)]
    tail = 8
    frames = []
    for i in range(n):
        image = np.zeros((h + 2, w + 2, 3))
        for k in range(tail):  # a few dimmer copies slightly further away make the streak
            z = 1 - (depth + laps * i / n) % 1 + 0.006 * k
            near = np.clip(1.05 - z, 0, 1)
            px, py = w / 2 + x / z * w * 0.3 + 1, h / 2 + y / z * h * 0.3 + 1
            ok = (px >= 0) & (px < w + 1) & (py >= 0) & (py < h + 1)
            ix, iy = px[ok].astype(int), py[ok].astype(int)
            fx, fy = px[ok] - ix, py[ok] - iy
            light = tint[ok] * (near[ok] * 2.2 * (1 - k / tail))[:, None]
            for dx, dy, part in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
                np.add.at(image, (iy + dy, ix + dx), light * part[:, None])
        frames.append(_pixels(image[1:-1, 1:-1]))
    return _clip("Starfield", spec, frames, ms)


def matrix_rain(spec: ScreenSpec) -> Clip:
    n, ms = _timing(spec, 96, 50)
    w, h = spec.width, spec.height
    cell = max(6, min(w, h) // 13)
    rows, cols = -(-h // cell), -(-w // cell)
    glyphs = []
    font = ImageFont.load_default(cell * 1.05)
    for char in "0123456789ABCDEFHKXZ<>*+=#$%&":
        im = Image.new("L", (cell, cell))
        ImageDraw.Draw(im).text((cell / 2, cell / 2), char, 255, font, anchor="mm")
        glyphs.append(np.asarray(im, np.float32) / 255)
    glyphs = np.array(glyphs)

    rng = np.random.default_rng(13)
    lap = rows + 8  # the drop is off screen for a while before it returns
    shape, second = rng.integers(0, len(glyphs), (2, rows, cols))
    swap_at = rng.uniform(0, 1, (rows, cols))
    start, laps, length = rng.uniform(0, lap, cols), rng.integers(1, 4, cols), rng.uniform(6, lap - 4, cols)
    row = np.arange(rows)[:, None]
    frames = []
    for i in range(n):
        behind = (start + laps * lap * i / n - row) % lap  # cells between the drop's head and each row
        glow = np.clip(1 - behind / length, 0, 1) ** 0.8
        head = np.clip(1.3 - behind, 0, 1) * (glow > 0)
        # Each symbol is replaced for half of the loop.
        pick = np.where((i / n + swap_at) % 1 < 0.5, shape, second)
        colour = glow[..., None] * np.array([0.1, 1.15, 0.4]) + head[..., None] * np.array([0.7, 0.4, 0.6])
        image = glyphs[pick][..., None] * colour[:, :, None, None, :]
        frames.append(_pixels(image.transpose(0, 2, 1, 3, 4).reshape(rows * cell, cols * cell, 3)[:h, :w]))
    return _clip("Matrix rain", spec, frames, ms)


def clock_face(spec: ScreenSpec) -> Clip:
    """A decorative clock: the second hand makes one full turn, the other hands rest at ten past ten."""
    longest = spec.max_delay_units * spec.delay_unit_ms
    n = next((c for c in (60, 120, 240) if 60000 / c <= longest and c <= spec.max_frames), min(60, spec.max_frames))
    units = max(1, min(spec.max_delay_units, round(60000 / n / spec.delay_unit_ms)))
    scale = 4
    w, h = spec.width * scale, spec.height * scale
    cx, cy, r = w / 2, h / 2, min(w, h) * 0.47

    def at(turn, radius):
        return cx + math.sin(TAU * turn) * r * radius, cy - math.cos(TAU * turn) * r * radius

    def hand(draw, turn, back, reach, width, colour):
        a, b, half = at(turn, -back), at(turn, reach), width * r / 2
        draw.line((a, b), colour, round(2 * half))
        for px, py in (a, b):
            draw.ellipse((px - half, py - half, px + half, py + half), colour)

    face = Image.new("RGB", (w, h), "#0b0e14")
    draw = ImageDraw.Draw(face)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), "#161b26", "#3a4560", round(r * 0.03))
    for m in range(60):
        major = m % 5 == 0
        draw.line((at(m / 60, 0.82 if major else 0.89), at(m / 60, 0.93)), "#e8ecf5" if major else "#56617c",
                  round(r * (0.035 if major else 0.015)))
    hand(draw, 10 / 12 + 10 / 720, 0, 0.5, 0.07, "#e8ecf5")
    hand(draw, 10 / 60, 0, 0.74, 0.05, "#e8ecf5")
    frames = []
    for i in range(n):
        im = face.copy()
        draw = ImageDraw.Draw(im)
        hand(draw, i / n, 0.16, 0.8, 0.022, "#ff6b4a")
        draw.ellipse((cx - r * 0.055, cy - r * 0.055, cx + r * 0.055, cy + r * 0.055), "#ff6b4a")
        frames.append(np.array(im.reduce(scale)))
    return _clip("Clock face", spec, frames, units * spec.delay_unit_ms)


def gradient_pulse(spec: ScreenSpec) -> Clip:
    n, ms = _timing(spec, 80, 50)
    x, y = _grid(spec)
    radius = np.sqrt(x * x + y * y)
    frames = []
    for i in range(n):
        t = TAU * i / n
        mix = (0.5 + 0.5 * np.sin(1.2 * x * math.cos(t) + 1.2 * y * math.sin(t) + t))[..., None]
        colour = (1 - mix) * np.array([0.32, 0.12, 0.95]) + mix * np.array([1.0, 0.25, 0.5])
        ring = np.exp(-((radius - 0.75 - 0.35 * math.sin(2 * t)) * 2.6) ** 2)[..., None]
        glow = np.exp(-(radius * 1.5) ** 2)[..., None] * (0.7 + 0.3 * math.sin(2 * t))
        frames.append(_pixels(colour * (0.22 + 0.75 * ring) + glow * np.array([1.0, 0.6, 0.75])))
    return _clip("Gradient pulse", spec, frames, ms)


GENERATORS = {  # id: (label, function)
    "plasma": ("Plasma", plasma),
    "starfield": ("Starfield", starfield),
    "matrix_rain": ("Matrix rain", matrix_rain),
    "clock_face": ("Clock face", clock_face),
    "gradient_pulse": ("Gradient pulse", gradient_pulse),
    **scenes.GENERATORS,
}


def generate(name: str, spec: ScreenSpec) -> Clip:
    return GENERATORS[name][1](spec)
