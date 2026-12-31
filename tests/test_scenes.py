import os
import time
import unittest
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from f98control.media import Edit, ScreenSpec, builtin, decode_rgb565, encode_rgb565, render, scenes

SCREEN = ScreenSpec(240, 135, 141, 2, 255, False)


def shown(clip):
    """The frames as the screen shows them."""
    return [decode_rgb565(encode_rgb565(f, False), SCREEN.width, SCREEN.height, False).astype(int) for f in clip.frames]


SIZES = ((1, 1), (7, 3), (64, 32), (80, 160), (128, 128), (160, 80), (135, 240), (320, 170), (480, 480), (1000, 10), (10, 1000))


def timed(name):
    """Runs in a helper process. Processor time, because the helpers share the machine."""
    start = time.process_time()
    clip = builtin.generate(name, SCREEN)
    return clip, time.process_time() - start


def outline(name, spec):
    """What the size test looks at, without sending all the pictures back."""
    clip = builtin.generate(name, spec)
    return len(clip.frames), {(f.shape, f.dtype.name) for f in clip.frames}, clip.durations


class ScenesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Every clip is drawn once and shared by the tests; a second copy comes from another process.
        cls.pool = ProcessPoolExecutor(min(16, os.cpu_count() or 1))
        cls.addClassCleanup(cls.pool.shutdown)
        cls.sizes = {(name, size, limit): cls.pool.submit(outline, name, ScreenSpec(*size, limit, 10, 100, True))
                     for limit in (141, 3, 1) for size in SIZES for name in scenes.GENERATORS
                     if limit != 141 or size in ((80, 160), (320, 170))}
        first = {name: cls.pool.submit(timed, name) for name in scenes.GENERATORS}
        cls.again = {name: cls.pool.submit(timed, name) for name in scenes.GENERATORS}
        cls.clips = {name: job.result()[0] for name, job in first.items()}
        cls.took = {name: job.result()[1] for name, job in first.items()}

    def test_listed_with_send_time(self):
        for name, clip in self.clips.items():
            with self.subTest(name):
                seconds = round(len(clip.frames) * scenes.SEND_SECONDS)
                self.assertIn(f"{seconds} s to send", builtin.GENERATORS[name][0])
                self.assertIn(f"{len(clip.frames)} frames, about {seconds} s to send", scenes.GENERATORS[name][1].__doc__)
                self.assertLess(seconds, 90)

    def test_frames(self):
        for name, clip in self.clips.items():
            with self.subTest(name):
                self.assertTrue(24 <= len(clip.frames) <= 40)
                self.assertEqual({(f.shape, f.dtype.name) for f in clip.frames}, {((135, 240, 3), "uint8")})
                self.assertEqual(len(clip.frames), len(clip.durations))
                picture = render(clip, Edit(), SCREEN)
                self.assertEqual(picture.total_ms, clip.total_ms)
                self.assertEqual(len(picture), len(clip.frames))

    def test_seamless(self):
        for name, clip in self.clips.items():
            with self.subTest(name):
                f = shown(clip)
                steps = [np.abs(a - b).mean() for a, b in zip(f, f[1:])]
                self.assertGreater(min(steps), 0)
                self.assertLessEqual(np.abs(f[-1] - f[0]).mean(), max(steps))

    def test_same_every_time(self):
        for name, clip in self.clips.items():
            with self.subTest(name):
                again = self.again[name].result()[0]
                self.assertEqual(clip.durations, again.durations)
                self.assertTrue(np.array_equal(clip.frames, again.frames))

    def test_quick(self):
        for name, took in self.took.items():
            self.assertLess(took, 3, name)

    def test_no_fast_flashing(self):
        """At most a quarter of the screen may swing between light and dark more than three times in any second."""
        for name, clip in self.clips.items():
            with self.subTest(name):
                loops = 1 + int(np.ceil(1000 / clip.total_ms))
                light = np.array([(f / 255) ** 2.2 @ [0.2126, 0.7152, 0.0722] for f in shown(clip)] * loops)
                light = light[:, :128, :].reshape(len(light), 16, 8, 30, 8).mean((2, 4))
                at = np.cumsum([0] + (clip.durations * loops)[:-1])
                level, heading = light[0].copy(), np.zeros(light[0].shape)
                turns = np.zeros(light.shape, bool)
                for i, now in enumerate(light):
                    change = np.sign(now - level) * (np.abs(now - level) >= 0.1)
                    turns[i] = (change != 0) & (change != heading)
                    heading = np.where(change != 0, change, heading)
                    follow = (change != 0) | (np.sign(now - level) == heading)
                    level = np.where(follow, now, level)
                for t in at:
                    window = turns[(at >= t) & (at < t + 1000)].sum(0)
                    self.assertLess((window > 6).mean(), 0.25)

    def test_other_sizes(self):
        for (name, size, limit), job in self.sizes.items():
            with self.subTest(name, size=size, limit=limit):
                count, kinds, durations = job.result()
                self.assertLessEqual(count, limit)
                self.assertEqual(kinds, {((size[1], size[0], 3), "uint8")})
                self.assertEqual(count, len(durations))
                for ms in durations:
                    self.assertTrue(10 <= ms <= 1000 and ms % 10 == 0)

    def test_blocks_play_fair(self):
        turns, end = scenes._play()
        self.assertEqual(turns[0][0], end)  # the stack is the same after six pieces, colours included
        self.assertEqual(tuple(map(len, end)), scenes._STACK)
        self.assertEqual(sum(t[2] for t in turns), 3)
        for (before, rest, _, after), (cells, left, _) in zip(turns, scenes._PIECES):
            for x in range(len(cells[0])):
                gap = next(k for k, row in enumerate(cells[::-1]) if row[x] == "1")
                self.assertEqual(rest + gap, len(before[left + x]))  # no hidden holes, nothing overlaps
            self.assertEqual(sum(map(len, after)) - sum(map(len, before)), 4)


if __name__ == "__main__":
    unittest.main()
