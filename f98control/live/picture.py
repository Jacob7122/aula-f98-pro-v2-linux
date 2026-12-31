"""Paint a picture or an animation over the keys."""
import math

import numpy as np

from .base import (BRIGHTNESS, H, KEYS, KX, PALETTES, PITCH, W, Engine, FlashLimiter, LiveError, Option, light,
                   linear, pick, ramp)

_BOX = np.array([(k.x, k.y, k.x + k.w, k.y + k.h) for k in KEYS]) / PITCH + np.array([-.07, -.07, .07, .07])
_DECODE = linear(np.arange(256))


def _box_mean(image, box):
    """Mean colour of (H, W, 3) linear light inside fractional pixel boxes; outside the picture is black."""
    h, w = image.shape[:2]
    table = np.zeros((h + 1, w + 1, 3))
    table[1:, 1:] = image.cumsum(0).cumsum(1)

    def at(x, y):
        x, y = np.clip(x, 0, w), np.clip(y, 0, h)
        ix, iy = np.minimum(x.astype(int), w - 1), np.minimum(y.astype(int), h - 1)
        fx, fy = (x - ix)[:, None], (y - iy)[:, None]
        return ((table[iy, ix] * (1 - fx) + table[iy, ix + 1] * fx) * (1 - fy)
                + (table[iy + 1, ix] * (1 - fx) + table[iy + 1, ix + 1] * fx) * fy)

    x0, y0, x1, y1 = box.T
    area = np.maximum((x1 - x0) * (y1 - y0), 1e-9)[:, None]
    return np.maximum(at(x1, y1) - at(x0, y1) - at(x1, y0) + at(x0, y0), 0) / area


def sample(image, fit="fill"):
    """uint8 (H, W), (H, W, 3) or (H, W, 4) -> key colours (95, 3) in linear light."""
    image = np.asarray(image)
    if image.ndim == 2:
        image = np.repeat(image[:, :, None], 3, 2)
    if image.ndim != 3 or image.shape[2] not in (3, 4) or image.dtype != np.uint8 or not image.size:
        raise LiveError("This picture format cannot be shown.")
    step = max(1, max(image.shape[:2]) // 480)              # plenty for 95 keys, and quick for huge photos
    image = image[::step, ::step]
    lin = _DECODE[image[:, :, :3]]
    if image.shape[2] == 4:
        lin = lin * (image[:, :, 3:] / 255)
    h, w = lin.shape[:2]
    sx, sy = w / W, h / H                                   # pixels per key pitch
    if fit != "stretch":
        sx = sy = (min if fit == "fill" else max)(sx, sy)
    off = np.array([(w - W * sx) / 2, (h - H * sy) / 2] * 2)
    return _box_mean(lin, _BOX * np.array([sx, sy, sx, sy]) + off)


class Picture(Engine):
    id, name = "picture", "Picture"
    description = "A picture or animation spread over the keys."
    options = [Option("fit", "Fit", "choice", "fill", (("fill", "Fill the board"), ("fit", "Show all of it"), ("stretch", "Stretch"))),
               Option("vivid", "Colour strength", "range", 140, min=0, max=250, step=10, unit="%"),
               Option("rate", "Animation speed", "range", 100, min=25, max=300, step=25, unit="%"),
               Option("blend", "Blend between frames", "toggle", True), BRIGHTNESS]

    def __init__(self, seed=0, frames=None, delays=None, **values):
        self._frames, self._ends, self._cache = [], None, None
        super().__init__(seed, **values)
        if frames is not None:
            self.set_frames(frames, delays)

    def set_frames(self, frames, delays=None):
        """One uint8 picture or a list/array of them; delays in ms, one number or one per frame."""
        if isinstance(frames, np.ndarray) and (frames.ndim == 2 or frames.ndim == 3 and frames.shape[-1] in (3, 4)):
            frames = [frames]
        frames = list(frames)
        if not frames:
            raise LiveError("This picture has no frames.")
        d = np.broadcast_to(np.asarray(100 if delays is None else delays, float), len(frames))
        fit = self.values["fit"]
        keys = np.stack([sample(f, fit) for f in frames])
        self._frames, self._ends, self._cache = frames, np.cumsum(np.maximum(d, 10)) / 1000, (fit, keys)

    def open(self):
        self.limit, self.before, self.at = FlashLimiter(), None, 0.0

    def render(self, t):
        v = self.values
        if not self._frames:
            self.message = "Choose a picture first."
            return pick(ramp(PALETTES["neon"][1]), KX / W) * light(0.25)
        self.message = ""
        if self._cache[0] != v["fit"]:
            self._cache = v["fit"], np.stack([sample(f, v["fit"]) for f in self._frames])
        keys, ends = self._cache[1], self._ends
        self.at += max(t - self.before, 0) * v["rate"] / 100 if self.before is not None else 0
        self.before = t
        at = math.fmod(self.at, ends[-1])
        i = min(int(np.searchsorted(ends, at, "right")), len(ends) - 1)
        rgb = keys[i]
        if v["blend"] and len(keys) > 1:
            start = ends[i - 1] if i else 0.0
            f = (at - start) / (ends[i] - start)
            rgb = rgb * (1 - f) + keys[(i + 1) % len(keys)] * f
        grey = rgb.mean(1, keepdims=True)                   # LEDs wash colours out, so a little extra helps
        rgb = np.clip(grey + (rgb - grey) * v["vivid"] / 100, 0, 1)
        return self.limit(t, rgb) if len(keys) > 1 else rgb
