#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn a GIF, picture or video into a slot file (F98A, described in f98a.h) for F98 OS.

    python3 firmware/slots/f98slot.py cat.gif -o slots/slot1.f98a
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

STRIP_ROWS = 2
HEADER = 64
WINDOW = 256        # how far back a copy reaches
MIN_SKIP = 10       # leaving fewer pixels out takes longer than sending them
SKIP_COST = 2       # bytes; each gap means another command to the screen
MAX_DELAY = 65535
UNIT = 64           # costs are counted in 1/64 byte
NEVER = 1 << 28
CODE_COST = UNIT    # counted extra for each code: 1-2% larger files that unpack about 10% faster
LIT, DIFF, STEP, COPY, SKIP = range(5)

# Differences that fit in one byte: G -8..7, red and blue each G // 2 - 2..+1.
_DIFF = np.full(65536, -1, np.int16)
for _g in range(-8, 8):
    for _r in range(4):
        for _b in range(4):
            _DIFF[(_g * 32 + ((_g >> 1) + _r - 2) * 2048 + (_g >> 1) + _b - 2) & 65535] = (_g + 8) << 4 | _r << 2 | _b


def _strips(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """N x H x W to one row per strip, and the length of each; a short last strip is padded."""
    n, h, w = frames.shape
    count = -(-h // STRIP_ROWS)
    full = np.zeros((n, count * STRIP_ROWS, w), np.uint16)
    full[:, :h] = frames
    lengths = np.full(count, STRIP_ROWS * w)
    lengths[-1] = (h - (count - 1) * STRIP_ROWS) * w
    return full.reshape(n * count, STRIP_ROWS * w), np.tile(lengths, n)


def _same_runs(same: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each pixel the unchanged pixels from here on, and whether it is in a long unchanged run."""
    s, t = same.shape
    ahead, long = np.zeros((s, t + 1), np.int32), np.zeros((s, t), bool)
    for i in range(t - 1, -1, -1):
        ahead[:, i] = (ahead[:, i + 1] + 1) * same[:, i]
    for i in range(t):
        long[:, i] = same[:, i] & ((ahead[:, i] >= MIN_SKIP) | (long[:, i - 1] if i else False))
    return ahead, long


def _steps(cur: np.ndarray) -> np.ndarray:
    before = np.zeros_like(cur)
    before[:, 1:] = cur[:, :-1]
    return cur - before  # modulo 65536


def _pack_strips(cur, length, same, table) -> list[bytes]:
    """The shortest codes for each strip, found from the end backwards for all strips at once."""
    s, t = cur.shape
    rows = np.arange(s)
    inside = np.arange(t) < length[:, None]
    same = same & inside
    ahead, long = _same_runs(same)
    steps = _steps(cur)
    known = np.ones((s, t), bool)  # the pixel before is certain to be in the strip buffer
    known[:, 1:] = ~long[:, :-1]
    nibble = np.full(65536, -1, np.int16)
    nibble[table[::-1]] = np.arange(15, -1, -1)
    ok8, ok4 = known & (_DIFF[steps] >= 0), known & (nibble[steps] >= 0)

    # Pixels as wide numbers, so that padding and pixels that may be left out never match.
    source = np.full((s, WINDOW + t), -1, np.int32)
    source[:, WINDOW:] = np.where(long, -1, cur.astype(np.int32))
    wide = np.where(inside, cur.astype(np.int32), -2)

    match = np.zeros((s, WINDOW), np.uint16)
    cost = np.zeros((s, t + 1), np.int32)
    lit = np.full(s, NEVER, np.int32)
    diff, low, high = lit.copy(), lit.copy(), lit.copy()
    kind, size, back = (np.zeros((s, t), np.int16) for _ in range(3))
    stop = np.zeros((4, s, t), bool)  # end the run of LIT, DIFF, low or high half after this pixel
    for i in range(t - 1, -1, -1):
        rest, on = cost[:, i + 1], inside[:, i]
        stop[0, :, i], stop[1, :, i], stop[2, :, i], stop[3, :, i] = rest <= lit, rest <= diff, rest <= high, rest <= low
        lit = np.where(on, 2 * UNIT + 1 + np.minimum(lit, rest), NEVER)
        diff = np.where(ok8[:, i] & on, UNIT + 1 + np.minimum(diff, rest), NEVER)
        low, high = (np.where(ok4[:, i] & on, UNIT + 1 + np.minimum(high, rest), NEVER),
                     np.where(ok4[:, i] & on, 1 + np.minimum(low, rest), NEVER))

        match += 1
        match *= source[:, i:i + WINDOW] == wide[:, i, None]
        at = match.argmax(1)
        run = np.minimum(match[rows, at], 288).astype(np.int32)
        copy = np.where(run > 1, 2 * UNIT + UNIT * (run > 32) + cost[rows, i + run], NEVER)
        gap = np.minimum(ahead[:, i], 287)
        last = ahead[:, i] >= length - i
        skip = np.where(gap >= MIN_SKIP, (1 + SKIP_COST) * UNIT + UNIT * (gap > 31) + cost[rows, i + gap], NEVER)
        skip = np.where(last & on, 0, skip)

        options = np.stack([UNIT + lit, UNIT + diff, UNIT + low, copy, skip]) + CODE_COST
        best = options.argmin(0)
        kind[:, i], back[:, i] = best, WINDOW - at
        size[:, i] = np.where(best == COPY, run, np.where(last, 0, gap))
        cost[:, i] = np.where(on, options[best, rows], 0)

    return [_emit(cur[k], int(length[k]), steps[k], nibble, kind[k].tolist(), size[k].tolist(), back[k].tolist(),
                  stop[:, k].tolist()) for k in range(s)]


def _emit(px, length, steps, nibble, kind, size, back, stop) -> bytes:
    out, i = bytearray(), 0
    while i < length:
        what, n = kind[i], size[i]
        if what == SKIP:
            if not n:
                break  # nothing more changes in this strip
            out += bytes([0xE0 | n - 1]) if n < 32 else bytes([0xFF, n - 32])
            i += n
        elif what == COPY:
            out += bytes([0xC0 | n - 2, back[i] - 1]) if n < 33 else bytes([0xDF, back[i] - 1, n - 33])
            i += n
        else:
            end = i
            if what == STEP:
                while not stop[2 + (end - i) % 2][end]:
                    end += 1
            else:
                while not stop[what][end]:
                    end += 1
            end += 1
            for a in range(i, end, 64):
                b = min(end, a + 64)
                out.append(what << 6 | b - a - 1)
                if what == LIT:
                    out += px[a:b].astype("<u2").tobytes()
                elif what == DIFF:
                    out += _DIFF[steps[a:b]].astype(np.uint8).tobytes()
                else:
                    codes = np.zeros((b - a + 1) // 2 * 2, np.uint8)
                    codes[:b - a] = nibble[steps[a:b]]
                    out += (codes[::2] | codes[1::2] << 4).tobytes()
            i = end
    return bytes(out)


def _join(strips: list[bytes]) -> bytes:
    return b"".join(struct.pack("<H", len(s)) + s for s in strips)


def _settle(frames: np.ndarray, tolerance: int) -> np.ndarray:
    """Keep what is on the screen where a new frame differs by no more than `tolerance` levels of 31."""
    out = frames.copy()
    if tolerance > 0:
        def split(a):
            a = a.astype(np.int32)
            return a >> 11, (a >> 5 & 63) / 2, a & 31
        for n in range(1, len(out)):
            near = np.all([abs(x - y) <= tolerance for x, y in zip(split(out[n]), split(out[n - 1]))], axis=0)
            out[n] = np.where(near, out[n - 1], out[n])
    return out


def pack(frames: np.ndarray, delays: list[int], tolerance: int = 0, progress=None) -> bytes:
    """A slot file from N x H x W RGB565 numbers and the time each frame is shown in ms."""
    frames = np.asarray(frames, np.uint16)
    if frames.ndim != 3 or not len(frames) or len(frames) != len(delays):
        raise ValueError("Frames and delays do not fit together")
    frames = _settle(frames, tolerance)
    keep, times = [0], [max(1, delays[0])]
    for n in range(1, len(frames)):  # a frame that changes nothing only lengthens the one before
        if np.array_equal(frames[n], frames[keep[-1]]) and times[-1] + delays[n] <= MAX_DELAY:
            times[-1] += delays[n]
        else:
            keep.append(n)
            times.append(max(1, delays[n]))
    frames, count, (_, h, w) = frames[keep], len(keep), frames.shape
    if max(times) > MAX_DELAY or count > 65534:
        raise ValueError("Too many frames, or a frame is shown for too long")

    # One more frame leads from the last back to the first, so that only the first start draws everything.
    order = np.append(np.arange(count), 0) if count > 1 else np.arange(count)
    before = np.roll(order, 1) if count > 1 else order
    changed = np.ones((len(order), h, w), bool)
    changed[1:] = frames[order[1:]] != frames[order[:-1]]

    cur, length = _strips(frames)
    counts = np.bincount(_steps(cur)[(np.arange(cur.shape[1]) < length[:, None])
                                     & _strips(changed[:count])[0].astype(bool)], minlength=65536)
    table = np.argsort(-counts, kind="stable")[:16].astype(np.uint16)

    blocks, per_frame, chunk = [], -(-h // STRIP_ROWS), 8
    for a in range(0, len(order), chunk):
        part = order[a:a + chunk]
        cur, length = _strips(frames[part])
        strips = _pack_strips(cur, length, ~_strips(changed[a:a + chunk])[0].astype(bool), table)
        blocks += [_join(strips[k:k + per_frame]) for k in range(0, len(strips), per_frame)]
        if progress:
            progress(min(1, (a + chunk) / len(order)))
    loop_to = 0
    if count > 1:
        if changed[-1].mean() <= 0.5 and len(blocks[-1]) <= len(blocks[0]):
            loop_to = 1
            times.append(times[0])
        else:
            blocks.pop()

    at, index = HEADER + 8 * (len(blocks) + 1), b""
    for block, ms in zip(blocks, times):
        index += struct.pack("<IHH", at, ms, 0)
        at += len(block)
    index += struct.pack("<IHH", at, 0, 0)
    body = index + b"".join(blocks)
    head = struct.pack("<4sBBHHHHHII16HI", b"F98A", 1, STRIP_ROWS, 0, w, h, len(blocks), loop_to, at,
                       zlib.crc32(body), *table.tolist(), 0)
    return head + struct.pack("<I", zlib.crc32(head)) + body


def frame_table(data: bytes) -> list[tuple[int, int]]:
    """(bytes, delay in ms) of each stored frame."""
    count = struct.unpack_from("<H", data, 12)[0]
    index = [struct.unpack_from("<IH", data, HEADER + 8 * n) for n in range(count + 1)]
    return [(b[0] - a[0], a[1]) for a, b in zip(index, index[1:])]


def read_ms(size: int, mhz: float) -> float:
    """Time to read a frame: the data, and about 5 bytes of command for every 190 bytes."""
    return (size + 5 * (size / 190 + 2)) * 8 / (mhz * 1000)


def unpack_ms(size: int) -> float:
    """Rough upper estimate for the chip at 48 MHz, from tests/m0sim.c."""
    return 1 + min(30, size / 1000)


def report(data: bytes, mhz: float) -> str:
    table, w, h = frame_table(data), *struct.unpack_from("<HH", data, 8)
    loop_to, times = struct.unpack_from("<H", data, 14)[0], [read_ms(n, mhz) for n, _ in table]
    worst = max(range(len(table)), key=times.__getitem__)
    lines = [f"size         {len(data):,} bytes, {-(-len(data) // 4096)} sectors of 4096; "
             f"{len(data) / (len(table) * w * h * 2):.0%} of the plain pixels",
             f"frames       {len(table)}" + (" (the last one leads back to the first)" if loop_to else "")]
    if len(table) > 1:
        lines.append(f"one round    {sum(ms for _, ms in table[loop_to:]) / 1000:.2f} s")
    lines.append(f"read time    {sum(times) / len(times):.1f} ms a frame, at most {times[worst]:.1f} ms (frame {worst}), "
                 f"with the flash at {mhz:g} MHz")
    late = sum(t + unpack_ms(n) > ms for t, (n, ms) in zip(times, table)) if len(table) > 1 else 0
    if late:
        lines.append(f"warning      {late} frames take longer to read and unpack than they are shown, even without sending "
                     "them to the screen: this will play too slowly. Try --tolerance 1, or fewer frames with --max-frames")
    return "\n".join(lines)


def _media():
    try:
        from f98control import media
    except ImportError:
        sys.path.append(str(Path(__file__).resolve().parents[2]))
        from f98control import media
    return media


def convert(path, width=240, height=135, max_frames=300, tolerance=0, progress=None, **edit) -> bytes:
    media = _media()
    spec = media.ScreenSpec(width, height, max_frames, 1, MAX_DELAY, False)
    frames, delays = media.render(media.load(path, spec), media.Edit(**edit), spec)
    px = np.frombuffer(media.encode_rgb565(frames, False), "<u2").reshape(len(delays), height, width)
    return pack(px, [round(d) for d in delays], tolerance, progress)


def _screen(text: str) -> tuple[int, int]:
    w, h = (int(v) for v in text.split("x"))
    if not (1 <= w <= 320 and 1 <= h <= 320):
        raise ValueError
    return w, h


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="f98slot.py", description="Turn a GIF, picture or video into a slot file for F98 OS.")
    p.add_argument("input", type=Path)
    p.add_argument("-o", "--output", type=Path, help="default: the input's name with .f98a, in the current folder")
    p.add_argument("--screen", type=_screen, default=(240, 135), metavar="WxH", help="default 240x135")
    p.add_argument("--fit", default="fit", choices=("fit", "fill", "stretch"))
    p.add_argument("--rotate", type=int, default=0, choices=(0, 90, 180, 270))
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--max-frames", type=int, default=300, metavar="N", help="default 300")
    p.add_argument("--dither", action="store_true", help="smoother gradients, larger file")
    p.add_argument("--tolerance", type=int, default=0, choices=range(9), metavar="0-8",
                   help="ignore changes this small between frames; 1 or 2 makes videos much smaller")
    p.add_argument("--flash-mhz", type=float, default=12, metavar="MHZ", help="for the read time; default 12")
    a = p.parse_args(argv)
    if a.max_frames < 1 or a.flash_mhz <= 0:
        p.error("--max-frames and --flash-mhz must be positive")
    show = (lambda f: print(f"\rpacking {f:4.0%}", end="\n" if f == 1 else "", file=sys.stderr)) if sys.stderr.isatty() else None
    output = a.output or Path(a.input.stem + ".f98a")
    try:
        data = convert(a.input, *a.screen, a.max_frames, a.tolerance, show,
                       fit=a.fit, rotate=a.rotate, speed=a.speed, dither=a.dither)
        output.write_bytes(data)
    except (_media().MediaError, OSError, ValueError) as e:
        print(f"f98slot: {e}", file=sys.stderr)
        return 1
    print(output)
    print(report(data, a.flash_mhz))
    return 0


if __name__ == "__main__":
    sys.exit(main())
