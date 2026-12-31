"""Live engines. No USB, no sound card: the capture tests use stand-in parec/pactl programs."""
import os
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from f98control.core import KEYS
from f98control.live import ENGINES, LiveError, Option, to_screen
from f98control.live import audio, base

INDICES = {k.index for k in KEYS}
NINE = time.struct_time((2026, 1, 1, 21, 5, 0, 3, 1, 0))


class Sound:
    """Stand-in capture: silence, a steady song, or a full-on/full-off strobe 8 times a second."""
    kind, t, closed, fail = "song", 0.0, 0, False

    def latest(self):
        if Sound.fail:
            raise LiveError("Listening to the sound output stopped working.")
        n = np.arange(audio.WINDOW) / audio.RATE + Sound.t
        if Sound.kind == "silence":
            return np.zeros(len(n))
        rng = np.random.default_rng(int(Sound.t * 1000))
        if Sound.kind == "strobe":
            return 0.6 * rng.standard_normal(len(n)) * (int(Sound.t * 16) % 2)
        beat = n % 0.5
        return (0.4 * np.sin(2 * np.pi * 55 * beat) * np.exp(-beat * 9) + 0.1 * np.sin(2 * np.pi * 440 * n)
                + 0.05 * rng.standard_normal(len(n)) * np.exp(-(n % 0.25) * 25))

    def close(self):
        Sound.closed += 1


def variants():
    """(label, make) for every engine with each value of each choice."""
    strobe = [np.full((13, 24, 3), 255 * (i % 2), np.uint8) for i in range(6)]
    for key, cls in ENGINES.items():
        extra = {"picture": {"frames": strobe, "delays": 60}, "clock": {"now": lambda: NINE}, }.get(key, {})
        if key == "timer":
            extra = {"minutes": 0, "seconds": 6}
        yield key, lambda c=cls, e=extra: c(seed=3, **e)
        for o in cls.options:
            for value, _ in o.choices:
                if value != o.default:
                    yield f"{key} {o.id}={value}", lambda c=cls, e=extra, o=o, v=value: c(seed=3, **{**e, o.id: v})


def run(engine, seconds, start=0.0):
    frames = []
    for i in range(int(seconds * 16)):
        Sound.t = start + i / 16
        frames.append(engine.frame(Sound.t))
    return frames


def flashes(level):
    """Clear drops in brightness (a tenth of full light) that each follow a clear rise, for one signal."""
    count, up, ext = 0, True, level[0]
    for v in level:
        if up:
            ext = max(ext, v)
            if v < ext - 0.1:
                up, ext, count = False, v, count + 1
        else:
            ext = min(ext, v)
            if v > ext + 0.1:
                up, ext = True, v
    return count


class Base(unittest.TestCase):
    def setUp(self):
        Sound.kind, Sound.t, Sound.closed, Sound.fail = "song", 0.0, 0, False
        p = mock.patch.object(ENGINES["music"], "capture", Sound)
        p.start()
        self.addCleanup(p.stop)


class TestEngines(Base):
    def test_contract(self):
        for key, cls in ENGINES.items():
            self.assertEqual(cls.id, key)
            self.assertTrue(cls.name and cls.description)
            self.assertLessEqual(cls.fps, 16)
            for o in cls.options:
                self.assertIsInstance(o, Option)
                self.assertIn(o.kind, ("choice", "range", "color", "toggle"))
                self.assertEqual(o.check(o.default), o.default)
                if o.when:
                    self.assertIn(o.when[0], [x.id for x in cls.options])

    def test_frames_are_valid_and_change_nothing_after_stop(self):
        for label, make in variants():
            with self.subTest(label):
                e = make()
                e.start()
                for f in run(e, 8):
                    self.assertEqual(set(f), INDICES)
                    self.assertTrue(all(type(c) is int and 0 <= c <= 255 for rgb in f.values() for c in rgb))
                    self.assertTrue(all(len(rgb) == 3 for rgb in f.values()))
                e.stop()
                e.stop()
                self.assertFalse(e.running)

    def test_same_seed_same_picture(self):
        for label, make in variants():
            if label.startswith("system"):
                continue
            with self.subTest(label):
                a, b = make(), make()
                self.assertEqual(run(a, 2), run(b, 2))
                a.start()                                   # and again after a restart
                b.stop()
                self.assertEqual(run(a, 1), run(b, 1))

    def test_large_times_work(self):
        for label, make in variants():
            with self.subTest(label):
                self.assertEqual(set(run(make(), 0.5, 2_000_000.0)[-1]), INDICES)

    def test_under_three_flashes_a_second(self):
        Sound.kind = "strobe"
        for label, make in variants():
            for fast in (False, True):
                with self.subTest(label, fast=fast):
                    e = make()
                    if fast and "speed" in e.values:
                        e.set("speed", 10)
                    if fast and "smoothing" in e.values:
                        e.set("smoothing", 0)
                    seconds = 12
                    f = np.array([[x[k.index] for k in KEYS] for x in run(e, seconds)]) / 255
                    level = f.max(2)
                    worst = max(flashes(level[:, i]) for i in range(level.shape[1]))
                    self.assertLess(worst / seconds, 3, "one key")
                    self.assertLess(flashes(level.mean(1)) / seconds, 3, "whole board")
                    for q in range(4):
                        part = level[:, [int(k.x // 178) == q for k in KEYS]].mean(1)
                        self.assertLess(flashes(part) / seconds, 3, f"quarter {q}")

    def test_frame_cost(self):
        for label, make in variants():
            with self.subTest(label):
                e = make()
                run(e, 0.5)
                t0 = time.perf_counter()
                run(e, 2, 0.5)
                self.assertLess((time.perf_counter() - t0) / 32, 0.02)

    def test_options_are_checked(self):
        e = ENGINES["aurora"]()
        for bad in (("speed", 11), ("speed", "5"), ("palette", "nope"), ("color1", (1, 2)), ("color1", (0, 0, 256)),
                    ("nothing", 1)):
            with self.assertRaises(ValueError):
                e.set(*bad)

    def test_speed_change_does_not_jump(self):
        e = ENGINES["gradient"](shine=False)
        run(e, 10)
        a = e.frame(10.0)
        e.set("speed", 9)
        self.assertEqual(a, e.frame(10.0))

    def test_brightness_is_gamma_aware(self):
        full, half = (ENGINES["gradient"](brightness=b).frame(1.0) for b in (100, 50))
        i, c = max(((i, c) for i in full for c in range(3)), key=lambda p: full[p[0]][p[1]])
        self.assertAlmostEqual(half[i][c] / full[i][c], 0.5 ** 2.2, delta=0.01)
        self.assertAlmostEqual(to_screen(half)[i][c] / to_screen(full)[i][c], 0.5, delta=0.02)

    def test_failure_in_a_frame_releases_everything(self):
        for key, cls in ENGINES.items():
            with self.subTest(key):
                e = cls()
                e.start()
                Sound.closed = 0
                with mock.patch.object(e, "render", side_effect=RuntimeError("x")), self.assertRaises(RuntimeError):
                    e.frame(0.0)
                self.assertFalse(e.running)
                self.assertEqual(Sound.closed, 1 if key == "music" else 0)
                e.stop()


class TestMusic(Base):
    def test_loud_is_brighter_than_silent(self):
        def light(kind, style):
            Sound.kind = kind
            return np.mean([list(f.values()) for f in run(ENGINES["music"](style=style, idle=False), 4)[32:]])
        for style in ("bars", "pulse", "waves", "glow"):
            self.assertGreater(light("song", style), 3 * light("silence", style) + 1, style)

    def test_silence_is_said_plainly(self):
        Sound.kind = "silence"
        e = ENGINES["music"]()
        f = run(e, 3)[-1]
        self.assertEqual(e.message, "Nothing is playing.")
        self.assertTrue(any(any(c) for c in f.values()))    # the soft idle glow
        Sound.kind = "song"
        run(e, 1)
        self.assertEqual(e.message, "")

    def test_lost_sound_closes_the_capture(self):
        e = ENGINES["music"]()
        e.start()
        Sound.fail = True
        with self.assertRaisesRegex(LiveError, "stopped working"):
            e.frame(0.0)
        self.assertEqual(Sound.closed, 1)


class TestCapture(unittest.TestCase):
    """The real Capture with fake programs, so real child processes come and go."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        p = mock.patch.dict(os.environ, {"PATH": f"{self.dir}:{os.environ['PATH']}"})
        p.start()
        self.addCleanup(p.stop)
        self.tool("pactl", 'echo speakers')
        self.tool("parec", f'echo $$ >> {self.dir}/pids; exec head -c 100000000 /dev/zero')

    def tool(self, name, text):
        f = self.dir / name
        f.write_text("#!/bin/sh\n" + text + "\n")
        f.chmod(f.stat().st_mode | stat.S_IXUSR)

    def assertNothingLeft(self):
        for pid in (self.dir / "pids").read_text().split():
            self.assertFalse(Path(f"/proc/{pid}").exists(), f"process {pid} was left behind")
        self.assertNotIn("f98-audio", [t.name for t in threading.enumerate()])

    def wait_pids(self):
        end = time.monotonic() + 3
        while not (self.dir / "pids").exists() and time.monotonic() < end:
            time.sleep(0.01)

    def test_stop_ends_the_child(self):
        self.tool("parec", f'echo $$ >> {self.dir}/pids; exec cat /dev/zero')
        e = ENGINES["music"]()
        for _ in range(2):
            e.start()
            self.wait_pids()
            time.sleep(0.1)
            e.frame(0.0)
            e.stop()
        self.assertNothingLeft()

    def test_idle_device_sends_nothing(self):
        self.tool("parec", f'echo $$ >> {self.dir}/pids; exec sleep 60')
        e = ENGINES["music"]()
        e.start()
        self.wait_pids()
        t0 = time.perf_counter()
        for i in range(48):
            e.frame(i / 16)
        self.assertLess(time.perf_counter() - t0, 1)
        self.assertEqual(e.message, "Nothing is playing.")
        e.stop()
        self.assertNothingLeft()

    def test_error_in_a_frame_ends_the_child(self):
        self.tool("parec", f'echo $$ >> {self.dir}/pids; exec sleep 60')
        e = ENGINES["music"]()
        e.start()
        self.wait_pids()
        with mock.patch.object(e, "_bars", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            e.frame(0.0)
        self.assertNothingLeft()

    def test_dead_parec_is_reported(self):
        self.tool("parec", f'echo $$ >> {self.dir}/pids; exit 1')
        e = ENGINES["music"]()
        e.start()
        end = time.monotonic() + 8
        with self.assertRaisesRegex(LiveError, "stopped working"):
            while time.monotonic() < end:
                e.frame(0.0)
                time.sleep(0.02)
        self.assertNothingLeft()

    def test_no_output_and_no_tools(self):
        self.tool("pactl", "exit 1")
        with self.assertRaisesRegex(LiveError, "No sound output"):
            ENGINES["music"]().start()
        empty = self.dir / "empty"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"PATH": str(empty)}), self.assertRaisesRegex(LiveError, "parec"):
            ENGINES["music"]().start()
        self.assertFalse((self.dir / "pids").exists())


class TestInfo(Base):
    def lit(self, frame, color):
        return {i for i, c in frame.items() if c == color}

    def test_big_digit_and_leading_zero(self):
        e = ENGINES["clock"](now=lambda: NINE, hour_color=(0, 255, 0), minute_color=(255, 0, 0))
        two = self.lit(e.frame(0.0) and e.frame(0.5), (0, 255, 0))
        self.assertEqual(two, {32, 33, 34, 52, 68, 69, 70, 86, 102, 104, 105, 10})      # a 2, and the first lamp
        e = ENGINES["clock"](now=lambda: NINE, style="row", hours24=False, hour_color=(0, 255, 0), minute_color=(255, 0, 0))
        e.frame(0.0)
        self.assertEqual(self.lit(e.frame(0.5), (0, 255, 0)), {28, 11})     # 9 and the second lamp: no leading zero
        self.assertEqual(self.lit(e.frame(1.5), (255, 0, 0)), {29, 12})
        self.assertEqual(self.lit(e.frame(2.5), (255, 0, 0)), {24, 13})

    def test_glance(self):
        f = ENGINES["clock"](now=lambda: NINE, style="glance", hour_color=(0, 255, 0), minute_color=(255, 0, 0)).frame(0)
        self.assertEqual(self.lit(f, (0, 255, 0)), {10})                    # F9
        self.assertEqual(self.lit(f, (255, 0, 0)), {29, 69})                # 0 on the number row, 5 on the numpad

    def test_timer(self):
        e = ENGINES["timer"](minutes=0, seconds=10, color=(0, 255, 0), end_color=(255, 0, 0))
        lit = lambda f: sum(max(c) > 40 for c in f.values())
        counts = [lit(e.frame(100.0 + s)) for s in (0, 3, 6, 9)]
        self.assertEqual(counts[0], 95)
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertLess(counts[-1], 20)
        self.assertEqual(e.remaining(104.0), 6)
        self.assertFalse(e.finished)
        e.frame(110.0)
        self.assertTrue(e.finished)
        self.assertEqual(e.message, "Time is up.")
        self.assertEqual(e.frame(130.0), e.frame(140.0))                    # the flashing ends
        with self.assertRaises(LiveError):
            ENGINES["timer"](minutes=0, seconds=0).start()

    def test_system_reads_the_given_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            hw = root / "sys/class/hwmon/hwmon0"
            hw.mkdir(parents=True)
            (hw / "name").write_text("k10temp\n")
            (hw / "temp1_input").write_text("62500\n")
            proc = root / "proc"
            proc.mkdir()
            (proc / "meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 250 kB\n")
            (proc / "stat").write_text("cpu 0 0 0 100 0 0 0 0\n")
            e = ENGINES["system"](proc=str(proc), sys=str(root / "sys"))
            e.start()
            (proc / "stat").write_text("cpu 50 0 0 150 0 0 0 0\n")
            f = run(e, 8)[-1]
            self.assertAlmostEqual(e.now["cpu"], 0.5)
            self.assertAlmostEqual(e.now["mem"], 0.75)
            self.assertAlmostEqual(e.now["temp"], 62.5)
            row = [k.index for k in sorted(KEYS, key=lambda k: k.x) if k.y == 86 and k.x < 560]     # memory
            self.assertEqual([max(f[i]) > 60 for i in row], [True] * 10 + [False] * (len(row) - 10))
            (hw / "temp1_input").unlink()
            run(e, 2, 8)
            self.assertIn("temperature", e.message)
            with self.assertRaises(LiveError):
                ENGINES["system"](proc=str(root / "none"), sys=str(root / "none")).start()


class TestPicture(Base):
    def test_halves_land_on_the_right_side(self):
        im = np.zeros((60, 200, 3), np.uint8)
        im[:, :100], im[:, 100:] = (255, 0, 0), (0, 0, 255)
        for fit in ("fill", "fit", "stretch"):
            f = ENGINES["picture"](frames=im, fit=fit).frame(0.0)
            self.assertEqual(f[55], (255, 0, 0), fit)       # Caps Lock
            self.assertEqual(f[70], (0, 0, 255), fit)       # Num 6

    def test_shapes(self):
        for shape in ((1, 1), (3, 5, 3), (500, 20, 4), (2000, 3000, 3), (4, 135, 240, 3)):
            f = ENGINES["picture"](frames=np.full(shape, 255, np.uint8)).frame(0.0)
            self.assertEqual(f[59], (255, 255, 255), shape)
        for bad in (np.zeros((1, 3, 5, 2), np.uint8), np.zeros((3, 5, 3)), []):
            with self.assertRaises((LiveError, ValueError)):
                ENGINES["picture"](frames=bad)

    def test_animation_and_no_picture(self):
        frames = np.stack([np.full((10, 30, 3), c, np.uint8) for c in ((255, 0, 0), (0, 255, 0))])
        e = ENGINES["picture"](frames=frames, delays=[500, 1000], blend=False)
        self.assertEqual([e.frame(t)[59] for t in (0, 0.4, 0.6, 1.4, 1.6)],
                         [(255, 0, 0)] * 2 + [(0, 255, 0)] * 2 + [(255, 0, 0)])
        e = ENGINES["picture"]()
        e.frame(0.0)
        self.assertEqual(e.message, "Choose a picture first.")


class TestSafety(unittest.TestCase):
    def test_no_device_or_input_access_in_the_source(self):
        for f in Path(base.__file__).parent.glob("*.py"):
            text = f.read_text().lower()
            for word in ("hidraw", "evdev", "/dev/", "pynput", "xinput", "pyside", ".device", "usb"):
                self.assertNotIn(word, text, f.name)


if __name__ == "__main__":
    unittest.main()
