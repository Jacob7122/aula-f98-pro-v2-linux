from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFont

from .model import Cancelled, Clip, Edit, MediaError, Rendered, ScreenSpec, TextOverlay
from .rgb565 import dither_rgb565

_FONTS = ("DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial_Bold.ttf")


def _timeline(clip: Clip, edit: Edit) -> list[tuple[int, float]]:
    """(source frame, ms) in play order after trim, speed, reverse and ping-pong."""
    end = clip.total_ms if edit.trim_end_ms is None else min(edit.trim_end_ms, clip.total_ms)
    start, now, out, at_start = edit.trim_start_ms, 0.0, [], len(clip.frames) - 1
    for i, ms in enumerate(clip.durations):
        shown = min(now + ms, end) - max(now, start)
        if shown > 0.01:
            out.append((i, shown / edit.speed))
        if now <= start < now + ms:
            at_start = i
        now += ms
    out = out or [(at_start, clip.durations[at_start] / edit.speed)]
    if edit.reverse:
        out.reverse()
    if edit.ping_pong:
        out += out[-2:0:-1]
    return out


def _merge(seq: list[tuple[int, int]], count: int) -> list[tuple[int, int]]:
    """Even groups, each shown for its whole time by its first frame, or by a clearly longer held one."""
    out, n = [], len(seq)
    for g in range(count):
        group = seq[g * n // count:(g + 1) * n // count]
        longest = max(group, key=lambda f: f[1])
        out.append(((longest if longest[1] > 2 * group[0][1] else group[0])[0], sum(f[1] for f in group)))
    return out


def _schedule(timeline: list[tuple[int, float]], limit: int, unit: float, longest: int, shortest: int = 1) -> list[tuple[int, int]]:
    """(source frame, delay units), at most `limit` entries, without the total drifting."""
    seq, now, done = [], 0.0, 0
    for i, ms in timeline:
        now += ms
        # Rounding the running time instead of each delay keeps the error under half a unit.
        # A frame too short to get a unit is dropped and its time goes to the next one.
        units = int(now / unit + 0.5) - done
        if units >= shortest:
            seq.append((i, units))
            done += units
    rest = int(now / unit + 0.5) - done
    if seq and rest > 0:
        seq[-1] = (seq[-1][0], seq[-1][1] + rest)
    seq = seq or [(timeline[0][0], shortest)]
    if len(seq) == 1:
        return [(seq[0][0], min(seq[0][1], longest))]

    # Holds longer than the device allows become repeats of the same frame, so make room for those.
    count = min(limit, len(seq))
    merged = _merge(seq, count)
    needed = sum(-(-u // longest) for _, u in merged)
    fits = sum(u for _, u in seq) <= limit * longest
    while fits and needed > limit and count > max(1, limit // 2):
        count = max(limit // 2, 1, count - (needed - limit))
        merged = _merge(seq, count)
        needed = sum(-(-u // longest) for _, u in merged)
    out, spare = [], limit - count
    for i, units in merged:
        while units > longest and spare:
            part = min(longest, units - shortest)
            out.append((i, part))
            units -= part
            spare -= 1
        out.append((i, min(units, longest)))
    return out


@lru_cache(32)
def _font(path: str, size: int):
    for name in (path, *_FONTS) if path else _FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _text_layer(text: TextOverlay, spec: ScreenSpec) -> Image.Image | None:
    if not text.text.strip():
        return None
    layer = Image.new("RGBA", (spec.width, spec.height))
    draw = ImageDraw.Draw(layer)
    font = _font(text.font, max(4, round(text.size * spec.height / 100)))
    stroke = round(text.outline)
    left, top, right, bottom = draw.multiline_textbbox((0, 0), text.text, font=font, stroke_width=stroke, align="center")
    at = ((spec.width - (right - left)) * text.x - left, (spec.height - (bottom - top)) * text.y - top)
    draw.multiline_text(at, text.text, font=font, fill=text.colour, align="center",
                        stroke_width=stroke, stroke_fill=text.outline_colour)
    return layer


def _span(size: float, screen: int, pan: float) -> tuple[int, int, float]:
    """Visible pixels first..last on one axis, and where the scaled picture starts."""
    start = (screen - size) * (1 + pan) / 2
    first = min(screen - 1, max(0, round(start)))
    return first, max(first + 1, min(screen, round(start + size))), start


class _Painter:
    def __init__(self, clip: Clip, edit: Edit, spec: ScreenSpec):
        self.clip, self.edit, self.spec = clip, edit, spec
        self.background = ImageColor.getrgb(edit.background)
        self.text = _text_layer(edit.text, spec) if edit.text else None
        self.turns = [t for on, t in (
            (edit.rotate == 90, Image.Transpose.ROTATE_270), (edit.rotate == 180, Image.Transpose.ROTATE_180),
            (edit.rotate == 270, Image.Transpose.ROTATE_90), (edit.flip_h, Image.Transpose.FLIP_LEFT_RIGHT),
            (edit.flip_v, Image.Transpose.FLIP_TOP_BOTTOM)) if on]
        self.lut = None
        if (edit.brightness, edit.contrast, edit.gamma) != (1, 1, 1):
            v = np.clip((np.arange(256) / 255 * edit.brightness - 0.5) * edit.contrast + 0.5, 0, 1)
            self.lut = np.rint(v ** (1 / edit.gamma) * 255).astype(int).tolist()

    def paint(self, index: int) -> np.ndarray:
        edit, w, h = self.edit, self.spec.width, self.spec.height
        im = Image.fromarray(self.clip.frames[index])
        for turn in self.turns:
            im = im.transpose(turn)
        sx, sy = w / im.width, h / im.height
        if edit.fit != "stretch":
            sx = sy = min(sx, sy) if edit.fit == "fit" else max(sx, sy)
        sx, sy = sx * edit.zoom, sy * edit.zoom
        x0, x1, left = _span(im.width * sx, w, edit.pan_x)
        y0, y1, top = _span(im.height * sy, h, edit.pan_y)
        box = [max(0.0, (x0 - left) / sx), max(0.0, (y0 - top) / sy),
               min(im.width, (x1 - left) / sx), min(im.height, (y1 - top) / sy)]
        if (x1 - x0, y1 - y0) != im.size or box != [0, 0, *im.size]:
            # Lanczos is crisper when shrinking, but leaves visible ripples around edges when enlarging.
            method = Image.Resampling.LANCZOS if sx < 1 and sy < 1 else Image.Resampling.BICUBIC
            im = im.resize((x1 - x0, y1 - y0), method, box=box, reducing_gap=3.0)
        if edit.saturation != 1:
            im = ImageEnhance.Color(im).enhance(edit.saturation)
        if self.lut:
            im = im.point(self.lut * 3 + (list(range(256)) if im.mode == "RGBA" else []))
        if im.mode == "RGBA" or im.size != (w, h):
            canvas = Image.new("RGB", (w, h), self.background)
            canvas.paste(im, (x0, y0), im if im.mode == "RGBA" else None)
            im = canvas
        if self.text:
            im.paste(self.text, (0, 0), self.text)
        out = np.asarray(im)
        return dither_rgb565(out) if edit.dither else out


def render(clip: Clip, edit: Edit, spec: ScreenSpec, progress=None, cancelled=None) -> Rendered:
    if not clip.frames:
        raise MediaError("There are no pictures to show.")
    edit = edit.cleaned()
    limit = min(spec.max_frames, edit.max_frames or spec.max_frames)
    plan = _schedule(_timeline(clip, edit), limit, spec.delay_unit_ms, spec.max_delay_units, spec.min_delay_units)
    painter, first_use = _Painter(clip, edit, spec), {}
    frames = np.empty((len(plan), spec.height, spec.width, 3), np.uint8)
    for n, (i, _) in enumerate(plan):
        if cancelled and cancelled():
            raise Cancelled
        frames[n] = frames[first_use[i]] if i in first_use else painter.paint(i)
        first_use.setdefault(i, n)
        if progress:
            progress((n + 1) / len(plan))
    return Rendered(frames, [units for _, units in plan], spec.delay_unit_ms)


def render_frame(clip: Clip, edit: Edit, spec: ScreenSpec, at_ms: float = 0) -> np.ndarray:
    """One finished frame at a time of the untrimmed clip, for live previews while a slider moves."""
    if not clip.frames:
        raise MediaError("There are no pictures to show.")
    index = int(np.searchsorted(np.cumsum(clip.durations), at_ms, side="right"))
    return _Painter(clip, edit.cleaned(), spec).paint(min(index, len(clip.frames) - 1))
