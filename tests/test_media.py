import io
import json
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from f98control.media import (Cancelled, Clip, Edit, MediaError, ScreenSpec, TextOverlay, builtin, decode_rgb565,
                              encode_rgb565, load, loader, render, render_frame)

SQUARE = ScreenSpec(128, 128, 140, 10, 255, True)
WIDE = ScreenSpec(240, 135, 60, 2, 255, False)
RED, GREEN, BLUE, CLEAR = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (0, 0, 0, 0)
PALETTE = [(9, 9, 9), RED[:3], GREEN[:3], BLUE[:3]]
HAVE_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def make_gif(w, h, frames):
    """frames: (x, y, w, h, colour index, disposal, transparent index or None, delay in 1/100 s)"""
    out = b"GIF89a" + struct.pack("<HHBBB", w, h, 0xF6, 0, 0) + bytes(c for p in PALETTE for c in p) + bytes(3 * 124)
    for x, y, fw, fh, value, disposal, clear, delay in frames:
        out += b"\x21\xf9\x04" + struct.pack("<BHB", disposal << 2 | (clear is not None), delay, clear or 0) + b"\0"
        out += b"\x2c" + struct.pack("<HHHHB", x, y, fw, fh, 0) + b"\x07"
        px = np.broadcast_to(np.uint8(value), (fh, fw)).tobytes()
        # Frequent clear codes keep every code 8 bits wide, so no real compressor is needed.
        codes = b"".join(b"\x80" + px[i:i + 100] for i in range(0, len(px), 100)) + b"\x81"
        out += b"".join(bytes([len(codes[i:i + 255])]) + codes[i:i + 255] for i in range(0, len(codes), 255)) + b"\0"
    return out + b";"


def rgba(frame, y, x):
    p = tuple(int(v) for v in frame[y, x])
    return p if len(p) == 4 else (*p, 255)


def solid(*colours, ms=100.0, size=(8, 8)):
    return Clip([np.full((size[1], size[0], 3), c, np.uint8) for c in colours], [ms] * len(colours))


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def write(self, name, data):
        (self.dir / name).write_bytes(data)
        return self.dir / name

    def assertFails(self, path, words, spec=SQUARE):
        with self.assertRaisesRegex(MediaError, words):
            load(path, spec)


class GifTest(Files):
    def corners(self, frames):
        clip = load(self.write("a.gif", make_gif(4, 4, frames)), SQUARE)
        return clip, [[rgba(f, *at) for at in ((0, 0), (1, 3), (3, 3))] for f in clip.frames]

    def test_partial_frames_and_delays(self):
        clip, seen = self.corners([(0, 0, 2, 2, 1, 1, None, 0), (2, 2, 2, 2, 2, 1, None, 1), (0, 0, 2, 2, 5, 1, 5, 7)])
        self.assertEqual(seen, [[RED, CLEAR, CLEAR], [RED, CLEAR, GREEN], [RED, CLEAR, GREEN]])
        self.assertEqual(clip.durations, [100, 100, 70])

    def test_dispose_to_clear(self):
        _, seen = self.corners([(0, 0, 4, 4, 1, 2, None, 5), (2, 2, 2, 2, 2, 0, None, 5)])
        self.assertEqual(seen, [[RED, RED, RED], [CLEAR, CLEAR, GREEN]])

    def test_dispose_to_previous(self):
        _, seen = self.corners([(0, 0, 4, 4, 1, 1, None, 5), (2, 2, 2, 2, 2, 3, None, 5), (0, 0, 2, 2, 3, 1, None, 5)])
        self.assertEqual(seen, [[RED, RED, RED], [RED, RED, GREEN], [BLUE, RED, RED]])

    def test_frame_reaching_outside_the_canvas(self):
        _, seen = self.corners([(2, 2, 9, 9, 1, 1, None, 5)])
        self.assertEqual(seen, [[CLEAR, CLEAR, RED]])

    def test_pillow_written_file_matches(self):
        rng = np.random.default_rng(1)
        source = [Image.fromarray(rng.integers(0, 2, (40, 60, 3), np.uint8) * 255) for _ in range(5)]
        source[0].save(self.dir / "p.gif", save_all=True, append_images=source[1:], duration=[20, 30, 40, 50, 60])
        clip = load(self.dir / "p.gif", WIDE)
        self.assertEqual(clip.durations, [20, 30, 40, 50, 60])
        for want, got in zip(source, clip.frames):
            np.testing.assert_array_equal(np.asarray(want), got[..., :3])

    def test_transparent_parts_show_the_background(self):
        clip, _ = self.corners([(0, 0, 2, 2, 1, 1, None, 5)])
        frame = render(clip, Edit(background="#102030"), SQUARE).frames[0]
        self.assertEqual(tuple(frame[-1, -1]), (0x10, 0x20, 0x30))
        self.assertEqual(tuple(frame[0, 0]), RED[:3])

    def test_long_gif_keeps_an_even_sample_and_the_time(self):
        n = 2000
        path = self.write("long.gif", make_gif(16, 16, [(0, 0, 16, 16, i % 4, 1, None, 3) for i in range(n)]))
        clip = load(path, SQUARE)
        self.assertEqual((len(clip.frames), clip.source_frames), (4 * SQUARE.max_frames, n))
        self.assertAlmostEqual(clip.total_ms, n * 30)
        self.assertLessEqual(max(clip.durations) - min(clip.durations), 30)
        out = render(clip, Edit(), SQUARE)
        self.assertEqual(len(out), 140)
        self.assertAlmostEqual(out.total_ms, n * 30, delta=5)

    def test_large_frames_are_scaled_down(self):
        path = self.write("big.gif", make_gif(1200, 900, [(0, 0, 1200, 900, i, 1, None, 5) for i in range(3)]))
        clip = load(path, SQUARE)
        self.assertEqual(clip.source_size, (1200, 900))
        self.assertLessEqual(max(clip.frames[0].shape), 400)

    def test_cut_short(self):
        data = make_gif(16, 16, [(0, 0, 16, 16, i % 4, 1, None, 3) for i in range(6)])
        self.assertEqual(len(load(self.write("cut.gif", data[:-150]), SQUARE).frames), 5)
        self.assertFails(self.write("stub.gif", data[:420]), "damaged")
        self.assertFails(self.write("tiny.gif", b"GIF89a"), "damaged")

    def test_oversized(self):
        self.assertFails(self.write("o.gif", make_gif(60000, 60000, [(0, 0, 4, 4, 1, 1, None, 5)])), "too large")


class ImageTest(Files):
    def test_apng_and_webp(self):
        frames = [Image.new("RGBA", (30, 20), c) for c in (RED, GREEN, (0, 0, 255, 128))]
        for name in ("a.png", "a.webp"):
            frames[0].save(self.dir / name, save_all=True, append_images=frames[1:], duration=[50, 5, 200],
                           **({"lossless": True} if name.endswith("webp") else {"blend": 0}))
            clip = load(self.dir / name, SQUARE)
            self.assertEqual([round(d) for d in clip.durations], [50, 100, 200], name)
            self.assertEqual([rgba(f, 9, 9) for f in clip.frames], [RED, GREEN, (0, 0, 255, 128)], name)

    def test_apng_cover_picture_is_not_played(self):
        cover, *rest = (Image.new("RGB", (9, 9), c[:3]) for c in (BLUE, RED, GREEN))
        cover.save(self.dir / "c.png", save_all=True, append_images=rest, default_image=True, duration=50)
        self.assertEqual([rgba(f, 0, 0) for f in load(self.dir / "c.png", SQUARE).frames], [RED, GREEN])

    def test_exif_rotation(self):
        im = Image.new("RGB", (400, 200), "red")
        im.paste("blue", (0, 0, 200, 200))
        im.getexif()[0x0112] = 6  # turn clockwise to view: the left half ends up on top
        im.save(self.dir / "r.jpg", exif=im.getexif())
        clip = load(self.dir / "r.jpg", SQUARE)
        h, w = clip.frames[0].shape[:2]
        self.assertEqual((h, w, clip.source_size), (400, 200, (200, 400)))
        self.assertGreater(clip.frames[0][20, 100, 2], 200)
        self.assertGreater(clip.frames[0][380, 100, 0], 200)

    def test_still_formats(self):
        for name, mode in (("a.bmp", "RGB"), ("b.png", "LA"), ("c.png", "P"), ("d.png", "1"), ("e.jpg", "CMYK"), ("f.webp", "RGB")):
            Image.new(mode, (50, 30)).save(self.dir / name)
            self.assertEqual(render(load(self.dir / name, WIDE), Edit(), WIDE).frames.shape, (1, 135, 240, 3), name)

    def test_phone_photo_with_a_second_picture_is_a_still(self):
        Image.new("RGB", (60, 40), "red").save(self.dir / "m.jpg", "MPO", save_all=True, append_images=[Image.new("RGB", (60, 40))])
        clip = load(self.dir / "m.jpg", SQUARE)
        self.assertEqual((len(clip.frames), clip.source_size), (1, (60, 40)))

    def test_16_bit_png(self):
        Image.fromarray(np.full((8, 8), 0x8000, np.uint16)).save(self.dir / "g.png")
        self.assertEqual(rgba(load(self.dir / "g.png", SQUARE).frames[0], 0, 0), (128, 128, 128, 255))

    def test_large_photo_is_scaled_down(self):
        Image.new("RGB", (6000, 4000), "teal").save(self.dir / "p.jpg")
        clip = load(self.dir / "p.jpg", SQUARE)
        self.assertEqual(clip.source_size, (6000, 4000))
        self.assertLess(max(clip.frames[0].shape), 1000)

    def test_bad_files(self):
        self.assertFails(self.dir / "none.gif", "could not be found")
        self.assertFails(self.dir, "not a file")
        self.assertFails(self.write("empty.png", b""), "empty")
        self.assertFails(self.write("junk.png", b"nonsense" * 50), "damaged")
        self.assertFails(self.write("notes.txt", b"hello there, this is text"), "not a supported type")
        good = io.BytesIO()
        Image.fromarray(np.random.default_rng(0).integers(0, 255, (90, 90, 3), np.uint8)).save(good, "PNG")
        self.assertFails(self.write("half.png", good.getvalue()[:9000]), "damaged")
        header = struct.pack(">II5B", 50000, 50000, 8, 2, 0, 0, 0)
        import zlib
        self.assertFails(self.write("bomb.png", good.getvalue()[:12] + b"IHDR" + header + struct.pack(">I", zlib.crc32(b"IHDR" + header))
                                    + good.getvalue()[33:]), "too large")
        with mock.patch.object(loader, "MAX_IMAGE_BYTES", 10):
            self.assertFails(self.write("fat.png", good.getvalue()), "too large")

    def test_progress_and_cancel(self):
        path = self.write("a.gif", make_gif(4, 4, [(0, 0, 4, 4, i % 4, 1, None, 5) for i in range(20)]))
        seen = []
        load(path, SQUARE, progress=seen.append)
        self.assertEqual((seen, seen[-1]), (sorted(seen), 1))
        with self.assertRaises(Cancelled):
            load(path, SQUARE, cancelled=lambda: True)
        with self.assertRaises(Cancelled):
            render(solid(RED[:3]), Edit(), SQUARE, cancelled=lambda: True)


class VideoTest(Files):
    def make(self, name, *args, source="testsrc=size=320x180:rate=25:duration=2"):
        if not HAVE_FFMPEG:
            self.skipTest("ffmpeg is not installed")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, *args, str(self.dir / name)],
                       check=True, stdin=subprocess.DEVNULL)
        return self.dir / name

    def test_containers(self):
        for name in ("a.mp4", "a.mkv", "a.mov", "a.webm", "-odd name 'x'.mp4"):
            path = self.make("made" + Path(name).suffix, "-pix_fmt", "yuv420p").rename(self.dir / name)
            clip = load(path, SQUARE)
            self.assertEqual(clip.source_size, (320, 180), name)
            self.assertAlmostEqual(clip.total_ms, 2000, delta=80, msg=name)
            self.assertAlmostEqual(len(clip.frames), 50, delta=2, msg=name)
            self.assertFalse(np.array_equal(clip.frames[0], clip.frames[-1]))

    def test_colour_and_rotation(self):
        flat = self.make("c.mp4", "-pix_fmt", "yuv420p", source="color=red:size=320x180:rate=10:duration=1")
        subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", flat, "-c", "copy", self.dir / "r.mp4"], check=True)
        clip = load(self.dir / "r.mp4", SQUARE)
        self.assertEqual(clip.source_size, (180, 320))
        self.assertGreater(clip.frames[0].shape[0], clip.frames[0].shape[1])
        self.assertGreater(clip.frames[0][50, 50, 0], 240)

    def test_long_video_is_sampled_evenly(self):
        spec = ScreenSpec(64, 32, 20, 10, 60000, False)
        path = self.make("l.mp4", "-pix_fmt", "yuv420p", source="testsrc=size=64x48:rate=10:duration=300")
        clip = load(path, spec)
        self.assertTrue(60 <= len(clip.frames) <= 80, len(clip.frames))
        self.assertAlmostEqual(clip.total_ms, 300_000, delta=6000)
        self.assertAlmostEqual(render(clip, Edit(), spec).total_ms, clip.total_ms, delta=10)
        with mock.patch.object(loader, "KEYFRAMES_ONLY_ABOVE", 100):
            self.assertAlmostEqual(load(path, spec).total_ms, 300_000, delta=30_000)

    def test_unknown_length_stays_bounded(self):
        path = self.make("u.mp4", "-pix_fmt", "yuv420p", source="testsrc=size=64x48:rate=25:duration=30")
        with mock.patch.object(loader, "_probe", return_value=(64, 48, 0.0, 25.0)):
            clip = load(path, ScreenSpec(64, 64, 10, 10, 255, True))
        self.assertTrue(32 <= len(clip.frames) <= 64, len(clip.frames))
        self.assertAlmostEqual(clip.total_ms, 30_000, delta=50)

    def test_failures(self):
        path = self.make("a.mp4", "-pix_fmt", "yuv420p")
        with mock.patch.object(loader.shutil, "which", return_value=None):
            self.assertFails(path, "need ffmpeg")
        with mock.patch.object(loader, "VIDEO_TIMEOUT", -1):
            self.assertFails(path, "too long")
        with self.assertRaises(Cancelled):
            load(path, SQUARE, cancelled=lambda: True)
        self.assertFails(self.write("bad.mp4", b"\0\0\0\x20ftypisom" + b"junk" * 500), "damaged")
        self.assertFails(self.write("bad.webm", b"nothing" * 99), "damaged")
        self.assertFails(self.write("list.mp4", f"ffconcat version 1.0\nfile '{path}'\n".encode()), "damaged")
        self.assertFails(self.make("sound.mp4", source="sine=duration=1"), "damaged")


class TimingTest(unittest.TestCase):
    def test_delays_do_not_drift(self):
        for ms, speed in ((33.333, 1), (41.7, 1.37), (16.6, 0.9)):
            clip = solid(*[(i, i, i) for i in range(120)], ms=ms)
            out = render(clip, Edit(speed=speed), SQUARE)
            self.assertEqual(len(out), 120)
            running = np.cumsum(out.durations) - np.cumsum([ms / speed] * 120)
            self.assertLessEqual(np.abs(running).max(), 5.001)

    def test_frames_shorter_than_one_unit_are_dropped_not_stretched(self):
        out = render(solid(*[(i, i, i) for i in range(100)], ms=20), Edit(speed=10), SQUARE)
        self.assertEqual((len(out), out.total_ms, set(out.delays)), (20, 200, {1}))

    def test_limits(self):
        clip = solid(*[(i % 256, i // 256, 0) for i in range(500)], ms=50)
        out = render(clip, Edit(), SQUARE)
        self.assertEqual((len(out), out.total_ms), (140, 25_000))
        out = render(clip, Edit(max_frames=7), SQUARE)
        self.assertEqual((len(out), out.total_ms), (7, 7 * 2550))  # longer than the device can hold
        self.assertEqual(render(solid(RED[:3], ms=9999), Edit(), SQUARE).delays, [255])
        self.assertEqual(render(solid(RED[:3], ms=1), Edit(), SQUARE).delays, [1])

    def test_long_holds_are_split_to_keep_the_time(self):
        clip = solid(RED[:3], BLUE[:3])
        clip.durations = [6000, 100]
        out = render(clip, Edit(), SQUARE)
        self.assertEqual(out.delays, [255, 255, 90, 10])
        clip = solid(*[(i, 0, 0) for i in range(200)], ms=20)
        clip.durations[70] = 6000
        out = render(clip, Edit(), SQUARE)
        self.assertLessEqual(len(out), 140)
        self.assertEqual(out.total_ms, clip.total_ms)
        self.assertEqual(int(out.frames[int(np.argmax(out.delays)), 0, 0, 0]), 70)

    def test_trim_reverse_ping_pong(self):
        clip = solid(*[(i * 10, 0, 0) for i in range(5)])
        order = lambda **edit: [int(f[0, 0, 0]) // 10 for f in render(clip, Edit(**edit), SQUARE).frames]
        self.assertEqual(order(reverse=True), [4, 3, 2, 1, 0])
        self.assertEqual(order(ping_pong=True), [0, 1, 2, 3, 4, 3, 2, 1])
        self.assertEqual(order(trim_start_ms=100, trim_end_ms=300), [1, 2])
        self.assertEqual(render(clip, Edit(trim_start_ms=150, trim_end_ms=320), SQUARE).durations, [50, 100, 20])
        self.assertEqual(order(trim_start_ms=300, trim_end_ms=100), [3])
        self.assertEqual(order(trim_start_ms=9999), [4])


class PictureTest(unittest.TestCase):
    def setUp(self):
        a = np.zeros((20, 40, 3), np.uint8)  # wide picture: red left half, blue right half, green top edge
        a[:, :20], a[:, 20:], a[:5] = RED[:3], BLUE[:3], GREEN[:3]
        self.clip = Clip([a], [100.0])

    def at(self, x, y, spec=SQUARE, **edit):
        out = render_frame(self.clip, Edit(**edit), spec)
        self.assertEqual(out.shape, (spec.height, spec.width, 3))
        p = out[min(spec.height - 1, int(y * spec.height)), min(spec.width - 1, int(x * spec.width))]
        return "".join(n for n, v in zip("rgb", p) if v > 128)

    def test_fit_modes(self):
        for spec in (SQUARE, WIDE, ScreenSpec(50, 160, 10, 10, 100, True)):
            self.assertEqual(self.at(0.25, 0.55, spec, fit="stretch"), "r")
            self.assertEqual(self.at(0.75, 1, spec, fit="fill"), "b")
        self.assertEqual(self.at(0.5, 0.1, background="#ff00ff"), "rb")
        self.assertEqual(self.at(0.25, 0.6, fit="fill", pan_x=-1), "r")
        self.assertEqual(self.at(0.9, 0.6, fit="fill", pan_x=-1), "r")
        self.assertEqual(self.at(0.1, 0.6, fit="fill", pan_x=1), "b")
        self.assertEqual(self.at(0.5, 0.01, pan_y=-1), "g")
        self.assertEqual(self.at(0.1, 0.5, zoom=0.5), "")
        self.assertEqual(self.at(0.1, 0.9, zoom=4), "r")

    def test_rotate_and_flip(self):
        self.assertEqual(self.at(0.99, 0.5, fit="stretch", rotate=90), "g")
        self.assertEqual(self.at(0.5, 0.25, fit="stretch", rotate=90), "r")
        self.assertEqual(self.at(0.5, 0.99, fit="stretch", rotate=180), "g")
        self.assertEqual(self.at(0, 0.5, fit="stretch", rotate=-90), "g")
        self.assertEqual(self.at(0.25, 0.6, fit="stretch", flip_h=True), "b")
        self.assertEqual(self.at(0.5, 0.99, fit="stretch", flip_v=True), "g")

    def test_colour(self):
        grey = solid((100, 100, 100))
        value = lambda **edit: int(render_frame(grey, Edit(**edit), SQUARE)[0, 0, 0])
        self.assertEqual(value(brightness=2), 200)
        self.assertEqual(value(contrast=0), 128)
        self.assertGreater(value(gamma=2), 150)
        r, g, b = render_frame(solid((200, 50, 50)), Edit(saturation=0), SQUARE)[0, 0]
        self.assertTrue(r == g == b)
        # The background colour is used as chosen.
        frame = render_frame(self.clip, Edit(brightness=0, background="#808080"), SQUARE)
        self.assertEqual((int(frame[0, 0, 0]), int(frame[64, 64, 0])), (128, 0))

    def test_text(self):
        black = solid((0, 0, 0))
        for spec in (SQUARE, WIDE):
            for y in (0, 1):
                frame = render_frame(black, Edit(text=TextOverlay("Hi\nthere", 20, "#00ff00", 0, y, 0)), spec)
                rows, cols = np.nonzero(frame[..., 1] > 200)
                self.assertLess(cols.min(), 4)
                self.assertTrue(rows.max() < spec.height * 0.6 if y == 0 else rows.min() > spec.height * 0.4)
        white = render_frame(solid((255, 255, 255)), Edit(text=TextOverlay("Hi", 40, outline=2)), SQUARE)
        self.assertEqual(white.min(), 0)
        render_frame(black, Edit(text=TextOverlay("A very long line " * 9, font="/no/such.ttf")), SQUARE)

    def test_json(self):
        edit = Edit("fill", 2.5, -0.5, 1, 270, True, True, "#123456", 1.1, 1.2, 0.5, 2, 10, 500, 1.5, True, True, 30, True,
                    TextOverlay("Héllo", 20, "#ff0000", 0.1, 0.2, 2, "#00ff00"))
        self.assertEqual(Edit.from_json(edit.to_json()), edit)
        self.assertEqual(Edit.from_json(Edit().to_json()), Edit())
        bad = Edit.from_dict(json.loads('{"fit": 3, "zoom": NaN, "speed": 0, "rotate": 450, "background": "mud", "new": 1, "max_frames": "x"}'))
        self.assertEqual(bad, Edit(speed=0.05, rotate=90))


class Rgb565Test(unittest.TestCase):
    def test_every_value_round_trips(self):
        for big in (True, False):
            data = np.arange(65536).astype(">u2" if big else "<u2").tobytes()
            self.assertEqual(encode_rgb565(decode_rgb565(data, 512, 128, big), big), data)

    def test_layout_and_error(self):
        frame = np.zeros((2, 3, 3), np.uint8)
        frame[0, 0], frame[0, 1], frame[1, 2] = RED[:3], GREEN[:3], BLUE[:3]
        self.assertEqual(encode_rgb565(frame, True).hex(), "f80007e000000000" "0000001f")
        self.assertEqual(encode_rgb565(frame, False).hex(), "00f8e00700000000" "00001f00")
        noise = np.random.default_rng(2).integers(0, 256, (135, 240, 3), np.uint8)
        shown = decode_rgb565(encode_rgb565(noise, False), 240, 135, False)
        self.assertLessEqual(np.abs(shown.astype(int) - noise).max(), 5)

    def test_dither(self):
        for value in (0, 100, 130, 255):
            out = render_frame(solid((value,) * 3), Edit(fit="stretch", dither=True), WIDE)
            self.assertAlmostEqual(out.mean(), value, delta=1)
            np.testing.assert_array_equal(decode_rgb565(encode_rgb565(out, True), 240, 135, True), out)


class BuiltinTest(unittest.TestCase):
    def test_all_loop(self):
        for spec in (SQUARE, WIDE, ScreenSpec(80, 160, 12, 50, 20, True)):
            for name in builtin.GENERATORS:
                clip = builtin.generate(name, spec)
                self.assertLessEqual(len(clip.frames), spec.max_frames)
                self.assertEqual(clip.frames[0].shape, (spec.height, spec.width, 3))
                f = [a.astype(int) for a in clip.frames]
                steps = [np.abs(a - b).mean() for a, b in zip(f, f[1:])]
                self.assertGreater(min(steps), 0, name)
                self.assertLessEqual(np.abs(f[-1] - f[0]).mean(), max(steps) * 1.25, name)
                self.assertEqual(render(clip, Edit(), spec).total_ms, clip.total_ms)


class SpeedTest(unittest.TestCase):
    def test_140_frames(self):
        rng = np.random.default_rng(3)
        clip = Clip([rng.integers(0, 256, (256, 256, 4), np.uint8) for _ in range(140)], [40.0] * 140)
        edit = Edit(fit="fill", zoom=1.2, rotate=90, brightness=1.1, saturation=1.2, dither=True, text=TextOverlay("Hello"))
        for label, e in (("plain", Edit()), ("every effect", edit)):
            start = time.perf_counter()
            encode_rgb565(render(clip, e, SQUARE).frames, True)
            took = time.perf_counter() - start
            print(f"\n140 frames at 128x128, {label}: {took:.3f} s")
            self.assertLess(took, 2)


if __name__ == "__main__":
    unittest.main()
