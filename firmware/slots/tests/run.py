#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""All tests of the slots, in parallel. Called by `make test`; needs the programs in build/."""
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import clips  # noqa: E402
import f98slot  # noqa: E402
from f98control.media import encode_rgb565  # noqa: E402

BUILD = HERE.parent / "build"
FUZZ_SHARDS, FUZZ_EACH = 16, 40000


def rgb565(frames):
    n, h, w, _ = frames.shape
    return np.frombuffer(encode_rgb565(frames, False), "<u2").reshape(n, h, w)


def flash_image(clip: bytes) -> bytes:
    """A region with the clip in slot 1, for m0sim."""
    size = (2 - (-len(clip) // 4096)) * 4096
    head = struct.pack("<4sIII", b"F98D", 1, size, 0)
    head = (head + struct.pack("<II", 2, len(clip)) + clip[20:24] + clip[60:64]).ljust(144, b"\0")
    return ((head + struct.pack("<I", zlib.crc32(head))).ljust(8192, b"\xff") + clip).ljust(size, b"\xff")


def program(*args):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr.strip()[-1500:] or f"exit code {r.returncode}")
    return r.stdout.strip()


def encoder(folder: Path):
    """The parts of the encoder that the decoder tests cannot see, and the command line."""
    a = np.zeros((4, 6, 10), np.uint16)
    a[2:, :2] = 7
    table = f98slot.frame_table(f98slot.pack(a, [10, 20, 30, 40]))
    assert [ms for _, ms in table[:2]] == [30, 70], "equal frames are joined"
    assert sum(ms for _, ms in table[1:]) == 100, "a round takes as long as before"
    a = np.full((2, 4, 4), 0x8410, np.uint16)
    a[1] += 1
    assert len(f98slot.frame_table(f98slot.pack(a, [10, 10], tolerance=1))) == 1
    assert len(f98slot.frame_table(f98slot.pack(a, [10, 10]))) == 2
    for bad in ((a, [1]), (a, [1, 70000]), (a[:0], [])):
        try:
            f98slot.pack(*bad)
        except ValueError:
            continue
        raise AssertionError("accepted")

    from PIL import Image
    frames = [Image.fromarray(f) for f in clips.cartoon(320, 180, 6)]
    frames[0].save(folder / "in.gif", save_all=True, append_images=frames[1:], duration=80, loop=0)
    frames[0].save(folder / "in.png")
    tool = [sys.executable, HERE.parent / "f98slot.py"]
    text = program(*tool, folder / "in.gif", "-o", folder / "cli_gif.f98a")
    data = (folder / "cli_gif.f98a").read_bytes()
    assert f"{len(data):,} bytes" in text and "one round    0.48 s" in text and "read time" in text, text
    program(*tool, folder / "in.png", "-o", folder / "cli_png.f98a", "--screen", "128x128", "--fit", "fill")
    assert struct.unpack_from("<HHH", (folder / "cli_png.f98a").read_bytes(), 8) == (128, 128, 1)
    r = subprocess.run([*map(str, tool), str(folder / "missing.gif")], capture_output=True, text=True)
    assert r.returncode == 1 and r.stderr.startswith("f98slot: ") and "Traceback" not in r.stderr, r.stderr
    return "ok"


def main() -> int:
    began, failed, cycles = time.time(), 0, {}
    test = BUILD / "test_slots"
    with tempfile.TemporaryDirectory(prefix="f98slots-") as name, ThreadPoolExecutor(os.cpu_count()) as pool:
        folder = Path(name)

        def make(label, frames, tolerance=0):
            data = f98slot.pack(frames, [40 + 10 * (i % 3) for i in range(len(frames))], tolerance)
            (folder / f"{label}.f98a").write_bytes(data)
            shown = f98slot._settle(frames, tolerance)
            keep = [0] + [i for i in range(1, len(shown)) if not np.array_equal(shown[i], shown[i - 1])]
            (folder / f"{label}.raw").write_bytes(shown[keep].astype("<u2").tobytes())
            return label, len(data) / (len(keep) * frames[0].size * 2)

        def play(label):
            return program(test, "play", folder / f"{label}.f98a", folder / f"{label}.raw")

        def chip(label, w=240, h=135):
            image = folder / f"{label}.img"
            image.write_bytes(flash_image((folder / f"{label}.f98a").read_bytes()))
            out = program(BUILD / "m0sim", BUILD / "m0.elf", image, w, h, folder / f"{label}.raw").splitlines()
            rows = np.array([[int(v) for v in line.split()[1:]] for line in out[:-1]])
            cycles[label] = rows, int(out[-1].split()[1])
            return f"{rows[:, 0].mean() / 48000:.1f} ms a frame at 48 MHz"

        full = {k: rgb565(f(240, 135)) for k, f in clips.ALL.items()}
        rng = np.random.default_rng(9)
        sizes = [(1, 1, 3), (1, 2, 2), (2, 1, 2), (240, 1, 2), (3, 7, 5), (239, 2, 3), (240, 3, 4), (5, 320, 2),
                 (128, 128, 3), (17, 33, 9)]
        jobs = [(k, a, 0) for k, a in full.items()] + [("video_t1", full["video"], 1)]
        for w, h, n in sizes:  # few colours, so that every kind of code turns up
            colours = rng.integers(0, 65536, 5).astype(np.uint16)
            a = np.repeat(rng.choice(colours, (n, h, w)), 1, 0)
            a[1:] = np.where(rng.random((n - 1, h, w)) < 0.05, a[1:], a[:1])
            jobs.append((f"{w}x{h}", a, 0))
        for k, (w, h, n) in {"cartoon": (48, 21, 5), "pan": (40, 9, 3), "pixel_art": (60, 60, 6), "noise": (17, 5, 2),
                             "video": (48, 21, 4), "photo": (16, 16, 1), "gif": (64, 20, 3)}.items():
            jobs.append((f"small_{k}", rgb565(clips.ALL[k](w, h, n)), 0))
        ratios = dict(pool.map(lambda j: make(*j), jobs))
        small = [folder / f"{label}.f98a" for label in ratios if label not in full and label != "video_t1"]

        tests = {f"play {label}": (play, label) for label in ratios}
        tests |= {f"chip {label}": (chip, label) for label in [*full, "video_t1"]}
        tests |= {f"fuzz {i}": (program, test, "fuzz", i, FUZZ_EACH, *small) for i in range(1, FUZZ_SHARDS + 1)}
        tests |= {f"fuzz large {i}": (program, test, "fuzz", 100 + i, 1500, *(folder / f"{k}.f98a" for k in full))
                  for i in range(4)}
        tests |= {f"dirfuzz {i}": (program, test, "dirfuzz", i, 3000, folder / "small_video.f98a") for i in range(4)}
        tests |= {f"prefix {k}": (program, test, "prefix", folder / f"small_{k}.f98a") for k in ("cartoon", "pixel_art", "video")}
        tests |= {f"power {i}": (program, test, "power", i, folder / "small_cartoon.f98a", folder / "small_video.f98a")
                  for i in range(8)}
        tests |= {"timing": (program, test, "timing"), "slots": (program, test, "slots"), "encoder": (encoder, folder)}
        running = {k: pool.submit(*v) for k, v in tests.items()}
        for k, f in running.items():
            try:
                print(f"{k:18} {f.result()}")
            except Exception as e:  # noqa: BLE001 - report it and go on
                failed += 1
                print(f"{k:18} FAILED: {e}")

    print("\nclip       of plain  bytes/frame  pixels/frame  unpacking at 48 MHz: mean, worst   stack")
    for k, (rows, stack) in cycles.items():
        print(f"{k:10} {ratios[k]:7.0%} {rows[:, 1].mean():12.0f} {rows[:, 3].mean():13.0f} "
              f"{rows[:, 0].mean() / 48000:22.1f} {rows[:, 0].max() / 48000:6.1f} ms {stack:7}")
    print(f"\n{len(tests) - failed} of {len(tests)} tests passed in {time.time() - began:.0f} s")
    return failed != 0


if __name__ == "__main__":
    sys.exit(main())
