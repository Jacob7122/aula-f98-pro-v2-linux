from __future__ import annotations

import io
import json
import math
import os
import select
import shutil
import struct
import subprocess
import time
import warnings
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .model import Cancelled, Clip, MediaError, ScreenSpec

IMAGE_EXTENSIONS = (".gif", ".png", ".apng", ".webp", ".jpg", ".jpeg", ".bmp")
VIDEO_EXTENSIONS = (".mp4", ".m4v", ".webm", ".mkv", ".mov", ".avi")
_FORMATS = ("GIF", "PNG", "WEBP", "JPEG", "BMP")
_DEMUXERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi"

MAX_IMAGE_BYTES = 256 << 20
MAX_STILL_PIXELS = 64_000_000   # JPEG may be larger, since it is shrunk while decoding
MAX_ANIMATED_PIXELS = 16_000_000
FRAME_MEMORY = 192 << 20        # total for the frames kept from one clip
VIDEO_TIMEOUT = 180.0           # seconds
KEYFRAMES_ONLY_ABOVE = 1800.0   # seconds; decoding every frame of a longer video takes minutes


def load(path, spec: ScreenSpec, progress=None, cancelled=None) -> Clip:
    """Read a picture, animation or video. `progress` gets 0..1, `cancelled` returns true to stop.

    Raises MediaError with a message for the user, or Cancelled.
    """
    path = Path(path)
    try:
        if not path.is_file():
            raise MediaError(f"“{path.name}” is not a file." if path.exists() else f"“{path.name}” could not be found.")
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(16)
    except OSError as e:
        raise MediaError(f"“{path.name}” could not be opened. Check that you are allowed to read it.") from e
    if not size:
        raise MediaError(f"“{path.name}” is empty.")
    video = head[4:8] == b"ftyp" or head[:4] == b"\x1aE\xdf\xa3" or head[8:12] == b"AVI "
    image = head[:4] in (b"GIF8", b"\x89PNG") or head[:2] in (b"\xff\xd8", b"BM") or head[8:12] == b"WEBP"
    if not image and not video:
        video = path.suffix.lower() in VIDEO_EXTENSIONS
        if not video and path.suffix.lower() not in IMAGE_EXTENSIONS:
            raise MediaError(f"“{path.name}” is not a supported type. Use a GIF, PNG, JPEG, WebP or BMP picture, "
                             "or an MP4, WebM, MKV or MOV video.")
    if not video and size > MAX_IMAGE_BYTES:
        raise MediaError(f"“{path.name}” is too large. Pictures and GIFs can be up to {MAX_IMAGE_BYTES >> 20} MB.")
    tick = _Tick(progress, cancelled)
    try:
        clip = (_video if video else _gif if head[:4] == b"GIF8" else _image)(path, spec, tick)
    except (MediaError, Cancelled):
        raise
    except (Image.DecompressionBombError, MemoryError) as e:
        raise _too_big(path) from e
    except Exception as e:  # decoders raise nearly anything on damaged data
        raise MediaError(f"“{path.name}” is damaged or not really a {path.suffix.lstrip('.').upper() or 'media'} file.") from e
    clip.name = path.name
    tick(1)
    return clip


def _too_big(path):
    return MediaError(f"The picture in “{path.name}” is too large. Make it smaller and try again.")


class _Tick:
    def __init__(self, progress, cancelled):
        self.progress, self.cancelled = progress, cancelled

    def __call__(self, fraction=None):
        if self.cancelled and self.cancelled():
            raise Cancelled
        if self.progress and fraction is not None:
            self.progress(min(1.0, fraction))


def _working_size(w: int, h: int, spec: ScreenSpec, detail: int = 2) -> tuple[int, int]:
    """Covers the screen `detail` times over in either orientation, to leave room for zoom and rotation."""
    box = detail * max(spec.width, spec.height)
    area = min(4 * box * box, FRAME_MEMORY / 4 / min(spec.max_frames, 1000))
    scale = min(1, max(box / w, box / h), math.sqrt(area / (w * h)))
    return max(1, round(w * scale)), max(1, round(h * scale))


class _Keeper:
    """Collects an even sample of the frames. With an unknown count it thins out as it goes."""

    def __init__(self, size: tuple[int, int], spec: ScreenSpec, count: int | None):
        self.size, self.count = size, count
        # More than the screen holds, so that a trimmed part still has enough frames.
        self.keep = max(1, min(max(64, 4 * spec.max_frames), FRAME_MEMORY // (4 * size[0] * size[1])))
        self.frames, self.durations, self.seen, self.stride = [], [], 0, 1

    def add(self, picture, ms: float):
        i, self.seen = self.seen, self.seen + 1
        if self.count:
            wanted = self.count <= self.keep or i * self.keep // self.count != (i - 1) * self.keep // self.count
        else:
            wanted = i % self.stride == 0
        if i and not wanted:
            self.durations[-1] += ms
            return
        self.frames.append(self._shrink(picture))
        self.durations.append(ms)
        if len(self.frames) > self.keep and self.keep > 1:
            d = self.durations + [0.0] * (len(self.durations) % 2)
            self.frames, self.durations = self.frames[::2], [a + b for a, b in zip(d[::2], d[1::2])]
            self.stride *= 2

    def _shrink(self, picture) -> np.ndarray:
        if not isinstance(picture, Image.Image):
            if (picture.shape[1], picture.shape[0]) == self.size:
                return _drop_alpha(picture.copy())
            picture = Image.fromarray(picture)
        if picture.mode.startswith("I"):  # 16-bit grey, which Pillow would clip to white
            picture = Image.fromarray((np.asarray(picture).astype(np.int32) >> 8).clip(0, 255).astype(np.uint8))
        clear = picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info
        picture = picture.convert("RGBA" if clear else "RGB")
        if picture.size != self.size:
            picture = picture.resize(self.size, Image.Resampling.LANCZOS, reducing_gap=3.0)
        return _drop_alpha(np.array(picture))

    def clip(self, source_size, count=None) -> Clip:
        return Clip(self.frames, self.durations, "", source_size, count or self.count or self.seen)


def _drop_alpha(a: np.ndarray) -> np.ndarray:
    return a[..., :3].copy() if a.shape[2] == 4 and a[..., 3].min() == 255 else a


def _delay(ms) -> float:
    return 100.0 if not ms or ms <= 10 else float(ms)


# ---- Pictures, APNG and WebP

def _image(path: Path, spec: ScreenSpec, tick: _Tick) -> Clip:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        Image.init()  # Pillow registers WebP late, and `formats` needs them known
        try:
            im = Image.open(path, formats=_FORMATS)
        except UnidentifiedImageError as e:
            raise MediaError(f"“{path.name}” is damaged or not a picture this app can read.") from e
        with im:
            # MPO is a phone JPEG with a second picture inside, not an animation.
            count = getattr(im, "n_frames", 1) if im.format in ("PNG", "WEBP") else 1
            if im.width * im.height > (MAX_ANIMATED_PIXELS if count > 1 else MAX_STILL_PIXELS) and im.format not in ("JPEG", "MPO"):
                raise _too_big(path)
            if count > 1:
                return _animation(im, count, spec, tick)
            full = im.size
            size = _working_size(*full, spec, detail=4)
            im.draft(None, size)
            tick(0.1)
            keeper = _Keeper(size, spec, 1)
            keeper.add(im, 100.0)
            tick(0.9)
            turned = ImageOps.exif_transpose(_with_exif(keeper.frames[0], im.getexif()))
            if im.getexif().get(0x0112, 1) >= 5:
                full = full[::-1]
            return Clip([np.array(turned)], [100.0], "", full, 1)


def _with_exif(frame: np.ndarray, exif) -> Image.Image:
    im = Image.fromarray(frame)
    im.getexif()[0x0112] = exif.get(0x0112, 1)
    return im


def _animation(im, count: int, spec: ScreenSpec, tick: _Tick) -> Clip:
    first = 1 if getattr(im, "default_image", False) else 0  # an APNG cover picture that is not played
    keeper = _Keeper(_working_size(*im.size, spec), spec, count - first)
    for i in range(first, count):
        tick(i / count)
        try:
            im.seek(i)
            im.load()
            keeper.add(im, _delay(im.info.get("duration")))
        except (OSError, SyntaxError, ValueError, EOFError):
            if not keeper.frames:
                raise
            break  # play what is intact, as browsers do
    return keeper.clip(im.size)


# ---- GIF

# Pillow paints uncovered and disposed areas in the file's background colour. Browsers leave them
# clear, so the frames are put together here and Pillow only unpacks each one.
_GREY_FREE_PALETTE = bytes(range(255, -1, -1)) * 3


def _gif_frames(data: bytes):
    """Yield (x, y, w, h, flags, palette, start, end, disposal, clear index, ms) for each frame."""
    def palette(pos, flags):
        n = 2 << (flags & 7)
        if pos + 3 * n > len(data):
            raise ValueError("palette cut short")
        return np.frombuffer(data, np.uint8, 3 * n, pos).reshape(n, 3), pos + 3 * n

    flags, pos, shared = data[10], 13, None
    if flags & 0x80:
        shared, pos = palette(pos, flags)
    disposal, clear, ms = 0, None, 0
    while pos < len(data) and data[pos] != 0x3B:
        kind = data[pos]
        if kind == 0x21:
            if data[pos + 1] == 0xF9:
                bits, ms, clear = struct.unpack_from("<BHB", data, pos + 3)
                disposal, ms, clear = bits >> 2 & 7, ms * 10, clear if bits & 1 else None
            pos += 2
        elif kind == 0x2C:
            x, y, w, h, flags = struct.unpack_from("<HHHHB", data, pos + 1)
            pos, colours = pos + 10, shared
            if flags & 0x80:
                colours, pos = palette(pos, flags)
            start, pos = pos, pos + 1
        else:
            raise ValueError("unknown block")
        while data[pos]:
            pos += data[pos] + 1
        pos += 1
        if kind == 0x2C:
            if w and h:
                yield x, y, w, h, flags, colours, start, pos, disposal, clear, ms
            disposal, clear, ms = 0, None, 0


def _gif(path: Path, spec: ScreenSpec, tick: _Tick) -> Clip:
    data = path.read_bytes()
    width, height = struct.unpack_from("<HH", data, 6)
    entries = []
    try:
        for entry in _gif_frames(data):
            entries.append(entry)
    except (ValueError, IndexError, struct.error):
        pass  # a file cut short: show the complete frames
    if not entries:
        raise ValueError("no complete frame")
    if not width or not height:
        width, height = entries[0][2:4]
    if max([width * height] + [e[2] * e[3] for e in entries]) > MAX_ANIMATED_PIXELS:
        raise _too_big(path)

    keeper = _Keeper(_working_size(width, height, spec, 2 if len(entries) > 1 else 4), spec, len(entries))
    canvas = np.zeros((height, width), np.uint32)  # one RGBA pixel per number, much faster than four bytes
    view = canvas.view(np.uint8).reshape(height, width, 4)
    for n, (x, y, w, h, flags, colours, start, end, disposal, clear, ms) in enumerate(entries):
        tick(n / len(entries))
        area = canvas[y:y + h, x:x + w]
        before = area.copy() if disposal == 3 else None
        try:
            pixels = _gif_pixels(data[start:end], w, h, flags)[:area.shape[0], :area.shape[1]]
        except (OSError, SyntaxError, ValueError, EOFError):
            if not keeper.frames:
                raise
            break
        table = np.zeros((256, 4), np.uint8)
        if colours is not None:
            table[:len(colours), :3] = colours
        table[:, 3] = 255
        coloured = table.view(np.uint32)[:, 0].take(pixels)
        if clear is None:
            area[:] = coloured
        else:
            np.copyto(area, coloured, where=pixels != clear)
        keeper.add(view, _delay(ms))
        if disposal == 2:
            area[:] = 0
        elif before is not None:
            area[:] = before
    return keeper.clip((width, height))


def _gif_pixels(blocks: bytes, w: int, h: int, flags: int) -> np.ndarray:
    single = (b"GIF89a" + struct.pack("<HHBBB", w, h, 0xF7, 0, 0) + _GREY_FREE_PALETTE
              + b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, flags & 0x40) + blocks + b";")
    with Image.open(io.BytesIO(single), formats=("GIF",)) as im:
        return np.asarray(im)


# ---- Video

def _ratio(text, default=0.0) -> float:
    try:
        a, _, b = str(text).replace(":", "/").partition("/")
        return float(a) / float(b or 1) or default
    except (ValueError, ZeroDivisionError):
        return default


def _probe(ffprobe: str, path: Path, source: list[str]) -> tuple[int, int, float, float]:
    """Displayed width and height, duration in seconds (0 if unknown) and frame rate."""
    damaged = MediaError(f"“{path.name}” is damaged or is not a video this app can read.")
    try:
        run = subprocess.run([ffprobe, "-v", "error", "-select_streams", "V:0", "-show_streams", "-show_format",
                              "-of", "json", *source], capture_output=True, stdin=subprocess.DEVNULL, timeout=20)
        info = json.loads(run.stdout or b"{}")
    except (subprocess.TimeoutExpired, ValueError) as e:
        raise damaged from e
    if run.returncode or not info.get("streams"):
        raise damaged
    s = info["streams"][0]
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    if not w or not h:
        raise damaged
    w = max(1, round(w * _ratio(s.get("sample_aspect_ratio"), 1.0)))
    turn = next((d["rotation"] for d in s.get("side_data_list", []) if "rotation" in d), 0)
    if round(float(turn) / 90) % 2:
        w, h = h, w
    duration = _ratio(s.get("duration")) or _ratio(info.get("format", {}).get("duration"))
    return w, h, max(0.0, duration), _ratio(s.get("avg_frame_rate")) or _ratio(s.get("r_frame_rate"), 25.0)


def _video(path: Path, spec: ScreenSpec, tick: _Tick) -> Clip:
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise MediaError("Videos need ffmpeg, which is not installed. Install the “ffmpeg” package and try again.")
    # Only plain video containers from this one file: a disguised playlist must not reach other files or the network.
    source = ["-protocol_whitelist", "file", "-format_whitelist", _DEMUXERS, "-i", f"file:{path.absolute()}"]
    w, h, duration, rate = _probe(ffprobe, path, source)
    size = _working_size(w, h, spec)

    def decode(keyframes_only):
        keeper = _Keeper(size, spec, None)
        fps = min(rate, 1000 / spec.delay_unit_ms)
        if duration:
            # Slightly under the limit, so that rounding cannot make the keeper halve the frames.
            fps = min(fps, max(1, keeper.keep * 0.96 - 1) / duration)
        command = [ffmpeg, "-v", "error", "-nostdin", *(["-skip_frame", "nokey"] if keyframes_only else []), *source,
                   "-map", "0:V:0", "-vf", f"fps={fps:.6f},scale={size[0]}:{size[1]}", "-f", "rawvideo",
                   "-pix_fmt", "rgb24", "pipe:1"]
        for raw in _read_frames(command, size[0] * size[1] * 3, path, tick):
            keeper.add(np.frombuffer(raw, np.uint8).reshape(size[1], size[0], 3), 1000 / fps)
            tick(keeper.seen / (duration * fps) * 0.99 if duration else None)
        return keeper

    keeper = decode(duration > KEYFRAMES_ONLY_ABOVE)
    if duration > KEYFRAMES_ONLY_ABOVE and all(np.array_equal(f, keeper.frames[0]) for f in keeper.frames):
        keeper = decode(False)  # some recordings have a single keyframe
    if not keeper.frames:
        raise MediaError(f"“{path.name}” is damaged or contains no pictures.")
    return keeper.clip((w, h), round(duration * rate))


def _read_frames(command: list[str], size: int, path: Path, tick: _Tick):
    deadline = time.monotonic() + VIDEO_TIMEOUT
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        fd, buffer = process.stdout.fileno(), bytearray()
        while True:
            tick()
            if time.monotonic() > deadline:
                raise MediaError(f"“{path.name}” took too long to read. Cut out a shorter part and try again.")
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            chunk = os.read(fd, size - len(buffer))
            if not chunk:
                return
            buffer += chunk
            if len(buffer) == size:
                yield bytes(buffer)
                buffer.clear()
    finally:
        process.kill()
        process.stdout.close()
        process.wait()
