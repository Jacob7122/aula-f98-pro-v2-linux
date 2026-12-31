"""Themed screens, drawn entirely in code. Short clips, because the keyboard needs about 2.3 s per frame to store one.

Every scene is a function of its place in the loop, so the last frame leads straight back to the first. Scenes are drawn
on a canvas of at least 240x135 and scaled to the screen afterwards.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .model import Clip, ScreenSpec
from .rgb565 import dither_rgb565

TAU = 2 * math.pi
SEND_SECONDS = 2.3  # per frame


# ---------------------------------------------------------------- helpers

def _canvas(spec: ScreenSpec) -> tuple[int, int]:
    scale = min(spec.width / 240, spec.height / 135)
    return min(720, max(240, round(spec.width / scale))), min(540, max(135, round(spec.height / scale)))


def _plan(spec: ScreenSpec, durations: list[float]) -> tuple[list[int], list[float]]:
    """Which frames to draw and for how long. A small screen memory gets fewer frames over about the same time."""
    n = min(len(durations), spec.max_frames)
    pick = [i * len(durations) // n for i in range(n)]
    ms = [sum(durations[a:b]) for a, b in zip(pick, pick[1:] + [len(durations)])]
    return pick, [max(1, min(spec.max_delay_units, round(m / spec.delay_unit_ms))) * spec.delay_unit_ms for m in ms]


def _finish(name: str, spec: ScreenSpec, frames: list, ms: list[float], dither=True, pixel_art=False) -> Clip:
    size, out = (spec.width, spec.height), []
    for f in frames:
        if f.dtype != np.uint8:
            f = (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)
        if f.shape[1::-1] != size:
            how = Image.Resampling.NEAREST if pixel_art and size[0] >= f.shape[1] else Image.Resampling.LANCZOS
            f = np.asarray(Image.fromarray(f).resize(size, how))
        out.append(dither_rgb565(f) if dither else f)
    return Clip(out, ms, name, size, len(out))


def _rgb(colour: str) -> np.ndarray:
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def _ramp(t: np.ndarray, *stops) -> np.ndarray:
    """Colours for t from (position, "#rrggbb") stops."""
    at = [s[0] for s in stops]
    rgb = np.array([_rgb(s[1]) for s in stops])
    return np.stack([np.interp(t, at, rgb[:, c]) for c in range(3)], -1).astype(np.float32)


def _noise(h: int, w: int, detail: float, seed: int, stretch: float = 1) -> np.ndarray:
    """Cloudy noise from 0 to 1 that repeats without an edge in both directions."""
    fy, fx = np.fft.fftfreq(h)[:, None] * h, np.fft.rfftfreq(w)[None] * w
    size = np.sqrt((fy * stretch) ** 2 + fx ** 2)
    size[0, 0] = 1
    wave = np.fft.rfft2(np.random.default_rng(seed).standard_normal((h, w))) / size ** detail
    wave[0, 0] = 0
    v = np.fft.irfft2(wave, (h, w))
    return np.clip(0.5 + v / (v.std() * 5), 0, 1).astype(np.float32)


def _smooth(x, low=0.0, high=1.0):
    x = np.clip((x - low) / (high - low), 0, 1)
    return x * x * (3 - 2 * x)


def _over(image: np.ndarray, colour, alpha) -> np.ndarray:
    return image + (colour - image) * alpha[..., None]


def _mask(w: int, h: int, paint, scale: int = 4) -> np.ndarray:
    """Coverage from 0 to 1 of whatever `paint(draw, scale)` draws in white, with smooth edges."""
    im = Image.new("L", (w * scale, h * scale))
    paint(ImageDraw.Draw(im), scale)
    return np.asarray(im.reduce(scale), np.float32) / 255


def _font(size: float):
    return ImageFont.load_default(size)


def _splat(image: np.ndarray, x, y, light: np.ndarray):
    """Add points of light at fractional positions."""
    h, w = image.shape[:2]
    ok = (x >= 0) & (x < w - 1) & (y >= 0) & (y < h - 1)
    ix, iy = x[ok].astype(int), y[ok].astype(int)
    fx, fy, light = x[ok] - ix, y[ok] - iy, light[ok]
    for dx, dy, part in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        np.add.at(image, (iy + dy, ix + dx), light * part[:, None])


# ---------------------------------------------------------------- ringworld

def ringworld(spec: ScreenSpec) -> Clip:
    """A ring world arching over the stars, seen through a helmet display. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [120] * 36)
    ss = 2
    # The ring is a band around the z axis with radius 1. The camera floats just inside it.
    half = 0.2
    look = np.array([0.80, 0.60, -0.45])
    look /= np.linalg.norm(look)
    right = np.cross(look, [-0.2, 0.5, 1])
    right /= np.linalg.norm(right)
    up = np.cross(right, look)
    f = min(w, h) / 2
    sy, sx = np.mgrid[0:h * ss, 0:w * ss].astype(np.float32) / ss
    d = (look + ((sx - w / 2) / f)[..., None] * right * 1.15 - ((sy - h / 2) / f)[..., None] * up * 1.15).astype(np.float32)
    dx, dy, dz = d[..., 0], d[..., 1], d[..., 2]
    a = dx * dx + dy * dy

    tw, th = 1536, 96
    u, v = np.arange(tw), np.linspace(-1, 1, th)[:, None]
    height = _noise(tw // 2, tw, 1.55, 11)[:th]
    fine = _noise(tw // 2, tw, 0.9, 12)[:th]
    land = _ramp(height + 0.10 * (fine - 0.5), (0.30, "#0a2f5e"), (0.47, "#1d6f9c"), (0.495, "#58b4b8"), (0.505, "#c9bd86"),
                 (0.55, "#5f8f4a"), (0.68, "#3f6a3a"), (0.76, "#8a7a5a"), (0.86, "#e8eef2"))
    cloud = _smooth(_noise(tw // 2, tw, 1.35, 21, 1.8)[:th], 0.53, 0.72)
    land = _over(land, _rgb("#f4fbff"), cloud * 0.85)
    land = _over(land, _rgb("#7cc4ee"), 0.35 * np.abs(np.broadcast_to(v, cloud.shape)) ** 3)  # haze along the walls
    wall = np.abs(v) > 0.93
    land = np.where(wall[..., None], _rgb("#a9bccb") * (0.75 + 0.25 * (u // 6 % 2))[None, :, None], land)
    panel = 0.55 + 0.25 * (u // 12 % 2)[None] * (np.abs(v) < 0.6) + 0.2 * (np.abs(np.abs(v) - 0.7) < 0.08)
    hull = _rgb("#4d6072") * panel[..., None]
    hull = np.where(((u % 24 < 2)[None] & (np.abs(v) < 0.1))[..., None], _rgb("#8ff4ff"), hull).astype(np.float32)
    land = land.astype(np.float32)
    towns = (np.random.default_rng(2).uniform(size=(th // 3, tw // 3)) > 0.88).repeat(3, 0).repeat(3, 1) * (np.abs(v) < 0.85)
    towns = (towns * _smooth(fine, 0.45, 0.6)).astype(np.float32)

    # Sky: a faint nebula, a planet low on the right with a lit rim, and fixed stars.
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fog = _noise(h, w, 1.7, 5)
    back = _ramp(0.5 * fog + 0.5 * yy / h, (0, "#02030a"), (0.45, "#070c20"), (0.75, "#132046"), (1, "#1d2c5c"))
    back = back + (_smooth(_noise(h, w, 1.8, 8), 0.5, 0.95) * 0.35)[..., None] * _rgb("#4b2a78")
    rng = np.random.default_rng(7)
    count = w * h // 210
    star_x, star_y, star_l = rng.uniform(0, w, count), rng.uniform(0, h, count), rng.uniform(0, 1, count) ** 5
    star_c = np.array([[1, 1, 1], [0.72, 0.85, 1], [1, 0.87, 0.7]])[rng.integers(0, 3, count)]
    star_laps, star_at = rng.integers(1, 4, count), rng.uniform(0, TAU, count)
    bands = _noise(h, w, 1.6, 31, 0.16)
    hud = _helmet(w, h)

    frames = []
    for i in pick:
        p = i / 36
        t = TAU * p
        sway = np.array([0.030 * math.sin(t), 0.042 * math.cos(t), 0.026 * math.sin(t)])
        px, py = 5.5 * math.sin(t), 4 * math.cos(t)
        image = back.copy()
        glint = 0.25 + star_l * (0.8 + 0.2 * np.sin(star_laps * t + star_at)) * 1.6
        _splat(image, star_x + px * 0.4, star_y + py * 0.4, star_c * glint[:, None])

        # Planet
        r = 0.62 * h if w > h else 0.45 * w
        gx, gy = (xx - (w * 0.80 + px)) / r, (yy - (h * 1.13 + py)) / r
        far = np.sqrt(gx * gx + gy * gy)
        nz = np.sqrt(np.clip(1 - far * far, 0, 1))
        lit = _smooth(-0.75 * gx - 0.62 * gy + 0.10 * nz, 0.42, 1.05)
        side = np.clip(0.35 - 0.6 * gx - 0.75 * gy, 0, 1.3)
        image += (np.exp(-np.clip(far - 1, 0, None) * 6.5) * (far > 1) * side * 0.62)[..., None] * _rgb("#4fb0ff")
        body = _ramp(bands, (0.2, "#1c4d84"), (0.45, "#3f8fc0"), (0.6, "#8fc6e0"), (0.8, "#d8ecf2")) * (0.05 + 0.95 * lit)[..., None]
        body = body + ((1 - nz) ** 3 * side)[..., None] * _rgb("#8fd6ff") * 0.9
        image = _over(image, body, np.clip((1 - far) * r + 0.5, 0, 1))

        # Ring: both crossings of every sight line with the band, the nearer one wins.
        o = np.array([-0.30, -0.70, 0.45]) + sway
        b = o[0] * dx + o[1] * dy
        root = b * b - a * (o[0] ** 2 + o[1] ** 2 - 1)
        s = np.sqrt(np.clip(root, 0, None))
        colour = np.zeros((h * ss, w * ss, 3), np.float32)
        cover = np.zeros((h * ss, w * ss), np.float32)
        for dist, face in (((-b + s) / a, land), ((-b - s) / a, hull)):
            z = (o[2] + dist * dz) / half
            hit = np.nonzero((root > 0) & (dist > 0.02) & (np.abs(z) < 1))
            k = dist[hit]
            hx, hy = o[0] + k * dx[hit], o[1] + k * dy[hit]
            turn = np.arctan2(hy, hx)
            row, column = ((z[hit] + 1) * 0.5 * (th - 1)).astype(int), (turn / TAU * tw).astype(int) % tw
            c = face[row, column]
            sun = _smooth(np.cos(turn - 1.75), -0.8, 0.3)
            c = c * (0.12 + 0.98 * sun)[:, None] + ((1 - sun) * (0.10 + 0.28 * (np.abs(z[hit]) > 0.93)))[:, None] * _rgb("#4f86c8")
            if face is land:  # towns light up where the ring is dark
                c = c + (towns[row, column] * (1 - sun))[:, None] * _rgb("#ffc46a")
            mist = 1 - np.exp(-0.16 * k)
            colour[hit] = c + (_rgb("#3f78b8") * 0.55 - c) * mist[:, None]
            cover[hit] = 1
        shape = (h, ss, w, ss)
        cover = cover.reshape(shape).mean((1, 3))
        image = image * (1 - cover[..., None]) + colour.reshape(*shape, 3).mean((1, 3))
        frames.append(hud(image, p))
    return _finish("Ringworld", spec, frames, ms)


def _helmet(w: int, h: int):
    """Returns a function that draws the helmet display over a picture."""
    cyan, amber, red = _rgb("#62e8ff"), _rgb("#ffc04a"), _rgb("#ff5a4a")
    r = 27
    cx, cy = 9 + r, h - 9 - r
    bar_w, cells = 96, 8
    x0, y0 = w - bar_w - 12, 11

    def lines(d, s):
        for k in (1, 0.52):
            d.ellipse([v * s for v in (cx - r * k, cy - r * k, cx + r * k, cy + r * k)], None, 255 if k == 1 else 110, round(1.3 * s) if k == 1 else s)
        d.line([v * s for v in (cx, cy - r, cx, cy + r)], 80, s)
        d.line([v * s for v in (cx - r, cy, cx + r, cy)], 80, s)
        d.polygon([v * s for v in (cx, cy - 4, cx - 3, cy + 3, cx + 3, cy + 3)], 255)
        # Shield frame, slanted on the outside
        d.line([v * s for v in (x0 - 4, y0 + 13, x0 - 4, y0 - 4, x0 + bar_w + 4, y0 - 4)], 210, s)
        # Aiming mark
        mx, my = w / 2, h / 2
        for q in range(4):
            d.arc([v * s for v in (mx - 9, my - 9, mx + 9, my + 9)], q * 90 + 22, q * 90 + 68, 200, round(1.4 * s))
        d.ellipse([v * s for v in (mx - 1, my - 1, mx + 1, my + 1)], 255)
        d.text((x0 * s, (y0 + 11) * s), "SHIELD", 255, _font(13 * s), stroke_width=0.35 * s)
        d.line([v * s for v in (cx + r + 14, h - 8, w - 11, h - 8, w - 11, h - 14)], 210, s)
    fixed = _mask(w, h, lines)
    disc = _mask(w, h, lambda d, s: d.ellipse([v * s for v in (cx - r, cy - r, cx + r, cy + r)], 255))
    segment = []
    for c in range(cells):
        left = x0 + c * bar_w / cells
        segment.append(_mask(w, h, lambda d, s: d.polygon(
            [v * s for v in (left + 2, y0, left + bar_w / cells, y0, left + bar_w / cells - 2, y0 + 8, left, y0 + 8)], 255), 3))
    segment = np.array(segment)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    angle = np.arctan2(xx - cx, cy - yy) / TAU
    shade = 1 - 0.75 * _smooth(np.abs(xx / w * 2 - 1) ** 5 + np.abs(yy / h * 2 - 1) ** 5, 0.75, 1.9)[..., None]  # visor corners
    radius = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r
    blips = [(0.13, 0.62, amber, 2.3), (0.42, 0.78, red, 2.5), (0.76, 0.45, amber, 2.3)]

    def draw(image, p):
        # Hit three times, wait, then recharge.
        level = float(np.interp(p, [0, 0.10, 0.13, 0.22, 0.25, 0.34, 0.38, 0.56, 0.90, 1], [1, 1, 0.68, 0.68, 0.36, 0.36, 0.1, 0.1, 1, 1]))
        colour = cyan if level > 0.3 else red
        fill = np.clip(level * cells - np.arange(cells), 0, 1)
        image = image * (1 - 0.55 * disc[..., None]) + 0.10 * disc[..., None] * cyan
        glow = _smooth(((angle - 2 * p) % 1), 0.62, 1.0) * disc  # the beam turns twice per loop
        image = image + (0.62 * glow)[..., None] * cyan
        for turn, dist, c, size in blips:
            turn += 0.02 * math.sin(TAU * p)
            bx, by = cx + r * dist * math.sin(TAU * turn), cy - r * dist * math.cos(TAU * turn)
            age = (2 * p - turn) % 1
            spot = np.clip(size + 0.5 - np.sqrt((xx - bx) ** 2 + (yy - by) ** 2), 0, 1)
            image = _over(image, c, spot * float(0.25 + 0.75 * (1 - age) * _smooth(age, 0, 0.06)))
        image = _over(image * shade, cyan, fixed * 0.85)
        # Heading marks slide along the lower line as the view drifts.
        slide = xx - cx - r - 14 + 5 * math.sin(TAU * p)
        mark = (yy > h - 13) * (yy < h - 8) * ((yy > h - 11) | (slide % 40 < 1)) * np.clip(1 - np.abs(slide % 8 - 0.5), 0, 1)
        image = _over(image, cyan, mark * (xx > cx + r + 14) * (xx < w - 11) * 0.8)
        image = _over(image, cyan * 0.25, segment.sum(0) * 0.6)
        return _over(image, colour, (segment * fill[:, None, None]).sum(0))
    return draw


# ---------------------------------------------------------------- imageboard

_POSTS = (  # (number, picture, subject, lines)
    (2041, "sea", "Quiet evening", ("What is on your", "desk tonight?")),
    (2042, "tea", "", (">>2041", ">tea, a lamp, a cat", "Good desk.")),
    (2043, "cat", "", (">new keycaps", "They sound like", "soft rain.")),
    (2044, "plant", "", (">it is late", "Water your plants.", "Goodnight, all.")),
)


def _picture(kind: str, q: int) -> Image.Image:
    """A tiny drawing on a 32x32 grid; q counts through four positions."""
    im = Image.new("RGB", (32, 32), "#1d2440")
    d = ImageDraw.Draw(im)
    wave = (0, 1, 0, -1)[q % 4]
    if kind == "sea":
        for y, c in enumerate(("#3b2a5c", "#5e3566", "#8d4168", "#c2566a", "#ea7c62", "#f7a963")):
            d.rectangle((0, y * 3, 31, y * 3 + 3), c)
        d.ellipse((10, 9, 21, 20), "#ffe9a8")
        d.rectangle((0, 18, 31, 31), "#28416f")
        for k in range(6):
            half = 7 - k
            shift = (0, 1, 0, -1)[(q + k) % 4]
            d.line((16 - half + shift, 19 + 2 * k, 15 + half + shift, 19 + 2 * k), "#ffcf8a" if k % 2 == 0 else "#d98a74")
        for k in range(3):
            x = (5 + 11 * k + 2 * (q % 4)) % 34 - 2
            d.line((x, 22 + 3 * k, x + 3, 22 + 3 * k), "#6f93c4")
        d.polygon(((24, 17), (24, 9), (28, 17)), "#fff6e6")
        d.line((22, 18, 29, 18), "#4a2432")
    elif kind == "tea":
        d.rectangle((0, 0, 31, 31), "#3a2b3f")
        d.rectangle((0, 24, 31, 31), "#8a5a3c")
        d.line((0, 24, 31, 24), "#b87b50")
        d.rectangle((8, 14, 20, 25), "#e9e2d0")
        d.rectangle((8, 14, 10, 25), "#fffaf0")
        d.rectangle((21, 16, 24, 21), "#e9e2d0")
        d.rectangle((21, 18, 22, 19), "#3a2b3f")
        d.line((9, 14, 19, 14), "#9c5a2a")
        for k, x in enumerate((11, 15, 19)):
            for y in range(4, 12):
                d.point((x + round(1.3 * math.sin(TAU * (y / 8 + q / 4 + k / 3))), y), "#b9a9c4" if y > 6 else "#7d6c8c")
    elif kind == "cat":
        d.rectangle((0, 0, 31, 31), "#2b3a63")
        d.ellipse((21, 3, 27, 9), "#fff0b8")
        d.rectangle((0, 26, 31, 31), "#6d4c3d")
        d.ellipse((8, 14, 21, 29), "#f0a04b")
        d.ellipse((9, 8, 20, 18), "#f0a04b")
        d.polygon(((9, 11), (9, 5), (13, 9)), "#f0a04b")
        d.polygon(((20, 11), (20, 5), (16, 9)), "#f0a04b")
        if q % 4 == 3:
            d.line((11, 13, 12, 13), "#2a1a1a")
            d.line((17, 13, 18, 13), "#2a1a1a")
        else:
            d.rectangle((11, 12, 12, 13), "#2a1a1a")
            d.rectangle((17, 12, 18, 13), "#2a1a1a")
        d.point(((14, 15), (15, 15)), "#7a3030")
        for y in (19, 22):
            d.line((9, y, 12, y), "#c97a2c")
        d.line(((20, 27), (24, 26), (26, 23 + wave), (25 + wave, 19 + wave)), "#f0a04b", 2)
    else:
        d.rectangle((0, 0, 31, 31), "#bfe0d8")
        d.rectangle((0, 26, 31, 31), "#d9c4a0")
        d.polygon(((10, 20), (21, 20), (19, 29), (12, 29)), "#c1623d")
        d.rectangle((9, 19, 22, 21), "#dc7b52")
        d.line((15, 19, 15 + wave, 8), "#2f7a44", 1)
        for side, y, reach in ((-1, 15, 7), (1, 13, 7), (-1, 11, 6), (1, 9, 5)):
            tip = 15 + side * reach + wave
            d.polygon(((15, y), (15 + side * 3, y - 4), (tip, y - 3 + (q % 4 == 1)), (15 + side * 3, y)), "#3f9d58")
        d.ellipse((13 + wave, 4, 18 + wave, 8), "#f6d04d")
    return im


def imageboard(spec: ScreenSpec) -> Clip:
    """An old anonymous thread that glides from post to post. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    holds, moves = 4, 5
    pick, ms = _plan(spec, ([510] * holds + [80] * moves) * len(_POSTS))
    text, small, title = _font(17), _font(14), _font(19)
    step, top = 112, 30
    maroon, green, quote = "#800000", "#117743", "#5f7d12"
    page = Image.new("RGB", (w, top + step * len(_POSTS)), "#ffffee")
    d = ImageDraw.Draw(page)
    d.text((w / 2, 13), "/kb/ - Keyboards", maroon, title, "mm", stroke_width=0.4)
    d.line((6, 26, w - 7, 26), "#d9bfb7")
    places = []
    for k, (number, _, subject, lines) in enumerate(_POSTS):
        y = top + k * step
        if k:
            d.rectangle((4, y, w - 5, y + step - 7), "#f0e0d6", "#d9bfb7")
        x = 10
        for part, colour in ((subject or "Anonymous", "#cc1105" if subject else green), (f"No.{number}", maroon)):
            d.text((x, y + 11), part, colour, small, "lm", stroke_width=0.3)
            x += d.textlength(part, small) + 9
        places.append((10, y + 24))
        for j, line in enumerate(lines):
            colour = "#000080" if line.startswith(">>") else quote if line.startswith(">") else maroon
            d.text((82, y + 34 + j * 22), line, colour, text, "lm")
    pictures = [[_picture(kind, q).resize((64, 64), Image.Resampling.NEAREST) for q in range(4)] for _, kind, _, _ in _POSTS]

    frames = []
    for i in pick:
        k, j = divmod(i, holds + moves)
        q = k * holds + min(j, holds - 1)
        view = page.copy()
        for place, picture in zip(places, pictures):
            view.paste(picture[q % 4], place)
        glide = float(_smooth(np.float64(max(0, j - holds + 1) / (moves + 1))))
        stops = [0] + [top + step * m - 5 for m in range(1, len(_POSTS))] + [page.height]
        offset = round(stops[k] + (stops[k + 1] - stops[k]) * glide)
        rows = (np.arange(h) + offset) % page.height
        frames.append(np.asarray(view)[rows])
    return _finish("Imageboard", spec, frames, ms, dither=False)


# ---------------------------------------------------------------- synthwave

def _palm(size: int) -> Image.Image:
    s = 4
    im = Image.new("L", (size * s, size * s))
    d = ImageDraw.Draw(im)
    n = size * s
    trunk = [(n * (0.5 + 0.05 * math.sin(k / 10 * 2.6)), n * (1 - 0.066 * k)) for k in range(11)]
    for k, (a, b) in enumerate(zip(trunk, trunk[1:])):
        d.line((a, b), 255, round(n * (0.05 - 0.0022 * k)))
    x, y = trunk[-1]
    for angle, reach in ((-170, .40), (-140, .42), (-112, .34), (-72, .34), (-42, .42), (-10, .40), (18, .30), (162, .30)):
        px, py = x, y
        for k in range(1, 9):
            f = k / 8
            qx = x + math.cos(math.radians(angle)) * n * reach * f
            qy = y + math.sin(math.radians(angle)) * n * reach * f + n * 0.24 * f * f
            d.line((px, py, qx, qy), 255, round(n * 0.014))
            for side in (-1, 1):
                d.line((qx, qy, qx - math.cos(math.radians(angle)) * n * 0.03 + side * n * 0.012, qy + n * 0.075 * (1.15 - f)), 255, round(n * 0.016))
            px, py = qx, qy
    return im.reduce(s)


def synthwave(spec: ScreenSpec) -> Clip:
    """A night drive towards a striped sun. 32 frames, about 74 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [70] * 32)
    hy = round(h * 0.55)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    sky = _ramp(yy / hy, (0, "#0d0630"), (0.45, "#3a0f63"), (0.78, "#a3216f"), (1, "#ff6f5e"))
    rng = np.random.default_rng(3)
    count = w * hy // 260
    stars = rng.uniform(0, w, count), hy * rng.uniform(0, 0.6, count), rng.uniform(0.2, 0.9, count)
    at, laps = rng.uniform(0, TAU, count), rng.integers(1, 3, count)
    r = 41
    sx, sy = w / 2, hy - 23
    far = np.sqrt((xx - sx) ** 2 + (yy - sy) ** 2)
    sun = _ramp((yy - sy + r) / (2 * r), (0, "#fff2a0"), (0.35, "#ffc24f"), (0.65, "#ff5f7a"), (1, "#e8268f"))
    disc = np.clip(r + 0.5 - far, 0, 1)
    glow = np.exp(-np.clip(far - r, 0, None) / 17) * 0.5

    ridge = []  # two mountain ranges, open in the middle
    for seed, rise, colour, edge in ((5, 25, "#3b1263", "#c43cc0"), (9, 15, "#1c0a3d", "#38c8ff")):
        points = np.random.default_rng(seed).uniform(0.35, 1, w // 14 + 3)
        x = np.arange(w)
        away = _smooth(np.abs(x - w / 2), 30, 100)
        line = hy - rise * np.interp(x / 14, np.arange(len(points)), points) * away
        ridge.append((_rgb(colour), _rgb(edge), np.clip(yy - line + 0.5, 0, 1), np.clip(1.1 - np.abs(yy - line), 0, 1) * (away > 0.02)))

    # Ground. Depth 1 is the bottom of the screen and it grows towards the horizon.
    ss = 4
    row = (np.arange((h - hy) * ss) + 0.5) / ss
    depth = ((h - hy) / row)[:, None]
    col = (np.arange(w * 2) + 0.5) / 2 - w / 2
    side = col[None] * depth
    road = 78.0
    fade = np.clip(1.25 / depth ** 0.55, 0, 1)
    across = np.abs((side - road) / 62 % 1 - 0.5) * 62  # half a cell away from a line = 31
    upright = np.clip(1.4 - (31 - across) / depth, 0, 1) * (np.abs(side) > road)
    edge = np.clip(2.2 - np.abs(np.abs(side) - road) / depth ** 0.75, 0, 1)
    tarmac = np.clip((road - np.abs(side)) / depth + 0.5, 0, 1)
    middle = np.clip(2.4 - np.abs(side) / depth ** 0.6, 0, 1)
    shine = np.exp(-(col[None] / 30) ** 2) * np.exp(-row[:, None] / 16)
    base = _ramp(np.broadcast_to(row[:, None] / (h - hy), side.shape), (0, "#5b1a78"), (0.25, "#2a0d4f"), (1, "#12062c"))
    base = _over(base, _rgb("#150a24"), tarmac * 0.85) + (shine * 0.7)[..., None] * _rgb("#ff6a80")
    palm = _palm(150)
    car = _car(w, h)
    laps_z, gap = 4, 0.55  # grid cells per loop, cell length in depth

    def shrink(a):
        return a.reshape(h - hy, ss, w, 2, 3).mean((1, 3))

    frames = []
    for i in pick:
        p = i / 32
        image = sky.copy()
        _splat(image, *stars[:2], (stars[2] * (0.75 + 0.25 * np.sin(laps * TAU * p + at)))[:, None] * np.ones(3))
        image += glow[..., None] * _rgb("#ff4f8f")
        image = _over(image, _rgb("#5a1470"), disc * 0.55)
        cut = np.ones(h, np.float32)  # dark slits sink through the sun and get wider
        for k in range(5):
            place = (k + p) / 5
            middle_y, thick = sy - 16 + place * (r - 2), 1.0 + 6.5 * place
            cut *= 1 - np.clip(thick / 2 + 0.5 - np.abs(np.arange(h) - middle_y), 0, 1) * _smooth(place, 0, 0.12)
        image = _over(image, sun, disc * cut[:, None])
        for colour, line, body, rim in ridge:
            image = _over(_over(image, colour, body), line, rim * 0.85)

        z = depth / gap + laps_z * p
        flat = np.abs(z % 1 - 0.5)  # 0.5 on a line
        thick = np.clip(depth / gap * 0.9 / row[:, None], 0.03, 0.5)
        rung = np.clip((flat - 0.5 + thick) / (thick * 0.5), 0, 1) * (np.abs(side) > road)
        grid = np.maximum(rung, upright) * fade
        ground = _over(base, _rgb("#ff3fc4"), grid)
        dash = (z / 2 % 1 < 0.5) * middle * np.clip(1.6 / depth ** 0.3, 0, 1)
        ground = _over(_over(ground, _rgb("#ffe3a6"), dash * 0.9), _rgb("#46e6ff"), edge * np.clip(1.5 / depth ** 0.35, 0, 1))
        image[hy:] = shrink(ground)
        haze = np.exp(-np.abs(yy - hy) / 3.0) * 0.55
        image += haze[..., None] * _rgb("#ff7a9a")

        im = Image.fromarray((np.clip(image, 0, 1) * 255).astype(np.uint8))
        for k in range(3, -1, -1):  # far palms first
            z_palm = 0.6 * 2.2 ** (k + 1 - p)
            size = round(118 / z_palm)
            if size < 5:
                continue
            shape = palm.resize((size, size), Image.Resampling.BOX if size < 75 else Image.Resampling.BILINEAR)
            tone = tuple(int(255 * v) for v in _rgb("#0b0420") + (_rgb("#6a1f72") - _rgb("#0b0420")) * min(1, z_palm / 9))
            for s in (-1, 1):
                x, y = w / 2 + s * 116 / z_palm, hy + (h - hy) / z_palm
                im.paste(tone, (round(x - size / 2), round(y - size)), shape)
        frames.append(car(np.asarray(im, np.float32) / 255, p))
    return _finish("Synthwave drive", spec, frames, ms)


def _car(w: int, h: int):
    """The back of a low sports car, as a function that draws it on a picture."""
    s = 4
    im = Image.new("RGBA", (92 * s, 46 * s))
    d = ImageDraw.Draw(im)

    def shape(points, colour):
        d.polygon([((46 + side * x) * s, y * s) for side, x, y in points], colour)

    def both(points, colour):
        shape([(1, x, y) for x, y in points] + [(-1, x, y) for x, y in reversed(points)], colour)
    for side in (-1, 1):
        a, b = sorted(((46 + side * 24) * s, (46 + side * 38) * s))
        d.rounded_rectangle((a, 28 * s, b, 43 * s), 2 * s, "#05030c")
    both([(19, 5), (24, 7), (33, 19), (0, 19)], "#24123f")     # cabin
    both([(17, 7.5), (21, 9), (27, 17.5), (0, 17.5)], "#ff8f7a")  # rear window mirrors the sky
    both([(18, 11), (22, 12.5), (27, 17.5), (0, 17.5)], "#7a2a86")
    both([(33, 18), (41, 23), (42, 33), (39, 39), (0, 39)], "#1b0d33")
    both([(33, 18), (41, 23), (0, 23)], "#3b1c62")
    both([(40, 23), (40.5, 24), (0, 24)], "#8a4fd0")
    both([(39, 26), (39, 31.5), (0, 31.5), (0, 26)], "#0b0518")
    for side in (-1, 1):
        for k in range(4):
            a, b = sorted(((46 + side * (12.5 + 6.6 * k)) * s, (46 + side * (17.7 + 6.6 * k)) * s))
            d.rectangle((a, 27 * s, b, 30.6 * s), "#ff3148")
            d.rectangle((a, 28 * s, b, 29 * s), "#ffb0a0")
    d.rounded_rectangle((38 * s, 32.5 * s, 54 * s, 37 * s), s, "#e8d9ff")
    body = np.asarray(im.reduce(s), np.float32) / 255
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    left, top = round(w / 2 - 46), h - 47

    def draw(image, p):
        y = top + round(0.5 + 0.5 * math.sin(TAU * 2 * p))
        for x in (left + 46 - 27, left + 46 + 27):
            image = image + (0.42 * np.exp(-((xx - x) / 17) ** 2 - ((yy - y - 30) / 8) ** 2))[..., None] * _rgb("#ff2040")
        image = _over(image, _rgb("#05020c"), 0.75 * np.exp(-((xx - w / 2) / 40) ** 4 - ((yy - y - 41) / 3.2) ** 2))
        area = image[y:y + 46, left:left + 92]
        area[:] = _over(area, body[:len(area), :, :3], body[:len(area), :, 3])
        return image
    return draw


# ---------------------------------------------------------------- rainy window

def rainy_window(spec: ScreenSpec) -> Clip:
    """Drops running down a window above a blurred city. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [150] * 36)
    rng = np.random.default_rng(42)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    city = _ramp(yy / h, (0, "#070b1e"), (0.5, "#16224a"), (0.8, "#3a2a52"), (1, "#2a1a34"))
    colours = [_rgb(c) for c in ("#ffb04a", "#ffd58a", "#ff6a4a", "#4ac8ff", "#ff4f9a", "#7af0c0", "#ffc060")]

    def light(image, x, y, r, colour, power):
        far = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
        image += (power * np.clip(r + 0.7 - far, 0, 1.4) / 1.4 * (0.72 + 0.28 * (far / r) ** 3))[..., None] * colour

    for _ in range(w * h // 900):
        near = rng.uniform() ** 1.5
        light(city, rng.uniform(0, w), h * (0.24 + 0.62 * rng.beta(2, 1.6)), 5 + 13 * near, colours[rng.integers(7)], 0.75 - 0.35 * near)
    sharp = np.clip(city, 0, 1)

    def blur(a, r):
        im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
        return np.asarray(im, np.float32) / 255
    fogged = blur(sharp, 4) * 0.72 + _rgb("#2a3a62") * 0.24
    clear = blur(sharp, 2) * 1.12 + 0.01
    lens = np.clip(blur(sharp, 5) * 1.75 + 0.02, 0, 1)

    def drop(image, x, y, r, tall=1.0, alpha=1.0):
        """A drop shows the view behind it upside down, dark on top and bright below."""
        if r < 0.6 or alpha <= 0:
            return
        reach = int(r * max(1, tall)) + 2
        x0, x1 = max(0, int(x) - reach), min(w, int(x) + reach + 1)
        y0, y1 = max(0, int(y) - reach), min(h, int(y) + reach + 1)
        if x0 >= x1 or y0 >= y1:
            return
        gx, gy = (xx[y0:y1, x0:x1] - x) / r, (yy[y0:y1, x0:x1] - y) / (r * tall)
        gx = gx * (1 + 0.35 * np.clip(-gy, 0, 1) * (tall > 1.05))  # narrower at the top when it runs
        far = np.sqrt(gx * gx + gy * gy)
        cover = np.clip((1 - far) * r + 0.5, 0, 1) * alpha
        px = np.clip(x - gx * (6 + 2.5 * r), 0, w - 1).astype(int)
        py = np.clip(h * 0.52 - gy * h * 0.36, 0, h - 1).astype(int)
        c = lens[py, px] * (1.05 - 0.55 * far[..., None] ** 4) + (0.20 * np.clip(gy, 0, 1) * far)[..., None]
        shine = np.clip(1.25 - np.sqrt((gx + 0.32) ** 2 + (gy + 0.42) ** 2) * r / max(0.8, r * 0.22), 0, 1)
        c = c + shine[..., None] * 0.8 * min(1, max(0, r - 1.6))
        area = image[y0:y1, x0:x1]
        area[:] = _over(area, c, cover)

    runners = []
    count = max(5, w // 48)
    for k in range(count):
        r = rng.uniform(4.6, 7.2)
        wobble, at = rng.uniform(2, 5), rng.uniform(0, TAU, 2)
        start = (k * 0.618) % 1
        ys = np.arange(-24, h + 24, dtype=np.float32)
        x = w * (k + 0.5) / count + wobble * np.sin(ys / 23 + at[0]) + 1.5 * np.sin(ys / 9 + at[1])
        place = (ys + 24) / (h + 48)
        when = place + 0.055 * np.sin(place * TAU * 2 + at[0]) * np.sin(place * math.pi)  # it hesitates and hurries
        when = np.maximum.accumulate(when)
        beads = [(b + rng.uniform(-3, 3), rng.uniform(1.4, 3.0)) for b in np.arange(4, h, 17.0)]
        runners.append((r, ys, x, when, start, beads))

    still = fogged.astype(np.float32)
    for _ in range(w * h // 400):
        r = 1.1 + 4.2 * rng.uniform() ** 3
        drop(still, rng.uniform(0, w), rng.uniform(0, h), r, rng.uniform(1, 1.15))
    room = _sill(w, h)

    frames = []
    for i in pick:
        p = i / 36
        image = still.copy()
        wet = np.zeros((h, w), np.float32)
        for r, ys, x, when, start, beads in runners:
            rows = slice(24, 24 + h)
            age = (p + start - when[rows]) % 1
            strip = (1 - age) ** 1.5 * _smooth(age, 0, 0.02)
            wet = np.maximum(wet, np.clip(r * 0.85 + 0.5 - np.abs(xx - x[rows, None]), 0, 1) * strip[:, None])
        image = _over(image, clear, wet * 0.8)
        for r, ys, x, when, start, beads in runners:
            now = (p + start) % 1
            for y, size in beads:
                age = (now - np.interp(y, ys, when)) % 1
                if age > 0.03:
                    drop(image, float(np.interp(y, ys, x)), y, size * (1 - age) ** 0.5, 1.1, min(1, (1 - age) * 6))
            y = float(np.interp(now, when, ys))
            drop(image, float(np.interp(y, ys, x)), y, r, 1.35)
        frames.append(room(image, p))
    return _finish("Rainy window at night", spec, frames, ms)


def _sill(w: int, h: int):
    """Window sill with a warm mug, drawn over the glass."""
    top = h - 17
    mx = round(w * 0.80)

    def mug(d, s):
        d.rounded_rectangle([v * s for v in (mx - 15, top - 25, mx + 11, top + 5)], 4 * s, 255)
        d.arc([v * s for v in (mx + 5, top - 20, mx + 21, top - 2)], -100, 100, 255, 4 * s)
    shape = _mask(w, h, mug)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    wood = _ramp((yy - top) / 17, (0, "#8a5636"), (0.12, "#5c3524"), (1, "#24130f")) * (0.9 + 0.2 * _noise(h, w, 1.2, 4, 0.1))[..., None]
    lamp = np.exp(-((xx - mx) / 70) ** 2)
    wood = wood * (0.45 + 0.9 * lamp)[..., None]
    clay = _ramp((xx - mx + 15) / 27, (0, "#ffb36b"), (0.2, "#d9683c"), (0.7, "#97392c"), (1, "#5a2024"))
    band = np.clip(2.6 - np.abs(yy - top + 14), 0, 1) * (xx < mx + 11)
    clay = _over(clay, clay * 0.4 + _rgb("#ffe2b0") * 0.5, band)
    ledge = np.clip(yy - top + 0.5, 0, 1)

    def draw(image, p):
        image = image + (0.10 * lamp * _smooth(yy, h * 0.3, h))[..., None] * _rgb("#ff9a50")
        rise = np.clip((top - 26 - yy) / 42, 0, 1)
        steam = np.zeros((h, w), np.float32)
        for k in range(2):
            x = mx - 6 + 8 * k + (2 + 5 * rise) * np.sin(rise * 7 - TAU * p * 2 + 2.2 * k)
            steam += np.exp(-((xx - x) / (1.8 + 3.5 * rise)) ** 2)
        steam *= _smooth(rise, 0, 0.12) * (1 - rise) ** 1.3 * (yy < top - 25)
        image = _over(image, _rgb("#f0e4dc"), np.clip(steam * 0.5, 0, 1))
        return _over(_over(image, wood, ledge), clay, shape)
    return draw


# ---------------------------------------------------------------- campfire

def campfire(spec: ScreenSpec) -> Clip:
    """A pixel-art camp under the stars. 30 frames, about 69 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [90] * 30)
    size = 3
    pw, ph = -(-w // size), -(-h // size)
    ground = ph - 10
    cx = pw // 2 + 2
    yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
    bayer = np.tile(np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16, (ph // 4 + 1, pw // 4 + 1))[:ph, :pw]

    def steps(value, *colours):
        """Pick a palette colour by value from 0 to 1, with pixel-art dithering between two shades."""
        index = np.clip(np.floor(np.clip(value, 0, 1) * (len(colours) - 1) + 0.25 + bayer * 0.5), 0, len(colours) - 1).astype(int)
        return np.array([_rgb(c) for c in colours])[index]

    scene = steps((yy / ground) ** 1.3, "#0a0f26", "#101a3a", "#1a2b52", "#28446a")
    rng = np.random.default_rng(17)
    stars = [(int(rng.integers(0, pw)), int(rng.integers(0, max(1, ground - 14))), rng.uniform(), int(rng.integers(1, 3))) for _ in range(pw * ph // 90)]
    moon = np.zeros((ph, pw), bool)
    for k, (a, b) in enumerate(((3, 5), (1, 4), (1, 3), (0, 3), (0, 3), (0, 4), (1, 8), (2, 7), (4, 6))):
        moon[4 + k, 7 + a:7 + b] = True
    trees = np.zeros((ph, pw), int)
    for layer, count in ((1, pw // 6), (2, pw // 11)):
        for k in range(count):
            x = int((k + rng.uniform(0.1, 0.9)) * pw / count)
            tall = int(rng.integers(10, 16) if layer == 1 else rng.integers(17, 26))
            if layer == 2 and abs(x - cx) < 13:
                continue
            for y in range(tall):
                half = (y % 5 * min(1, y / 9) * 0.75 + y * 0.32) * (0.8 if layer == 2 else 0.65)
                row = ground - tall + y
                if row >= 0:
                    trees[row, max(0, round(x - half)):max(0, round(x + half) + 1)] = layer
    grass = np.array([ground + (rng.uniform() < 0.3) * -1 for _ in range(pw)])
    earth = yy >= grass

    tent = np.zeros((ph, pw), int)
    tx = cx - 27
    for y in range(14):
        row = ground + 2 - 13 + y
        tent[row, max(0, round(tx - y * 0.8)):max(0, round(tx + y * 0.8) + 1)] = 1
        tent[row, max(0, round(tx + y * 0.8)):max(0, round(tx + y * 0.62) + 8)] = 2
        if y > 4:
            tent[row, max(0, round(tx - (y - 4) * 0.36)):max(0, round(tx + (y - 4) * 0.36) + 1)] = 3
    logs = [(cx - 7, ground + 4, cx + 6, ground + 2), (cx - 6, ground + 2, cx + 7, ground + 4)]
    tile = 60
    noise = [_noise(tile, 60, 1.1, 2, 0.6), _noise(tile, 60, 0.8, 6, 0.6)]
    for a, shift in zip(noise, (0, 23)):  # equal rows, so the fire never dies down
        a += 0.5 - np.roll(a, 8 - shift, 1)[:, :16].mean(1, keepdims=True)
    sparks = [(rng.uniform(-4, 4), rng.uniform(), int(rng.integers(1, 3)), rng.uniform(0, TAU)) for _ in range(9)]
    fire_low = ground + 3
    tall = 23

    frames = []
    for i in pick:
        p = i / 30
        flicker = 1 + 0.05 * math.sin(TAU * 2 * p) + 0.04 * math.sin(TAU * 5 * p + 1)
        image = scene.copy()
        for x, y, at, laps in stars:
            shine = 0.55 + 0.45 * math.sin(TAU * (laps * p + at))
            image[y, x] = image[y, x] + (_rgb("#e8f0ff") - image[y, x]) * (0.25 + 0.6 * shine)
        image[moon] = _rgb("#fff3c8")
        warm = np.clip(1.12 * flicker - np.sqrt(((xx - cx) / 34) ** 2 + ((yy - ground) / 21) ** 2), 0, 1)
        far_tree, near_tree = steps(warm, "#0d1c30", "#17303a", "#3b4a35"), steps(warm * 1.1, "#060d1a", "#0e1d20", "#31321f", "#5e4522")
        image = np.where((trees == 1)[..., None], far_tree, image)
        image = np.where((trees == 2)[..., None], near_tree, image)
        spread = np.clip(1.15 * flicker - np.sqrt(((xx - cx) / 38) ** 2 + ((yy - ground - 3) / 8.5) ** 2), 0, 1)
        image = np.where(earth[..., None], steps(spread, "#0b1518", "#1b2620", "#3f3a22", "#7d4f24", "#c9792e"), image)
        near = np.clip((xx - tx + 14) / 26, 0, 1) * (0.72 + 0.28 * flicker)
        image = np.where((tent == 1)[..., None], steps(near * 0.75, "#28344f", "#5b4a52", "#a85f3f"), image)
        image = np.where((tent == 2)[..., None], steps(near * 0.95, "#5b4a52", "#c2703f", "#f2a451"), image)
        image = np.where((tent == 3)[..., None], _rgb("#141526"), image)

        # Fire: rising noise inside a flame-shaped envelope, cut into five colours.
        up = (fire_low - yy) / tall
        sway = 1.6 * np.sin(TAU * (p - up * 0.8)) * np.clip(up, 0, 1)
        a = noise[0][((yy + tile * p).astype(int)) % tile, (xx - cx).astype(int) % 60]
        b = noise[1][((yy + 2 * tile * p).astype(int)) % tile, (xx - cx + 23).astype(int) % 60]
        width = 8.2 * np.clip(1 - up, 0, 1) ** 0.62 * np.clip(0.72 + up * 2, 0, 1)
        core = 1 - np.abs(xx - cx - sway) / np.maximum(width, 0.1)
        heat = (core * 0.95 + (a - 0.5) * 1.1 + (b - 0.5) * 1.0 - up * 0.42 + 0.12) * (up > 0) * (up < 1) * (np.abs(xx - cx) < 12)
        for level, colour in ((0.10, "#c8321e"), (0.26, "#f0641e"), (0.44, "#ffa02c"), (0.62, "#ffd65a"), (0.82, "#fff6c4")):
            image[heat > level] = _rgb(colour)
        im = Image.fromarray((np.clip(image, 0, 1) * 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        for x, at, laps, turn in sparks:
            life = (laps * p + at) % 1
            y = ground - 6 - life * (ground - 4)
            if life < 0.85:
                d.point((round(cx + x * (0.5 + life) + 3 * math.sin(life * 7 + turn)), round(y)), "#ffd27a" if life < 0.35 else "#e0702c" if life < 0.62 else "#7a3a30")
        for x0, y0, x1, y1 in logs:
            d.line((x0, y0, x1, y1), "#4a2618", 2)
            d.point((x0, y0), "#d98a4a")
            d.point((x1, y1), "#d98a4a")
        for k, x in enumerate((-9, -6, -2, 2, 6, 9)):
            d.rectangle((cx + x - 1, ground + 5 + (abs(x) < 7), cx + x + 1, ground + 6 + (abs(x) < 7)), ("#6b6470", "#857a78")[k % 2])
            d.point((cx + x, ground + 5 + (abs(x) < 7)), "#c99a72")
        d.line((cx + 15, ground + 4, cx + 26, ground + 4), "#5a3322", 3)  # a log to sit on
        d.line((cx + 15, ground + 3, cx + 26, ground + 3), "#b06a38")
        d.rectangle((cx + 26, ground + 3, cx + 27, ground + 5), "#d99a5c")
        frames.append(np.asarray(im).repeat(size, 0).repeat(size, 1)[:h, :w])
    return _finish("Pixel campfire", spec, frames, ms, dither=False, pixel_art=True)


# ---------------------------------------------------------------- falling blocks

_WELL = 8  # columns
# Heights of the stack at the start, then (cells, final column) of each piece. Playing all six fills
# three rows and leaves exactly the same stack, which is what makes the loop seamless.
_STACK = (3, 3, 3, 2, 3, 3, 2, 0)
_PIECES = (
    (("11", "01", "01"), 6, "#ff9f43"), (("111", "010"), 2, "#b57bff"), (("11", "11"), 5, "#ffd84d"),
    (("01", "11", "10"), 1, "#ff5d6c"), (("011", "110"), 3, "#54d98c"), (("11", "10", "10"), 0, "#4da3ff"),
)


def _play():
    """For every piece: columns of piece numbers before it lands, its resting row, and the rows that then fill up,
    and the columns with the piece in place. Also returns the columns after the last piece."""
    history = [[] for _ in range(_WELL)]
    for number, (cells, left, _) in enumerate(_PIECES):
        for x in range(len(cells[0])):
            history[left + x] += [number] * sum(row[x] == "1" for row in cells)
    columns = [(history[c] * 3)[len(history[c]) * 3 - _STACK[c]:] if _STACK[c] else [] for c in range(_WELL)]
    turns = []
    for number, (cells, left, _) in enumerate(_PIECES):
        before = [list(c) for c in columns]
        depth = [sum(row[x] == "1" for row in cells) for x in range(len(cells[0]))]
        gap = [next(k for k, row in enumerate(cells[::-1]) if row[x] == "1") for x in range(len(cells[0]))]
        rest = max(len(columns[left + x]) - gap[x] for x in range(len(gap)))
        for x, count in enumerate(depth):
            columns[left + x] += [number] * count
        full = min(map(len, columns))
        turns.append((before, rest, full, columns))
        columns = [c[full:] for c in columns]
    return turns, columns


def falling_blocks(spec: ScreenSpec) -> Clip:
    """A block puzzle that plays itself for ever. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [110] * 36)
    cell = 12
    rows = h // cell
    x0, y0 = (w - _WELL * cell) // 2, h - rows * cell - (h % cell) // 2
    yy = np.mgrid[0:h, 0:w][0]
    back = Image.fromarray((_ramp(yy / h, (0, "#131a3c"), (1, "#2c1748")) * 255).astype(np.uint8))
    d = ImageDraw.Draw(back)
    d.rectangle((x0 - 3, -1, x0 + _WELL * cell + 2, h), "#070a18", "#5b6bb5", 2)
    for r in range(rows):
        for c in range(_WELL):
            d.rectangle((x0 + c * cell, y0 + r * cell, x0 + c * cell + cell - 2, y0 + r * cell + cell - 2), "#0f1430")
    left_mid, right_mid = (x0 - 3) // 2, (x0 + _WELL * cell + 3 + w) // 2
    d.text((left_mid, 14), "NEXT", "#dfe6ff", _font(16), "mm", stroke_width=0.3)
    d.text((right_mid, 14), "COMBO", "#dfe6ff", _font(16), "mm", stroke_width=0.3)
    d.rounded_rectangle((left_mid - 27, 27, left_mid + 26, 80), 5, "#0b1026", "#5b6bb5")

    tiles = []
    for *_, colour in _PIECES:
        c = _rgb(colour)
        im = Image.new("RGB", (cell - 1, cell - 1), tuple((c * 255).astype(int)))
        t = ImageDraw.Draw(im)
        light, dark = (tuple(((c + (v - c) * a) * 255).astype(int)) for v, a in ((1, 0.55), (0, 0.42)))
        t.line((0, cell - 2, cell - 2, cell - 2, cell - 2, 0), dark, 2)
        t.line((0, cell - 2, 0, 0, cell - 2, 0), light, 1)
        t.rectangle((3, 3, 5, 4), light)
        tiles.append(im)

    def block(im, column, row, number):
        """`row` counts from the floor and may be a fraction."""
        im.paste(tiles[number], (x0 + column * cell, round(y0 + (rows - 1 - row) * cell)))

    turns, _ = _play()
    frames = []
    for i in pick:
        number, j = divmod(i, 6)
        before, rest, full, after = turns[number]
        cells, left, colour = _PIECES[number]
        landed = j == 5
        gone = turns[number - 1][2] if j == 0 else 0  # rows on their way out
        if j == 0:
            cells = tuple("".join(line) for line in list(zip(*cells))[::-1])  # it turns once on the way in
        im = back.copy()
        d = ImageDraw.Draw(im)
        for c, column in enumerate(after if landed else turns[number - 1][3] if gone else before):
            for r, tile in enumerate(column):
                if r < gone:
                    x, y = x0 + c * cell + cell // 2 - 1, y0 + (rows - 1 - r) * cell + cell // 2 - 1
                    d.rectangle((x - 2, y - 2, x + 2, y + 2), "#dfe6ff")
                else:
                    block(im, c, r, tile)
        if not landed:
            shape = _PIECES[number][0]
            wide, high = len(cells[0]), len(cells)
            start = (_WELL - wide) // 2
            column = round(start + (left - start) * min(1, j / 2))
            row = (rows - high) + (rest - rows + high) * (0, 0.07, 0.2, 0.45, 0.76)[j]
            tone = tuple((_rgb(colour) * 110).astype(int))
            for a, line in enumerate(shape[::-1] if not gone else ()):
                for b, on in enumerate(line):
                    if on == "1":
                        x, y = x0 + (left + b) * cell, y0 + (rows - 1 - rest - a) * cell
                        d.rectangle((x, y, x + cell - 2, y + cell - 2), None, tone)
            for a, line in enumerate(cells[::-1]):
                for b, on in enumerate(line):
                    if on == "1":
                        block(im, column + b, row + a, number)
        elif full:  # the finished rows light up softly
            y = y0 + (rows - full) * cell
            area = (x0, y, x0 + _WELL * cell, y + full * cell)
            im.paste(Image.blend(im.crop(area), Image.new("RGB", (area[2] - area[0], area[3] - area[1]), "#ffffff"), 0.5), area[:2])
        following, _, tint = _PIECES[(number + (j >= 1)) % len(_PIECES)]
        wide, high = len(following[0]), len(following)
        for a, line in enumerate(following):
            for b, on in enumerate(line):
                if on == "1":
                    k = (number + (j >= 1)) % len(_PIECES)
                    im.paste(tiles[k], (round(left_mid - wide * cell / 2 + b * cell), round(54 - high * cell / 2 + a * cell)))
        # The meter jumps up with every finished row and runs down slowly.
        level = 0.0
        for k, turn in enumerate(turns):
            if turn[2]:
                level += turn[2] * 0.42 * max(0, 1 - ((i - (k * 6 + 5)) % 36) / 30)
        bars = 8
        for b in range(bars):
            y = 118 - b * 12
            on = level * bars > b + 0.25
            d.rounded_rectangle((right_mid - 17, y - 9, right_mid + 16, y), 2, ("#36e0c8" if b < 4 else "#ffd84d" if b < 6 else "#ff6f91") if on else "#1a2250")
        frames.append(np.asarray(im))
    return _finish("Falling blocks", spec, frames, ms)


# ---------------------------------------------------------------- blades

_BLADES = (  # (name, colour, rows)
    ("Games", "#58a62c", ("Play now", "Library", "Saved")),
    ("Media", "#1f86d1", ("Pictures", "Videos", "Shows")),
    ("Music", "#ee7d16", ("Albums", "Playlists", "Radio")),
    ("System", "#8450c4", ("Display", "Sound", "Lights")),
)


def _blade_icon(d, s, x, y, kind):
    """A white symbol about 26 pixels wide around x, y."""
    def box(a, b, c, e):
        return [(x + a) * s, (y + b) * s, (x + c) * s, (y + e) * s]
    if kind == "Games":  # a joystick
        d.rounded_rectangle(box(-12, 5, 12, 12), 3 * s, 255)
        d.line(box(0, 6, 4, -5), 255, 4 * s)
        d.ellipse(box(-1, -13, 10, -2), 255)
        d.ellipse(box(-9, 2, -4, 6), 255)
    elif kind == "Media":  # a strip of film
        d.rounded_rectangle(box(-13, -10, 13, 10), 2 * s, 255)
        for k in range(5):
            for top in (-8.5, 6):
                d.rectangle(box(-11 + 5 * k, top, -8.5 + 5 * k, top + 2.5), 0)
        d.polygon([v * s for v in (x - 3.5, y - 4.5, x + 5, y, x - 3.5, y + 4.5)], 0)
    elif kind == "Music":  # two joined notes
        for a in (-11, 4):
            d.ellipse(box(a, 4, a + 9, 11), 255)
            d.rectangle(box(a + 6.5, -10, a + 9, 8), 255)
        d.polygon([v * s for v in (x - 4.5, y - 10, x + 13, y - 13, x + 13, y - 7, x - 4.5, y - 4)], 255)
    elif kind == "Photos":  # a camera
        d.rounded_rectangle(box(-7, -10, 5, 0), 2 * s, 255)
        d.rounded_rectangle(box(-13, -7, 13, 10), 3 * s, 255)
        d.ellipse(box(-6, -4, 6, 8), 0)
        d.ellipse(box(-3.5, -1.5, 3.5, 5.5), 255)
    elif kind == "Video":  # a film camera
        d.rounded_rectangle(box(-13, -3, 5, 10), 2 * s, 255)
        d.polygon([v * s for v in (x + 6, y + 2, x + 13, y - 2, x + 13, y + 9, x + 6, y + 5)], 255)
        d.ellipse(box(-12, -12, -4, -4), 255)
        d.ellipse(box(-3, -12, 5, -4), 255)
    elif kind == "Network":  # a globe
        d.ellipse(box(-12, -12, 12, 12), None, 255, 2 * s)
        d.ellipse(box(-5.5, -12, 5.5, 12), None, 255, round(1.6 * s))
        for a in (-5, 5):
            d.line(box(-10.5, a, 10.5, a), 255, round(1.6 * s))
    else:  # three sliders
        for k, knob in enumerate((-5, 6, -1)):
            a = -8 + 8 * k
            d.rounded_rectangle(box(-13, a - 1.2, 13, a + 1.2), s, 255)
            d.ellipse(box(knob - 4, a - 4, knob + 4, a + 4), 255)


def blades(spec: ScreenSpec) -> Clip:
    """Glossy curved panels that slide over each other, one per section. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    holds, moves, count = 4, 5, len(_BLADES)
    pick, ms = _plan(spec, ([500] * holds + [60] * moves) * count)
    tab = 20
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    all_y, all_x = yy, xx
    bow = 9 * (2 * yy / (h - 1) - 1) ** 2
    mid = h / 2
    left = tab + 12  # contents start here, measured from the edge of their blade
    room = w - 3 * tab - 22

    cards = []
    for name, colour, rows in _BLADES:
        c = _rgb(colour)
        side = Image.new("L", (100 * 4, tab * 4))
        ImageDraw.Draw(side).text((50 * 4, tab * 2), name, 255, _font(14 * 4), "mm", stroke_width=1.6)
        side = np.asarray(side.rotate(90, expand=True).reduce(4), np.float32) / 255
        label = np.zeros((h, w), np.float32)
        top = round(mid) - 50
        label[top:top + 100, :tab] = side

        def heading(d, s):
            d.text((left * s, (mid - 44) * s), name, 255, _font(25 * s), "lm", stroke_width=0.5 * s)
            _blade_icon(d, s, left + room - 28, mid - 44, name)

        def lines(d, s):
            for k, row in enumerate(rows):
                d.text(((left + 8) * s, (mid - 11 + 25 * k) * s), row, 255, _font(18 * s), "lm", stroke_width=0.25 * s)
        pills = [_mask(w, h, lambda d, s: d.rounded_rectangle(
            [v * s for v in (left - 1, mid - 22 + 25 * k, left + room, mid + 1 + 25 * k)], 6 * s, 255)) for k in range(3)]
        face = _ramp(yy[:, 0] / h, (0, "#ffffff"), (0.46, "#eef2f5"), (0.5, "#d9e0e6"), (1, "#f6f8fa"))[:, None]
        cards.append((c, face, label, _mask(w, h, heading), _mask(w, h, lines), pills))

    def slide(a, x, seen):
        """The visible columns of a picture moved right by x pixels, which may be a fraction."""
        whole = math.floor(x)
        out = np.zeros_like(a)
        for step, part in ((whole, 1 - x + whole), (whole + 1, x - whole)):
            if part > 0 and -w < step < w:
                out[:, max(0, step):w + min(0, step)] += a[:, max(0, -step):w - max(0, step)] * part
        return out[:, seen]

    def view(position, row, sheen):
        """`position` 1.5 is halfway between the second and the third blade."""
        image = np.zeros((h, w, 3), np.float32)
        first = math.floor(position) - 2

        def place(at):
            return float(np.interp(at, [-2, -1, 0, 1, 2, 3], [-tab, 0, tab, w - 2 * tab, w - tab, w + 12]))
        for number in range(first, first + 6):
            at = number - position
            x = place(at)
            # Only the strip between this edge, with its shadow, and the next one can be seen.
            seen = slice(max(0, int(x) - 36), min(w, int(place(at + 1)) + 14))
            if x >= w + 10 or seen.stop <= 0:
                continue
            part, yy, xx = image[:, seen], all_y[:, seen], all_x[:, seen]
            u = xx - x - bow[:, seen] * float(np.interp(at, [0, 1], [1, -1]))  # distance from the curved edge
            c, face, label, head, lines, pills = cards[number % count]
            part *= (1 - 0.45 * np.exp(-np.clip(-u, 0, None) / 5))[..., None]  # shadow on the blade below
            tone = _over(face, c, 0.12 + 0.30 * np.clip(u / w, 0, 1))
            arc = np.clip((np.sqrt((u - 0.55 * w) ** 2 + (yy + 1.15 * h) ** 2) - 1.62 * h) / 1.5, 0, 1)
            tone = _over(tone, c, 0.20 * arc)  # the lower half of the panel is behind a big glossy curve
            glass = c * (0.80 + 0.30 * np.exp(-((u - 5) / 5) ** 2) - 0.25 * (u / tab))[..., None]
            glass = _over(glass, np.float32(1), 0.22 * np.clip(1 - yy / (0.42 * h + 0.2 * u), 0, 1) ** 0.5)
            tone = _over(tone, glass, np.clip(tab - u, 0, 1))
            tone = _over(tone, c * 0.35, np.clip(1.4 - np.abs(u - tab), 0, 1) * 0.6)
            tone = _over(tone, np.float32(1), np.clip(1.6 - np.abs(u - 0.8), 0, 1) * 0.85)
            tone = _over(tone, np.float32(1), slide(label, x, seen))
            if number == math.floor(position):
                band = np.exp(-((u + 0.5 * (yy - mid) - sheen * w) / 20) ** 2) * (u > tab + 2)
                tone = _over(tone, np.float32(1), 0.6 * band)
            if -1 < at < 1:
                chosen = row if number == math.floor(position) else 0
                if at <= 0 or number == math.ceil(position):
                    tone = _over(tone, c * 0.55, slide(head, x, seen))
                    pill = slide(pills[chosen], x, seen)
                    gloss = 1.12 - 0.35 * ((yy - mid + 22) % 25 / 25)
                    tone = _over(tone, c * 0.88 * gloss[..., None], pill)
                    text = slide(lines, x, seen)
                    tone = _over(tone, c * 0.30 * (1 - pill[..., None]) + pill[..., None], text)
            part[:] = _over(part, tone, np.clip(u + 0.5, 0, 1))
        return image

    frames = []
    for i in pick:
        k, j = divmod(i, holds + moves)
        if j < holds:
            frames.append(view(k, (0, 0, 1, 2)[j], 0.22 + 0.2 * j))
            continue
        # Several moments blended together, so the slide looks soft with only a few frames.
        moments = [(j - holds + 1 + (m - 3.5) / 24) / (moves + 1) for m in range(8)]
        frames.append(sum(view(k + float(_smooth(t)), 2, 2.0) for t in moments) / len(moments))
    return _finish("Blades", spec, frames, ms)


# ---------------------------------------------------------------- reactor

_CAPSULES = ("Play", "Music", "Storage")


def reactor(spec: ScreenSpec) -> Clip:
    """A glowing green core feeds a menu through ribbed pipes. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [110] * 36)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy, r = 58.0, h / 2, 31.0
    far = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    angle = np.arctan2(yy - cy, xx - cx) / TAU
    acid, deep, hot = _rgb("#7dff1e"), _rgb("#1f8a10"), _rgb("#f2ffc0")

    # Back wall: a leathery relief, lit from the core.
    skin = _noise(h, w, 1.5, 61)
    skin = 1 - np.abs(2 * skin - 1) ** 0.7
    gy, gx = np.gradient(skin)
    facing = -(gx * (cx - xx) + gy * (cy - yy)) / (far + 12)
    wall = np.clip(0.30 + 5.5 * facing, 0, 1.2) * np.exp(-far / 95)
    wall = _rgb("#030805") + wall[..., None] * _rgb("#1c4a16")

    # Pipes: distance from the middle line, and how far along it, for every pixel.
    row_y = [cy + 42 * (k - 1) for k in range(3)]
    menu = w - 116

    def pipe(points, radius):
        a, b, c, e = (np.array(q, np.float32) for q in points)
        t = np.linspace(0, 1, 90)[:, None]
        line = (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * e
        along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        gap = (xx[..., None] - line[:, 0]) ** 2 + (yy[..., None] - line[:, 1]) ** 2
        near = gap.argmin(-1)
        return np.sqrt(gap.min(-1)) / radius, along[near].astype(np.float32), radius, along[-1]
    idle = [pipe(((cx, cy + s * 12), (cx - 8, cy + s * 40), (cx + 10, cy + s * 50), (cx - 2, s * h + (h if s < 0 else 8))), 7.5) for s in (-1, 1)]
    idle.append(pipe(((cx - 12, cy), (cx - 36, cy + 5), (cx - 44, cy - 5), (-8, cy)), 7.5))
    feed = [pipe(((cx + 20, cy + 14 * (k - 1)), (cx + 44, cy + 18 * (k - 1)), (menu - 26, y), (menu + 6, y)), 6.0) for k, y in enumerate(row_y)]

    plasma = _noise(96, 192, 1.75, 71), _noise(96, 192, 1.65, 74)
    beams = _noise(4, 256, 0.9, 73)[0]
    gx, gy = (xx - cx) / r, (yy - cy) / r
    dome = np.sqrt(np.clip(1 - gx * gx - gy * gy, 0, 1))
    lon, lat = np.arctan2(gx, dome + 1e-3) / TAU, np.arcsin(np.clip(gy, -1, 1)) / math.pi + 0.5
    ball = np.clip(r + 0.5 - far, 0, 1)
    font = _font(19)
    words = []
    for k, y in enumerate(row_y):
        words.append(_mask(w, h, lambda d, s: d.text(((menu + 20) * s, y * s), _CAPSULES[k], 255, _font(19 * s), "lm", stroke_width=0.35 * s)))

    def capsule(y):
        """Distance to the outline of a menu row, negative inside, and the height across it from -1 to 1."""
        a, b, half = menu + 14, w - 22, 14.5
        along = np.clip(xx, a, b)
        return np.sqrt((xx - along) ** 2 + (yy - y) ** 2) - half, (yy - y) / half
    rows = [capsule(y) for y in row_y]

    frames = []
    for i in pick:
        p = i / 36
        pulse = 0.5 + 0.5 * math.sin(TAU * 2 * p)
        chosen = (3 * p + 0.54) % 3  # each row is lit for a third of the loop
        lit = [float(_smooth(0.5 - min(abs(chosen - k - 0.5), 3 - abs(chosen - k - 0.5)), -0.06, 0.06)) for k in range(3)]
        image = wall * (0.55 + 0.35 * pulse)
        # Light bleeding out of the core
        ray = beams[((angle + 0.04 * math.sin(TAU * p)) * 256).astype(int) % 256] * beams[((angle * 2 - p) * 256).astype(int) % 256]
        spill = np.exp(-np.clip(far - r, 0, None) / (12 + 6 * pulse)) * 0.55 + np.exp(-np.clip(far - r, 0, None) / 34) * _smooth(ray, 0.14, 0.5) * 0.5
        image = image + (spill * (0.75 + 0.35 * pulse))[..., None] * _rgb("#4fdc14")

        for k, (gap, along, radius, length) in enumerate(idle + feed):
            power = 0.45 if k < 3 else 0.2 + 0.95 * lit[k - 3]
            inside = np.clip((1 - gap) * radius + 0.5, 0, 1)
            shade = np.sqrt(np.clip(1 - gap * gap, 0, 1))
            rib = 0.5 + 0.5 * np.cos(TAU * along / 6.5)
            metal = _rgb("#16241a") * (0.35 + 0.9 * shade * (0.35 + 0.65 * rib))[..., None]
            metal = metal + (np.clip(shade - 0.82, 0, 1) * 1.6 * rib)[..., None] * _rgb("#9fd08a")
            wave = 0.5 + 0.5 * np.cos(TAU * (along / 52 - 2 * p))
            energy = wave ** 4 * power + 0.10 * power
            metal = metal + (energy * (1 - rib) ** 1.5 * (0.3 + 0.7 * shade))[..., None] * acid * 1.5
            image *= (1 - 0.6 * np.exp(-np.clip(gap - 1, 0, None) * 2.2))[..., None]
            image = image + (energy * np.exp(-np.clip(gap - 1, 0, None) * 1.6) * 0.35 * (gap > 1))[..., None] * acid
            image = _over(image, metal, inside)

        # Shell: ten claws around the core turn by one claw per loop.
        turn = np.abs((angle * 10 + p) % 1 - 0.5) * 2  # 0 in the middle of a claw
        reach = np.clip((far - r + 11) / 11, 0, 1)  # claws are pointed on the inside
        claw = np.clip((reach * 0.62 - turn) * far * TAU / 20 + 0.5, 0, 1) * (reach > 0.05) * (far < r + 4)
        ring = np.maximum(claw, np.clip(far - r + 1.5, 0, 1)) * np.clip(r + 8 + 1.5 * (turn < 0.55) - far, 0, 1)
        bevel = np.clip(1 - np.abs(far - r - 2.5) / 7.5, 0, 1)
        shell = _rgb("#1a2a1c") * (0.35 + 1.1 * bevel * (0.55 - 0.45 * gy / 1.3) * (0.7 + 0.5 * (1 - turn)))[..., None]
        shell = shell + (np.exp(-np.abs(far - r + 2) / 1.8) * 0.55 * (turn > 0.4))[..., None] * acid
        # Core: two layers of plasma wrapped around a ball
        a = plasma[0][(lat * 70 + 13).astype(int) % 96, ((lon + p) * 192).astype(int) % 192]
        b = plasma[1][(lat * 80 + 40 + 96 * p).astype(int) % 96, ((lon * 1.3 - p) * 192).astype(int) % 192]
        vein = 1 - np.abs(a + b - 1) * 4
        heat = np.clip(0.10 + 0.42 * np.clip(vein, -0.4, 1) + 0.55 * dome ** 3 + 0.18 * pulse, 0, 1.25)
        core = _ramp(heat, (0, "#041004"), (0.35, "#14600c"), (0.7, "#58d81a"), (0.95, "#c8ff5a"), (1.2, "#f6ffd8"))
        image = _over(image, core, ball)
        image = _over(image, shell, ring)

        for k, (edge, across) in enumerate(rows):
            on = lit[k]
            body = np.clip(0.5 - edge, 0, 1)
            image *= (1 - 0.55 * np.exp(-np.clip(edge, 0, None) / 4))[..., None]
            image = image + (np.exp(-np.clip(edge, 0, None) / 7) * (0.10 + 0.55 * on))[..., None] * _rgb("#46c814")
            dark = _ramp(across * 0.5 + 0.5, (0, "#1f3a1c"), (0.45, "#0b1a0c"), (1, "#061006"))
            bright = _ramp(across * 0.5 + 0.5, (0, "#d8ff7a"), (0.42, "#86ea26"), (0.55, "#5cc414"), (1, "#8cf03a"))
            image = _over(image, dark + (bright - dark) * on, body)
            image = _over(image, _rgb("#3f9a22") + (hot - _rgb("#3f9a22")) * on, np.clip(1.5 - np.abs(edge + 1.5), 0, 1))
            image = _over(image, _rgb("#8cf04a") + (_rgb("#06200a") - _rgb("#8cf04a")) * on, words[k])
        frames.append(image)
    return _finish("Reactor", spec, frames, ms)


# ---------------------------------------------------------------- towers

def towers(spec: ScreenSpec) -> Clip:
    """A slow flight over glass towers in blue fog. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    pick, ms = _plan(spec, [130] * 36)
    ss, period, wide = 2, 4, 18  # the pattern of towers repeats after `period` rows, which is one loop of flight
    rng = np.random.default_rng(20)
    tall = rng.uniform(0.35, 1, (period, wide)) ** 2.4 * 3.3
    tall[rng.uniform(size=tall.shape) < 0.12] = 0
    foot = rng.uniform(0.22, 0.33, (period, wide))
    eye, pitch = np.array([0.0, 4.8, 0.0]), math.radians(35)
    f = min(w, h) * 0.95 * ss
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fx, fy = (xx - w / 2) / (h * 0.9), (yy - h * 0.10) / h
    fog = np.exp(-(fx ** 2 * 1.6 + fy ** 2 * 5))
    sky = _ramp(fog, (0, "#01030f"), (0.25, "#041038"), (0.6, "#0c2b7c"), (0.85, "#235cbc"), (1, "#5a9ce6"))
    lights = []
    for k in range(9):
        lights.append((rng.uniform(1.0, 3.2), rng.uniform(0, TAU, 3), rng.uniform(2.6, 5.5), rng.uniform(0.6, 1.8), int(rng.integers(1, 3)),
                       _rgb(("#a8dcff", "#ffffff", "#9ffbe0", "#c9b6ff")[k % 4])))

    def project(x, y, z, sway):
        x, y = x - eye[0] - sway[0], y - eye[1] - sway[1]
        depth = z * math.cos(pitch) - y * math.sin(pitch)
        high = z * math.sin(pitch) + y * math.cos(pitch)
        x, high = x * sway[2] - high * sway[3], x * sway[3] + high * sway[2]
        return w * ss / 2 + f * x / depth, h * ss * 0.42 - f * high / depth, depth

    levels = [float(v) for v in np.linspace(0.12, 0.95, 11) ** 1.4]
    frames = []
    for i in pick:
        p = i / 36
        roll = math.radians(7 + 2.5 * math.sin(TAU * p))
        sway = (0.25 * math.sin(TAU * p), 0.12 * math.cos(TAU * p), math.cos(roll), math.sin(roll))
        im = Image.fromarray((np.clip(sky, 0, 1) * 255).astype(np.uint8)).resize((w * ss, h * ss), Image.Resampling.BILINEAR)
        d = ImageDraw.Draw(im, "RGBA")
        for row in range(15 + period, -3, -1):
            z = row - period * p
            clear = float(np.clip((14 - z) / 9, 0, 1)) ** 1.3
            if clear <= 0:
                continue
            for column in sorted(range(-wide // 2, wide // 2), key=lambda c: -abs(c + 0.5)):
                top, half = tall[row % period, column % wide], foot[row % period, column % wide]
                x = (column + 0.5) * 0.95
                if top == 0:
                    continue
                corner = [project(x + a * half, top, z + b * half, sway) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                if min(c[2] for c in corner) < 0.5 or max(c[0] for c in corner) < -20 or min(c[0] for c in corner) > w * ss + 20:
                    continue
                low = [project(x + a * half, 0, z + b * half, sway) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                if min(c[1] for c in corner) > h * ss:
                    continue
                shine = 0.75 + 0.25 * math.sin(7.3 * column + 3.1 * (row % period))
                sides = [((0, 1), (48, 120, 235), 170)]
                sides.insert(0, ((1, 2), (28, 74, 180), 180) if x < sway[0] else ((3, 0), (84, 168, 255), 150))
                for (a, b), colour, strength in sides:
                    # Thin layers that all start at the top and end at different depths fade the wall without seams.
                    layer = (*colour, max(1, round(255 * (1 - (1 - strength * clear * shine / 255) ** (1 / len(levels))))))
                    for v in levels:
                        foot_a, foot_b = (tuple(corner[q][n] + (low[q][n] - corner[q][n]) * v for n in (0, 1)) for q in (a, b))
                        d.polygon((corner[a][:2], corner[b][:2], foot_b, foot_a), layer)
                    d.line([corner[b][:2], tuple(corner[b][q] + (low[b][q] - corner[b][q]) * 0.3 for q in (0, 1))], (170, 220, 255, int(90 * clear)), 1)
                d.polygon([c[:2] for c in corner], (78, 156, 250, int(150 * clear * shine)))
                d.line([c[:2] for c in corner + corner[:1]], (190, 230, 255, int(200 * clear)), 2 if z < 6 else 1)
        image = np.asarray(im.reduce(ss), np.float32) / 255
        image = image + (fog ** 2 * 0.12)[..., None] * _rgb("#5a9cf0")
        for reach, at, z, lift, laps, colour in lights:
            tail = 34
            for k in range(tail):
                t = TAU * (p - k * 0.0035) * laps
                x, y, _ = project(reach * math.sin(t + at[0]), 2.6 + lift * 0.5 * math.sin(t + at[1]), z + 1.4 * math.sin(t + at[2]), sway)
                x, y, strong = x / ss, y / ss, (1 - k / tail) ** 1.6
                if -9 < x < w + 9 and -9 < y < h + 9:
                    a, b = max(0, int(y) - 8), max(0, int(x) - 8)
                    box = np.s_[a:int(y) + 10, b:int(x) + 10]
                    gap = (xx[box] - x) ** 2 + (yy[box] - y) ** 2
                    glow = np.exp(-gap / 1.3) * 0.85 + (np.exp(-gap / 14) * 0.40 if k == 0 else 0)
                    image[box] += (glow * strong * (1 if k == 0 else 0.26))[..., None] * colour
        image *= (1 - 0.45 * _smooth(np.sqrt(((xx / w - 0.5) * 1.5) ** 2 + ((yy / h - 0.5) * 1.3) ** 2), 0.45, 1.05))[..., None]
        frames.append(image)
    return _finish("Towers", spec, frames, ms)


# ---------------------------------------------------------------- wave

def wave(spec: ScreenSpec) -> Clip:
    """Silky waves behind a cross-shaped menu that steps aside and back. 36 frames, about 83 s to send."""
    w, h = _canvas(spec)
    rest, move = 11, 7
    lengths = ([165] * rest + [65] * move) * 2
    pick, ms = _plan(spec, lengths)
    when = np.concatenate([[0], np.cumsum(lengths)]) / sum(lengths)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    column = np.arange(w, dtype=np.float32) / w
    slant = np.clip(0.62 * yy / h + 0.38 * xx / w, 0, 1)
    back = _ramp(slant, (0, "#0b1f5c"), (0.35, "#1f4fa8"), (0.7, "#3f8fd0"), (1, "#8fd0ea"))
    back = back * (1 - 0.35 * np.exp(-((xx / w - 0.9) / 0.4) ** 2 - ((yy / h - 0.05) / 0.4) ** 2))[..., None]
    rng = np.random.default_rng(33)
    sparks = [(rng.uniform(0, 1), rng.uniform(), rng.uniform(0, TAU), int(rng.integers(1, 4)), rng.uniform(0.6, 1.3)) for _ in range(22)]

    names = ("Settings", "Photos", "Music", "Video", "Network")
    lists = {2: ("Albums", "Playlists", "Radio"), 3: ("New", "Clips", "Saved")}
    step, home, icon_y = 50, 74, 27
    icons = [_mask(60, 60, lambda d, s: _blade_icon(d, s, 30, 30, name), 6) for name in names]
    titles = {k: _mask(100, 20, lambda d, s: d.text((50 * s, 10 * s), names[k], 255, _font(15 * s), "mm", stroke_width=0.3 * s)) for k in lists}
    items = {}
    for k, rows in lists.items():
        def column_of(d, s):
            for n, row in enumerate(rows):
                size = 20 if n == 0 else 17
                d.text(((home - 18) * s, (76 + 22 * n) * s), row, 255 if n == 0 else 205, _font(size * s), "lm", stroke_width=0.35 * s)
        items[k] = _mask(w, h, column_of)

    def stamp(layer, picture, x, y, size, strength):
        """Add a small picture centred at x, y, scaled by `size`."""
        n = picture.shape
        zoomed = Image.fromarray((picture * 255).astype(np.uint8)).transform(
            (w, h), Image.Transform.AFFINE, (1 / size, 0, n[1] / 2 - x / size, 0, 1 / size, n[0] / 2 - y / size), Image.Resampling.BILINEAR)
        np.maximum(layer, np.asarray(zoomed, np.float32) / 255 * strength, out=layer)

    def curve(t, a, b, c, tilt, height, middle):
        return h * (middle + tilt * (column - 0.5) + height * (
            0.55 * np.sin(TAU * (1.05 * column + a) + t) + 0.30 * np.sin(TAU * (1.9 * column + b) - t) + 0.15 * np.sin(TAU * (3.1 * column + c) + 2 * t)))

    frames = []
    for i in pick:
        t = TAU * float(when[i])
        light = np.zeros((h, w), np.float32)
        for k in range(5):
            top = curve(t, 0.13 * k, 0.21 * k, 0.4 * k, -0.10, 0.17, 0.60)
            low = curve(t, 0.13 * k + 0.09, 0.21 * k + 0.30, 0.4 * k + 0.2, -0.04, 0.20, 0.64)
            upper, lower = np.minimum(top, low), np.maximum(top, low)
            thick = lower - upper
            inside = np.clip(yy - upper + 0.5, 0, 1) * np.clip(lower - yy + 0.5, 0, 1)
            place = np.clip((yy - upper) / (thick + 1), 0, 1)
            light += inside * (1.5 / (thick + 9) + 0.055 * (1 - place))
            light += (np.exp(-((yy - top) / 0.9) ** 2) * 0.22 + np.exp(-((yy - low) / 0.8) ** 2) * 0.10) * (0.5 + 0.5 * np.sin(TAU * (column + 0.17 * k) + t))
        image = _over(back, np.float32(1), np.clip(light * 1.25, 0, 0.8))
        for x, drift, at, laps, size in sparks:
            sx = x * w + 5 * math.sin(t + at)
            sy = float(np.interp(sx, np.arange(w), curve(t, 0.05, 0.2, 0.3, -0.07, 0.18, 0.61))) + (drift - 0.5) * 34
            shine = max(0.0, math.sin(laps * t + at)) ** 2
            image = image + (shine * (np.exp(-((xx - sx) ** 2 + (yy - sy) ** 2) / size) + 0.16 * np.exp(-((xx - sx) ** 2 + (yy - sy) ** 2) / 14)))[..., None]

        # The menu goes one step to the right and later back again.
        half, j = divmod(i, rest + move)
        go = float(_smooth((j - rest + 1) / (move + 1))) if j >= rest else 0.0
        position = 2 + go if half == 0 else 3 - go
        layer = np.zeros((h, w), np.float32)
        for k in range(len(names)):
            near = max(0.0, 1 - abs(k - position))
            x = home + (k - position) * step + (8 * np.sign(k - position) * min(1, abs(k - position)))
            stamp(layer, icons[k], x, icon_y, 0.82 + 0.40 * near, 0.55 + 0.45 * near)
        for k in lists:
            near = float(_smooth(1 - abs(k - position), 0.3, 0.95))
            if near > 0:
                stamp(layer, titles[k], home + (k - position) * step, 52, 1.0, near)
                aside = round((k - position) * 120)
                part = np.zeros_like(layer)
                part[:, max(0, aside):w + min(0, aside)] = items[k][:, max(0, -aside):w - max(0, aside)]
                np.maximum(layer, part * near, out=layer)
        shadow = np.asarray(Image.fromarray((np.clip(layer, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2)), np.float32) / 255
        image = _over(np.clip(image, 0, 1), _rgb("#04123c"), np.clip(np.roll(shadow, 1, 0) * 0.75, 0, 0.6))
        frames.append(_over(image, np.float32(1), layer))
    return _finish("Wave", spec, frames, ms)


# ---------------------------------------------------------------- dual

_TILES = (  # (name, left, top, right, bottom) on the right-hand screen, which is 114x127
    ("Sketch", 5, 5, 109, 41), ("Music", 5, 46, 55, 91), ("Photos", 59, 46, 109, 91), ("Setup", 5, 96, 109, 122),
)
_STROKES = (  # (colour, points) of the little drawing, on the same screen
    ("#2f9e5a", [(10 + 3 * k, 88 - 13 * math.sin(k / 31 * math.pi * 1.9 + 0.3)) for k in range(32)]),
    ("#f08a24", [(84 + 11 * math.cos(k / 16 * TAU), 40 + 11 * math.sin(k / 16 * TAU)) for k in range(17)]),
    ("#c8463c", [(28, 78), (28, 58), (41, 45), (54, 58), (28, 58), (54, 58), (54, 86)]),
    ("#2f7fc4", [(10 + 3 * k, 107 + 3 * math.sin(k * 0.9)) for k in range(32)]),
)


def dual(spec: ScreenSpec) -> Clip:
    """Two small screens: a landscape, and tiles with a hopping frame. 37 frames, about 85 s to send."""
    w, h = _canvas(spec)
    ss = 3
    story = []  # what happens, as (action, step from 0 to 1, tile, milliseconds)
    for k in range(4):
        story += [("rest", 0, k, 350)] * 2 + [("hop", (j + 1) / 4, k, 60) for j in range(3)]
    story += [("reach", (j + 1) / 3, 0, 80) for j in range(3)] + [("tap", 0, 0, 180)]
    story += [("open", (j + 1) / 4, 0, 60) for j in range(3)] + [("draw", (j + 1) / 6, 0, 230) for j in range(6)]
    story += [("done", 0, 0, 500)] + [("close", 1 - (j + 1) / 4, 0, 60) for j in range(3)]
    # The loop starts in the middle of a rest, so its ends match however few frames the screen can hold.
    story = story[6:] + story[:6]
    lengths = [q[3] for q in story]
    pick, ms = _plan(spec, lengths)
    when = np.cumsum([0] + lengths) / sum(lengths)
    ox, oy = (w - 240) // 2, (h - 135) // 2
    lx, rx, top = ox + 4, ox + 122, oy + 4
    ink, steel, pale, mark = "#3d4a57", "#5f86a8", "#dde8f1", "#f0642c"

    def at(x, y, *points):
        return [((x + a) * ss, (y + b) * ss) for a, b in points]

    def rect(x, y, a, b, c, e):
        return [(x + a) * ss, (y + b) * ss, (x + c) * ss - 1, (y + e) * ss - 1]

    def panel(d, x, y):
        """White paper with a fine grid."""
        d.rectangle(rect(x, y, 0, 0, 114, 127), "#fbfcfd")
        for k in range(1, 15):
            d.rectangle(rect(x, y, 8 * k, 0, 8 * k + 1, 127), "#e6ebf0")
        for k in range(1, 16):
            d.rectangle(rect(x, y, 0, 8 * k, 114, 8 * k + 1), "#e6ebf0")

    # Menu screen
    base = Image.new("RGB", (w * ss, h * ss), "#b9c1c9")
    d = ImageDraw.Draw(base)
    for x in (lx, rx):
        d.rounded_rectangle(rect(x, top, -2, -2, 116, 129), 3 * ss, "#7d8893")
        panel(d, x, top)
    for name, a, b, c, e in _TILES:
        d.rectangle(rect(rx, top, a, b, c, e), steel)
        d.rectangle(rect(rx, top, a + 1, b + 1, c - 1, e - 1), "#ffffff")
        d.rectangle(rect(rx, top, a + 2, b + 2, c - 2, e - 2), pale)
        d.rectangle(rect(rx, top, a + 2, (b + e) // 2, c - 2, e - 2), "#cfdeea")
        if c - a > 60:
            d.text(((rx + a + 36) * ss, (top + (b + e) / 2) * ss), name, ink, _font(18 * ss), "lm", stroke_width=0.4 * ss)
            x, y = rx + a + 18, top + (b + e) / 2
        else:
            d.text(((rx + (a + c) / 2) * ss, (top + e - 10) * ss), name, ink, _font(14 * ss), "mm", stroke_width=0.35 * ss)
            x, y = rx + (a + c) / 2, top + b + 17
        if name == "Sketch":
            d.polygon(at(x, y, (-10, 11), (-8, 3), (5, -10), (10, -5), (-3, 8)), "#f0b429")
            d.polygon(at(x, y, (5, -10), (10, -5), (12, -8), (8, -12)), "#d9534a")
            d.polygon(at(x, y, (-10, 11), (-8, 3), (-3, 8)), ink)
        else:
            shape = Image.new("L", (30 * ss, 30 * ss))
            _blade_icon(ImageDraw.Draw(shape), ss, 15, 15, "System" if name == "Setup" else name)
            if name == "Setup":
                shape = shape.resize((22 * ss, 22 * ss), Image.Resampling.BILINEAR)
            base.paste(steel, (round(x * ss - shape.width / 2), round(y * ss - shape.height / 2)), shape)

    # Landscape screen
    d.rectangle(rect(lx, top, 5, 5, 109, 122), steel)
    vx, vy, vw, vh = lx + 6, top + 6, 102, 115
    view = Image.new("RGB", (vw * ss, vh * ss), "#bfe3f5")
    v = ImageDraw.Draw(view)
    for y, c in ((38, "#d3ecf7"), (56, "#e8f5fa")):
        v.rectangle((0, y * ss, vw * ss, vh * ss), c)
    v.ellipse(rect(0, 0, 70, 12, 90, 32), "#ffd45e")
    for c, y, size, speed, turn in (("#9cc7a4", 62, 9, 1.3, 0.4), ("#6fb27c", 76, 7, 1.0, 2.6), ("#4c9a63", 94, 5, 1.6, 4.4)):
        v.polygon([(x * ss, (y - size * math.sin(x / vw * TAU * speed + turn)) * ss) for x in range(0, vw + 1, 2)] + [(vw * ss, vh * ss), (0, vh * ss)], c)
    v.polygon([(q * ss, y * ss) for q, y in ((25, 84), (28, 52), (36, 52), (39, 84))], "#fdfdf8")
    v.polygon([(q * ss, y * ss) for q, y in ((26, 53), (32, 43), (38, 53))], "#c8553d")
    v.rectangle((29 * ss, 73 * ss, 35 * ss, 84 * ss), "#7a5a48")
    for x, y in ((66, 80), (78, 84), (90, 78)):
        v.rectangle(((x - 1) * ss, y * ss, (x + 1) * ss, (y + 9) * ss), "#7a5a48")
        v.ellipse(((x - 6) * ss, (y - 12) * ss, (x + 6) * ss, (y + 2) * ss), "#2f7d4f")

    dots = []  # the drawing as one long row of dots, to reveal bit by bit
    for colour, points in _STROKES:
        for a, b in zip(points, points[1:]):
            n = max(1, round(math.dist(a, b)))
            dots += [(colour, a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n)]

    def paper(share):
        im = Image.new("RGB", (114 * ss, 127 * ss))
        q = ImageDraw.Draw(im)
        panel(q, 0, 0)
        q.rectangle((0, 0, 114 * ss, 21 * ss), steel)
        q.text((6 * ss, 11 * ss), "Sketch", "#ffffff", _font(16 * ss), "lm", stroke_width=0.4 * ss)
        for colour, x, y in dots[:round(share * len(dots))]:
            q.ellipse(((x - 1.3) * ss, (y - 1.3) * ss, (x + 1.3) * ss, (y + 1.3) * ss), colour)
        return im

    def stylus(d, x, y):
        d.line(at(rx, top, (x + 5, y - 7), (x + 25, y - 35)), ink, 7 * ss)
        d.line(at(rx, top, (x + 5, y - 7), (x + 25, y - 35)), "#f4f6f8", 5 * ss)
        d.line(at(rx, top, (x + 11, y - 15), (x + 14, y - 19)), mark, 5 * ss)
        d.polygon(at(rx, top, (x, y), (x + 2.6, y - 8.6), (x + 7.4, y - 5.2)), ink)

    frames = []
    for i in pick:
        action, step, tile, _ = story[i]
        p = float(when[i])
        im = base.copy()
        d = ImageDraw.Draw(im)
        scene = view.copy()
        v = ImageDraw.Draw(scene)
        for y, size, start in ((18, 1.0, 0.1), (36, 0.7, 0.65)):
            x = ((start + p) % 1) * (vw + 44) - 22  # one trip per loop, hidden at both ends
            for a, b, r in ((-9, 1, 6), (0, -2, 8), (9, 1, 6)):
                v.ellipse([(x + (a - r) * size) * ss, (y + (b - r * 0.8) * size) * ss, (x + (a + r) * size) * ss, (y + (b + r * 0.8) * size) * ss], "#ffffff")
        for k in range(4):  # the sails look the same after a quarter turn
            turn = TAU * (k + 5 * p) / 4 + 0.3
            c, e = math.cos(turn), math.sin(turn)
            v.polygon([((32 + c * a - e * b) * ss, (54 + e * a + c * b) * ss) for a, b in ((2, 0), (21, 0), (21, 5), (5, 5))], "#e9eef2", ink)
        im.paste(scene, (vx * ss, vy * ss))

        box = np.array(_TILES[tile][1:], float)
        if action == "hop":
            goal = np.array(_TILES[(tile + 1) % 4][1:], float)
            box = box + (goal - box) * float(_smooth(step)) + np.array([1, 1, -1, -1]) * 4 * math.sin(step * math.pi)
        if action == "tap":
            box += (2, 2, -2, -2)
        if action not in ("draw", "done"):
            a, b, c, e = box + np.array([-2, -2, 2, 2])
            d.rectangle(rect(rx, top, a, b, c, e), None, mark, round(1.6 * ss))
            for x, y, q, r in ((a, b, 1, 1), (c, b, -1, 1), (a, e, 1, -1), (c, e, -1, -1)):
                for m, n in ((11, 4.4), (4.4, 11)):
                    x0, x1 = sorted((x, x + q * m))
                    y0, y1 = sorted((y, y + r * n))
                    d.rectangle(rect(rx, top, x0, y0, x1, y1), mark)
        if action == "tap":
            d.ellipse(rect(rx, top, 74, 13, 94, 33), None, mark, 2 * ss)
        if action in ("open", "close"):
            grow = float(_smooth(step))
            a, b, c, e = (q + (g - q) * grow for q, g in zip(_TILES[0][1:], (0, 0, 114, 127)))
            size, place = (round((c - a) * ss), round((e - b) * ss)), (round((rx + a) * ss), round((top + b) * ss))
            im.paste(paper(action == "close").resize(size, Image.Resampling.BILINEAR), place)
            d.rectangle((*place, place[0] + size[0], place[1] + size[1]), None, steel, 2 * ss)
        elif action in ("draw", "done"):
            im.paste(paper(step if action == "draw" else 1), (rx * ss, top * ss))
        if action == "reach":
            stylus(d, 84 + 34 * (1 - step), 23 + 60 * (1 - step))
        elif action == "tap":
            stylus(d, 84, 23)
        elif action == "draw":
            stylus(d, *dots[round(step * len(dots)) - 1][1:])
        frames.append(np.asarray(im.reduce(ss)))
    return _finish("Dual", spec, frames, ms, dither=False)


# ---------------------------------------------------------------- channels

_CHANNELS = ("Weather", "Music", "Photos", "Game", "Garden", "Sea")


def _channel(kind: str, q: float, w: int, h: int) -> Image.Image:
    """The moving picture of a channel at place q in its loop. It is drawn for 70x46 and fills any size."""
    u = max(w / 70, h / 46)

    def put(*points):
        return [(w / 2 + x * u, h / 2 + y * u) for x, y in points]

    def disc(d, x, y, r, colour, flat=1.0):
        d.ellipse(put((x - r, y - r * flat), (x + r, y + r * flat)), colour)
    t = TAU * q
    top, low = {"Weather": ("#4db4ec", "#c4ebfb"), "Music": ("#5a4fb0", "#b56fc8"), "Photos": ("#f5a04c", "#fbe0a8"),
                "Game": ("#16324a", "#24587a"), "Garden": ("#bfe8f2", "#eefadf"), "Sea": ("#8fd6f0", "#e6f7fb")}[kind]
    im = Image.fromarray((_ramp(np.linspace(0, 1, h), (0, top), (1, low)) * 255).astype(np.uint8)[:, None].repeat(w, 1))
    d = ImageDraw.Draw(im)
    if kind == "Weather":
        for k in range(8):
            a = TAU * k / 8 + t / 8
            d.line(put((-9 + 13 * math.cos(a), -4 + 13 * math.sin(a)), (-9 + 17 * math.cos(a), -4 + 17 * math.sin(a))), "#ffe58a", round(2.2 * u))
        disc(d, -9, -4, 10.5, "#ffd23f")
        x = 9 + 3 * math.sin(t)
        for a, b, r in ((-9, 9, 6), (-1, 5, 9), (9, 8, 7)):
            disc(d, x + a, b, r, "#ffffff")
        d.rounded_rectangle(put((x - 15, 7), (x + 16, 15)), 4 * u, "#ffffff")
    elif kind == "Music":
        for k in range(7):
            tall = 15 + 9 * math.sin(t * (1 + k % 2) + 1.9 * k)
            d.rounded_rectangle(put((-26 + 7.6 * k, 16 - tall), (-20.5 + 7.6 * k, 16)), 1.5 * u, ("#ffe27a", "#8ff0e0", "#ffb0d0")[k % 3])
    elif kind == "Photos":
        disc(d, 12, -3 + 1.5 * math.sin(t), 8, "#fff6d8")
        d.polygon(put((-36, 24), (-36, 8), (-18, -9), (0, 9), (8, 24)), "#a8527a")
        d.polygon(put((-10, 24), (14, 1), (40, 24)), "#7a3a6a")
        d.polygon(put((-18, -9), (-23, -4), (-18, -5), (-13, -4)), "#fff6e8")
        for k in range(3):
            x = -20 + 9 * k + 6 * math.sin(t + k * 0.4)
            y = -14 + 2 * (k % 2)
            d.line(put((x - 3, y - 2), (x, y), (x + 3, y - 2)), "#5a2a50", round(1.3 * u))
    elif kind == "Game":
        for k in range(5):
            for row, c in enumerate(("#ff8a5c", "#ffd45e")):
                d.rounded_rectangle(put((-29 + 12 * k, -18 + 6 * row), (-19 + 12 * k, -14 + 6 * row)), u, c)
        x, y = 20 * math.sin(t), 13 - 17 * abs(math.sin(2 * t))
        disc(d, x, y, 2.8, "#ffffff")
        d.rounded_rectangle(put((x * 0.9 - 8, 16), (x * 0.9 + 8, 19.5)), 1.5 * u, "#5fe0ff")
    elif kind == "Garden":
        d.rectangle(put((-60, 14), (60, 40)), "#7cc46a")
        for x, tall, c, at in ((-18, 20, "#ff7f9f", 0), (0, 27, "#ffb52e", 1), (18, 18, "#a57be8", 2)):
            tip = x + 2.5 * math.sin(t + at)
            d.line(put((x, 16), ((x + tip) / 2, 16 - tall / 2), (tip, 16 - tall)), "#3f9a4a", round(2 * u))
            disc(d, x + 4, 12, 3.6, "#4fae58", 0.5)
            for k in range(6):
                a = TAU * k / 6 + 0.12 * math.sin(t + at)
                disc(d, tip + 4.4 * math.cos(a), 16 - tall + 4.4 * math.sin(a), 3, c)
            disc(d, tip, 16 - tall, 2.8, "#fff3c0")
    else:
        rock = 0.10 * math.sin(t)
        turn = [(x * math.cos(rock) - y * math.sin(rock) + 1, x * math.sin(rock) + y * math.cos(rock) + 6 + math.sin(t)) for x, y in
                ((-13, 0), (13, 0), (8, 7), (-9, 7), (-1, -21), (-1, -3), (-13, -3), (2, -17), (2, -3), (12, -3))]
        d.polygon(put(*turn[4:7]), "#ffffff")
        d.polygon(put(*turn[7:]), "#ff8f6b")
        d.polygon(put(*turn[:4]), "#8a4b36")
        for y, c, shift in ((9, "#4aa8dc", 0), (14, "#2f86c4", math.pi)):
            d.polygon(put(*[(x, y + 1.6 * math.sin(x / 70 * TAU * 4 + t + shift)) for x in range(-70, 71, 2)], (70, 80), (-70, 80)), c)
    return im


def channels(spec: ScreenSpec) -> Clip:
    """Rounded picture tiles; a pointer glides over them and opens one. 38 frames, about 87 s to send."""
    w, h = _canvas(spec)
    ss, route = 3, (0, 1, 5, 4)
    story = []  # (action, step from 0 to 1, place on the route, milliseconds)
    for k in range(4):
        story += [("rest", 0, k, 230)] * 3 + [("glide", (j + 1) / 5, k, 80) for j in range(4)]
    story += [("press", 0, 0, 160)] + [("zoom", (j + 1) / 4, 0, 70) for j in range(3)]
    story += [("full", 1, 0, 420)] * 3 + [("zoom", 1 - (j + 1) / 4, 0, 70) for j in range(3)]
    # The loop starts in the middle of a rest, so its ends match however few frames the screen can hold.
    story = story[8:] + story[:8]
    lengths = [q[3] for q in story]
    pick, ms = _plan(spec, lengths)
    when = np.cumsum([0] + lengths) / sum(lengths)
    cyan = _rgb("#2cb9e8")
    ox, oy = (w - 240) / 2, (h - 135) / 2
    tiles = [(ox + 8 + 77 * (k % 3), oy + 5 + 53 * (k // 3), ox + 78 + 77 * (k % 3), oy + 51 + 53 * (k // 3)) for k in range(6)]

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    back = _ramp(yy / h, (0, "#ffffff"), (1, "#e6ebee")) * np.where(yy % 3 < 1, 0.975, 1.0)[..., None].astype(np.float32)
    edge = yy - (h - 6.5 - 15 * _smooth(np.abs((xx - w / 2) / (w / 2)), 0.42, 0.72))  # it hangs down in the middle
    shelf = _ramp((yy - h + 24) / 24, (0, "#dfe5e9"), (1, "#c3ccd3"))
    back = _over(back, shelf, np.clip(edge + 0.5, 0, 1))
    back = _over(back, cyan, np.exp(-np.clip(np.abs(edge) - 0.7, 0, None) ** 2 / 1.2))
    glows = [_mask(w, h, lambda d, s: d.rounded_rectangle([v * s for v in (a - 4, b - 4, c + 4, e + 4)], 10 * s, 255), 2) for a, b, c, e in tiles]
    glows = [np.asarray(Image.fromarray((g * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)), np.float32) / 255 for g in glows]

    def tile(im, box, kind, q, radius, line, colour):
        a, b, c, e = (round(v * ss) for v in box)
        shape = Image.new("L", (c - a, e - b))
        ImageDraw.Draw(shape).rounded_rectangle((0, 0, c - a - 1, e - b - 1), radius * ss, 255)
        im.paste(_channel(kind, q, c - a, e - b), (a, b), shape)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((a - ss, b - ss, c + ss - 1, e + ss - 1), (radius + 1) * ss, None, "#ffffff", 2 * ss)
        d.rounded_rectangle((a - 2 * ss, b - 2 * ss, c + 2 * ss - 1, e + 2 * ss - 1), (radius + 2) * ss, None, colour, round(line * ss))

    def spot(k):
        a, b, c, e = tiles[k]
        return a + 52, b + 34

    frames = []
    for i in pick:
        action, step, place, _ = story[i]
        p = float(when[i])
        here, there = route[place], route[(place + 1) % 4]
        go = float(_smooth(step)) if action == "glide" else 0.0
        image = back
        for k, part in ((here, _smooth(1 - go, 0.4, 1)), (there, _smooth(go, 0.4, 1))):
            if part > 0:
                image = _over(image, cyan, glows[k] * float(part) * 0.9)
        im = Image.fromarray((np.clip(image, 0, 1) * 255).astype(np.uint8)).resize((w * ss, h * ss), Image.Resampling.BILINEAR)
        d = ImageDraw.Draw(im)
        focus = here if go < 0.5 else there
        for k, box in enumerate(tiles):
            q = p * (4 if _CHANNELS[k] != "Game" else 2)
            lit = k == focus
            grow = (1.5 if action != "press" else 0) if lit else 0
            tile(im, np.array(box) + np.array([-1, -1, 1, 1]) * grow, _CHANNELS[k], q, 7, 1.8 if lit else 1, "#2cb9e8" if lit else "#b4bec6")
        d = ImageDraw.Draw(im)
        if action in ("zoom", "full"):
            grow = float(_smooth(step)) if action == "zoom" else 1.0
            box = [a + (b - a) * grow for a, b in zip(tiles[here], (0, 0, w, h - 32))]
            tile(im, box, _CHANNELS[here], p * 4, 7 * (1 - grow), 1.8, "#2cb9e8")
            if action == "full":
                d.rectangle((0, (h - 32) * ss, w * ss, h * ss), "#f4f8fa")
                d.rectangle((0, (h - 33) * ss, w * ss, (h - 31) * ss), "#2cb9e8")
                d.text((w / 2 * ss, (h - 15) * ss), _CHANNELS[here], "#1f5f86", _font(24 * ss), "mm", stroke_width=0.6 * ss)
        else:
            d.text((w / 2 * ss, (h - 18.5) * ss), _CHANNELS[focus], "#4a5a66", _font(16 * ss), "mm", stroke_width=0.4 * ss)
            (x0, y0), (x1, y1) = spot(here), spot(there)
            x, y = x0 + (x1 - x0) * go, y0 + (y1 - y0) * go - 5 * math.sin(go * math.pi)
            r = 5.5 if action == "press" else 7
            for grow, dy, c in ((1.5, 1.2, "#8b9aa5"), (0, 0, "#ffffff"), (-2.2, 0, "#2cb9e8")):
                d.ellipse([v * ss for v in (x - r - grow, y - r - grow + dy, x + r + grow, y + r + grow + dy)], c)
        frames.append(np.asarray(im.reduce(ss)))
    return _finish("Channels", spec, frames, ms)


def _label(name: str, frames: int) -> str:
    return f"{name} ({round(frames * SEND_SECONDS)} s to send)"


GENERATORS = {  # id: (label, function)
    "ringworld": (_label("Ringworld", 36), ringworld),
    "imageboard": (_label("Imageboard", 36), imageboard),
    "synthwave": (_label("Synthwave drive", 32), synthwave),
    "rainy_window": (_label("Rainy window at night", 36), rainy_window),
    "campfire": (_label("Pixel campfire", 30), campfire),
    "falling_blocks": (_label("Falling blocks", 36), falling_blocks),
    "blades": (_label("Blades", 36), blades),
    "reactor": (_label("Reactor", 36), reactor),
    "towers": (_label("Towers", 36), towers),
    "wave": (_label("Wave", 36), wave),
    "dual": (_label("Dual", 37), dual),
    "channels": (_label("Channels", 38), channels),
}
