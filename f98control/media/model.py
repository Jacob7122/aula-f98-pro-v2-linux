from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields

import numpy as np
from PIL import ImageColor


class MediaError(Exception):
    """The message is written for the user and can be shown as it is."""


class Cancelled(Exception):
    """The caller's `cancelled` callback returned true."""


@dataclass(frozen=True)
class ScreenSpec:
    width: int
    height: int
    max_frames: int
    delay_unit_ms: float
    max_delay_units: int
    big_endian: bool
    min_delay_units: int = 1

    def __post_init__(self):
        if min(self.width, self.height, self.max_frames, self.max_delay_units) < 1 or self.delay_unit_ms <= 0:
            raise ValueError("Screen sizes, limits and the delay unit must be positive")


@dataclass
class Clip:
    """Source frames, HxWx3 or HxWx4 uint8, already scaled down to a working size."""
    frames: list[np.ndarray]
    durations: list[float]  # ms, one per frame
    name: str = ""
    source_size: tuple[int, int] = (0, 0)
    source_frames: int = 0  # 0 when unknown; more than len(frames) if some were skipped

    @property
    def total_ms(self) -> float:
        return sum(self.durations)

    @property
    def animated(self) -> bool:
        return len(self.frames) > 1


@dataclass
class Rendered:
    """What goes to the screen. Unpacks as `frames, durations = render(...)`."""
    frames: np.ndarray  # N x height x width x 3, uint8
    delays: list[int]   # in units of delay_unit_ms, as the device wants them
    delay_unit_ms: float

    @property
    def durations(self) -> list[float]:
        return [d * self.delay_unit_ms for d in self.delays]

    @property
    def total_ms(self) -> float:
        return sum(self.delays) * self.delay_unit_ms

    def __iter__(self):
        return iter((self.frames, self.durations))

    def __len__(self):
        return len(self.delays)


def _clean(obj, limits: dict, colours: tuple):
    """Clamp numbers and replace anything unusable with the field's default, in place."""
    defaults = type(obj)()
    for name, (low, high) in limits.items():
        try:
            value = float(getattr(obj, name))
        except (TypeError, ValueError):
            value = math.nan
        setattr(obj, name, min(high, max(low, value)) if math.isfinite(value) else getattr(defaults, name))
    for name in colours:
        try:
            setattr(obj, name, "#%02x%02x%02x" % ImageColor.getrgb(getattr(obj, name))[:3])
        except (ValueError, TypeError, AttributeError):
            setattr(obj, name, getattr(defaults, name))
    return obj


def _known(cls, data) -> dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names} if isinstance(data, dict) else {}


@dataclass
class TextOverlay:
    text: str = ""
    size: float = 16.0   # line height in percent of the screen height
    colour: str = "#ffffff"
    x: float = 0.5       # 0 = against the left edge, 1 = against the right edge
    y: float = 0.9       # 0 = top, 1 = bottom
    outline: float = 1.0  # screen pixels, 0 for none
    outline_colour: str = "#000000"
    font: str = ""       # path of a font file, empty for the default bold sans

    def cleaned(self) -> TextOverlay:
        new = TextOverlay(**asdict(self))
        new.text, new.font = str(new.text or ""), str(new.font or "")
        return _clean(new, {"size": (1, 100), "x": (0, 1), "y": (0, 1), "outline": (0, 20)},
                      ("colour", "outline_colour"))


FIT_MODES = ("fit", "fill", "stretch")


@dataclass
class Edit:
    """Everything the user changed. The clip itself is never modified."""
    fit: str = "fit"
    zoom: float = 1.0
    pan_x: float = 0.0  # -1 shows the left end of the picture, 1 the right end
    pan_y: float = 0.0  # -1 shows the top, 1 the bottom
    rotate: int = 0     # degrees clockwise: 0, 90, 180, 270
    flip_h: bool = False
    flip_v: bool = False
    background: str = "#000000"
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    gamma: float = 1.0  # above 1 brightens the mid tones
    trim_start_ms: float = 0.0
    trim_end_ms: float | None = None  # None plays to the end
    speed: float = 1.0
    reverse: bool = False
    ping_pong: bool = False
    max_frames: int | None = None  # None uses all the screen allows
    dither: bool = False
    text: TextOverlay | None = field(default=None)

    def cleaned(self) -> Edit:
        """A copy with every value inside its valid range."""
        new = Edit(**{f.name: getattr(self, f.name) for f in fields(self)})
        new.text = new.text.cleaned() if isinstance(new.text, TextOverlay) else None
        if new.fit not in FIT_MODES:
            new.fit = "fit"
        for name in ("flip_h", "flip_v", "reverse", "ping_pong", "dither"):
            setattr(new, name, bool(getattr(new, name)))
        limits = {"zoom": (0.1, 20), "pan_x": (-1, 1), "pan_y": (-1, 1), "rotate": (-1e6, 1e6),
                  "brightness": (0, 4), "contrast": (0, 4), "saturation": (0, 4), "gamma": (0.1, 10),
                  "trim_start_ms": (0, 1e12), "speed": (0.05, 20)}
        for name, limit in (("trim_end_ms", (0, 1e12)), ("max_frames", (1, 1e6))):
            if getattr(new, name) is not None:
                limits[name] = limit
        _clean(new, limits, ("background",))
        new.rotate = round(new.rotate / 90) % 4 * 90
        if new.max_frames is not None:
            new.max_frames = int(new.max_frames)
        return new

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Edit:
        """Ignores unknown keys and repairs bad values, so old or edited files still open."""
        values = _known(cls, data)
        if isinstance(values.get("text"), dict):
            values["text"] = TextOverlay(**_known(TextOverlay, values["text"]))
        return cls(**values).cleaned()

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, text: str) -> Edit:
        return cls.from_dict(json.loads(text))
