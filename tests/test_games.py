"""Games on the key lights. No USB. Every class can run by itself, so slow ones can run side by side:
for c in Grid Blocks_ BlocksBot BlocksFuzz Pong_ PongRallies PongFuzz Flashes Page; do
    F98_FAKE=1 QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_games.$c & done; wait"""
import os

os.environ["F98_FAKE"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import random
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter

from f98control import core
from f98control.games import Blocks, Pong, blocks, grid, pong

INDICES = {k.index for k in core.KEYS}


class Bot:
    """Plays Blocks through its keys, well enough to clear lines."""
    def __init__(self, game):
        self.g, self.todo, self.seen = game, [], None

    def plan(self):
        g, best = self.g, None
        for turn in range(1 if g.piece == "O" else 4):
            for x in range(-2, blocks.LANES):
                if not g.fits(x, g.y, turn):
                    continue
                y = g.y
                while g.fits(x, y - 1, turn):
                    y -= 1
                full = g.cells(x, y, turn)
                rows = [[c is not None or (a, b) in full for a, c in enumerate(line)] for b, line in enumerate(g.grid)]
                clear = sum(all(r) for r in rows)
                rows = [r for r in rows if not all(r)]
                tops = [max((b + 1 for b, r in enumerate(rows) if r[a]), default=0) for a in range(blocks.LANES)]
                holes = sum(tops) - sum(map(sum, rows))
                bumps = sum(abs(a - b) for a, b in zip(tops, tops[1:]))
                cost = .5 * sum(tops) + holes + .2 * bumps - .8 * clear + .2 * max(tops)
                if best is None or cost < best[0]:
                    best = (cost, turn, x)
        return ["right"] * best[1] + [best[2]] if best else ["space"]

    def tap(self, key):
        self.g.press(key)
        self.g.release(key)

    def step(self, drop=True):
        g = self.g
        if g.state == "playing" and g.piece:
            mark = (g.score, g.lines, g.next, id(g.piece), sum(c is not None for r in g.grid for c in r))
            if mark[-1] != self.seen:
                self.seen, self.todo = mark[-1], self.plan()
            if self.todo and self.todo[0] == "right":
                self.tap(self.todo.pop(0))
            elif self.todo and isinstance(self.todo[0], int) and self.todo[0] != g.x:
                x = g.x
                self.tap("down" if self.todo[0] > g.x else "up")
                if g.x == x:
                    self.todo = []
            elif drop:
                self.tap("space")
        g.tick()


def playing(seed=1, piece=None, **options):
    g = Blocks(seed, **options)
    g.start()
    if piece:
        g.piece, g.turn, g.x, g.y = piece, 0, 0 if piece == "I" else 1, 5
    return g


def check_frame(test, frame):
    test.assertLessEqual(set(frame), INDICES)
    for rgb in frame.values():
        test.assertTrue(type(rgb) is tuple and len(rgb) == 3 and all(type(c) is int and 0 <= c <= 255 for c in rgb), rgb)


class Grid(unittest.TestCase):
    def test_every_cell_has_its_own_key(self):
        cells = [i for row in grid.ROWS for i in row]
        self.assertEqual((len(cells), len(set(cells))), (60, 60))
        self.assertTrue({len(r) for r in grid.ROWS} == {12} and set(cells) <= INDICES)
        pad = [i for row in grid.PAD for i in row]
        self.assertTrue(len(set(pad)) == 15 and not set(pad) & set(cells) and set(pad) <= INDICES)

    def test_neighbours_on_the_keyboard(self):
        """Along a row nothing is skipped; down a column the keys touch or nearly do."""
        for row in grid.ROWS:
            for a, b in zip(row, row[1:]):
                a, b = core.KEY[a], core.KEY[b]
                self.assertTrue(0 < b.x - (a.x + a.w) <= 16, (a, b))
        for top, low in zip(grid.ROWS, grid.ROWS[1:]):
            for a, b in zip(top, low):
                a, b = core.KEY[a], core.KEY[b]
                self.assertLess(max(a.x, b.x) - min(a.x + a.w, b.x + b.w), 8, (a, b))

    def test_playing_keys_are_lit_and_outside_the_field(self):
        for g in (Blocks(1), Pong(1), Pong(1, players=2)):
            cells = {i for row in grid.ROWS for i in (row[1:] if isinstance(g, Pong) else row)}
            g.start()
            for name in (*g.lit, "enter"):
                self.assertNotIn(core.KEY_ID[name].index, cells)
                self.assertGreaterEqual(min(g.render()[core.KEY_ID[name].index]), 60)
            self.assertLessEqual(set(g.actions), set(core.KEY_ID))

    def test_no_qt_and_no_trademark(self):
        code = "import sys, f98control.games; sys.exit(any('PySide' in m for m in sys.modules))"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(__file__))).returncode, 0)
        folder = os.path.dirname(grid.__file__)
        for name in os.listdir(folder):
            if name.endswith(".py"):
                with open(os.path.join(folder, name)) as f:
                    self.assertNotIn("tet" + "ris", f.read().lower())

    def test_same_result_for_any_frame_rate(self):
        def run(cls, dt):
            g, rng = cls(9), random.Random(4)
            g.start()
            for _ in range(60):
                key = rng.choice(list(g.actions))
                if key != "p":
                    g.press(key)
                for _ in range(round(.2 / dt)):
                    g.update(dt)
                g.release(key)
            return g.render(), g.ticks
        for cls in (Blocks, Pong):
            self.assertEqual(run(cls, 1 / 60), run(cls, .1))

    def test_a_long_stall_is_not_caught_up(self):
        g = playing()
        g.update(30)
        self.assertLessEqual(g.ticks, 15)

    def test_frame_cost(self):
        for g in (playing(), Pong(1)):
            if g.state == "ready":
                g.start()
            t = time.perf_counter()
            for _ in range(500):
                for _ in range(4):
                    g.tick()
                g.render()
            self.assertLess((time.perf_counter() - t) / 500, 1 / 16 / 20)


class Blocks_(unittest.TestCase):
    def test_bag(self):
        g = Blocks(3)
        got = [g._draw() for _ in range(700)]
        self.assertTrue(all(set(got[i:i + 7]) == set("IOTSZJL") for i in range(0, 700, 7)))
        self.assertEqual(Counter(got), Counter(dict.fromkeys("IOTSZJL", 100)))
        self.assertGreater(len({tuple(got[i:i + 7]) for i in range(0, 700, 7)}), 90)
        gap, last = 0, {}
        for i, p in enumerate(got):
            gap, last[p] = max(gap, i - last.get(p, i)), i
        self.assertLessEqual(gap, 13)

    def test_seed(self):
        a, b, c = Blocks(5), Blocks(5), Blocks(6)
        x, y, z = ([g._draw() for _ in range(50)] for g in (a, b, c))
        self.assertTrue(x == y != z)

    def test_shapes_turn(self):
        for p, turns in blocks.SHAPES.items():
            self.assertTrue(all(len(set(t)) == 4 for t in turns))
            self.assertEqual(len({frozenset(t) for t in turns}), 1 if p == "O" else 4)
        self.assertEqual(set(blocks.SHAPES["T"][1]), {(1, 2), (1, 1), (1, 0), (2, 1)})      # nub to the right

    def test_turning_four_times_comes_back(self):
        for p in blocks.SHAPES:
            for way in (1, -1):
                g = playing(piece=p)
                before = sorted(g.cells())
                for _ in range(4):
                    self.assertTrue(g.rotate(way))
                self.assertEqual(sorted(g.cells()), before)

    def test_known_kicks(self):
        self.assertEqual(blocks.kicks("T", 0, 1), [(0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)])
        self.assertEqual(blocks.kicks("T", 3, 0), [(0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)])
        self.assertEqual(blocks.kicks("I", 0, 1), [(0, 0), (-2, 0), (1, 0), (-2, -1), (1, 2)])
        self.assertEqual(blocks.kicks("I", 1, 2), [(0, 0), (-1, 0), (2, 0), (-1, 2), (2, -1)])

    def test_wall_kick(self):
        for p in "TSZJLI":
            for turn in (1, 3):
                for way in (1, -1):
                    for side in (-1, 1):
                        g = playing(piece=p)
                        g.turn = turn
                        while g.fits(g.x + side, g.y, turn):
                            g.x += side
                        self.assertTrue(g.rotate(way), (p, turn, way, side))
                        self.assertTrue(g.fits(g.x, g.y, g.turn))

    def test_blocked_turn_changes_nothing(self):
        g = playing(piece="I")
        g.turn, g.x, g.y = 1, 0, 0                  # upright in lane 2, all else full
        g.grid = [[None if a == 2 else "Z" for a in range(5)] for _ in range(blocks.ROOM)]
        self.assertTrue(g.fits(0, 0, 1))
        self.assertFalse(g.rotate(1))
        self.assertEqual((g.x, g.y, g.turn), (0, 0, 1))

    def test_lines_and_points(self):
        for n, points in enumerate((0, 100, 300, 500, 800)):
            for level in (0, 1):
                g = playing(piece="I", difficulty=level)
                g.turn, g.x, g.y = 1, 0, 6
                for b in range(n):
                    g.grid[b] = [None if a == 2 else "Z" for a in range(5)]
                g.grid[4] = ["J", None, None, None, "J"]
                g.press("space")
                start = blocks.START[level]
                self.assertEqual(g.score, points * start + 2 * 6)
                self.assertEqual((g.lines, bool(g.clearing)), (n, n > 0))
                for _ in range(blocks.CLEAR):
                    g.tick()
                self.assertEqual(g.grid[4 - n][:], ["J", None, None, None, "J"])      # moved to the floor by n
                self.assertEqual(sum(c is not None for r in g.grid for c in r), 2 + 4 - n)

    def test_lines_apart(self):
        g = playing(piece="I")
        g.turn, g.x, g.y = 1, 0, 0
        for b in range(4):
            g.grid[b] = [None if a == 2 or (b == 1 and a == 0) else "Z" for a in range(5)]
        g.press("space")
        self.assertEqual(g.full, [0, 2, 3])
        for _ in range(blocks.CLEAR):
            g.tick()
        self.assertEqual(g.grid[0], [None, "Z", "I", "Z", "Z"])
        self.assertFalse(any(map(any, g.grid[1:])))

    def test_level(self):
        g = playing(piece="I")
        g.lines, g.turn, g.x, g.y = 9, 1, 0, 0
        g.grid[0] = [None if a == 2 else "Z" for a in range(5)]
        g.press("space")
        self.assertEqual((g.lines, g.level), (10, 2))
        speeds = [blocks.fall_ticks(n) for n in range(1, 30)]
        self.assertTrue(speeds == sorted(speeds, reverse=True) and speeds[-1] >= 4)

    def test_soft_drop(self):
        slow, fast = playing(piece="T"), playing(piece="T")
        slow.y = fast.y = 9
        fast.press("left")
        for g in (slow, fast):
            for _ in range(24):
                g.tick()
        self.assertEqual((slow.y, slow.score), (9, 0))
        self.assertTrue(fast.y <= 2 and fast.score == 9 - fast.y)

    def test_lanes_and_repeat(self):
        g = playing(piece="O")
        g.x = 0
        g.press("down")
        g.press("down")                 # the system's key repeat is ignored
        self.assertEqual(g.x, 1)
        for _ in range(blocks.REPEAT_AFTER + blocks.REPEAT):
            g.tick()
        self.assertEqual(g.x, 3)
        g.release("down")
        g.press("up")
        g.release("up")
        self.assertEqual(g.x, 2)

    def test_on_the_ground(self):
        g = playing(piece="O")
        g.y = 0
        for _ in range(blocks.LOCK - 1):
            g.tick()
        self.assertEqual(g.piece, "O")
        g.press("up")                   # a move gives a little more time
        self.assertEqual(g.ground, 0)
        n = 0
        while g.piece == "O" and g.y == 0 and n < 5000:     # but not for ever
            for key in ("up", "down"):
                g.press(key)
                g.release(key)
                g.tick()
            n += 2
        self.assertLess(n, 2 * blocks.LOCK * blocks.LOCK_MOVES)

    def test_up_on_the_keys_is_up(self):
        """Lanes run down the keyboard, the fall runs left."""
        g = playing(piece="T")
        def middle():
            color = blocks.COLORS["T"]
            at = [core.KEY[i] for row in grid.ROWS for i in row if g.render()[i] == color]
            return sum(k.x for k in at) / len(at), sum(k.y for k in at) / len(at)
        x, y = middle()
        g.press("down")
        self.assertGreater(middle()[1], y)
        g.press("up")
        g.y -= 1
        self.assertLess(middle()[0], x)

    def test_pieces_are_always_seen(self):
        """Every piece shows four lit keys from its first frame to its last."""
        g = Blocks(2)
        g.start()
        for _ in range(4000):
            g.tick()
            if g.piece and g.y + max(b for _, b in blocks.SHAPES[g.piece][g.turn]) < blocks.DEPTH:
                self.assertEqual(sum(g.render()[i] == blocks.COLORS[g.piece] for r in grid.ROWS for i in r), 4)
            if g.state == "over":
                g.start()

    def test_next_is_shown(self):
        pad = [i for r in grid.PAD[:4] for i in r]
        for p in blocks.SHAPES:
            g = playing()
            g.next = p
            self.assertEqual(sum(g.render().get(i) == blocks.COLORS[p] for i in pad), 4)

    def test_game_over_pause_and_best(self):
        g = playing()
        g.press("enter")
        self.assertEqual(g.state, "paused")
        before = (g.piece, g.x, g.y, g.fall)
        g.press("down")
        for _ in range(500):
            g.tick()
        self.assertEqual((g.piece, g.x, g.y, g.fall), before)
        g.release("enter")
        g.press("enter")
        self.assertEqual(g.state, "playing")
        for _ in range(2000):
            g.press("space")
            g.release("space")
            g.tick()
        self.assertEqual(g.state, "over")
        self.assertTrue(g.best == g.score > 0)
        g.release("enter")
        g.press("enter")
        self.assertEqual((g.state, g.score), ("playing", 0))
        self.assertGreater(g.best, 0)


class BlocksBot(unittest.TestCase):
    def test_a_simple_player_clears_lines(self):
        """Without looking at the next piece. In a simulation with it, 5 and 6 lanes lasted about equally long."""
        lines = []
        for seed in range(8):
            g = Blocks(seed)
            g.start()
            bot = Bot(g)
            for _ in range(9000):
                bot.step()
                if g.state == "over":
                    break
            lines.append(g.lines)
        self.assertGreater(sorted(lines)[4], 15, lines)


def fuzz(test, make, count, seed):
    rng, g = random.Random(seed), make(seed)
    keys = [*g.actions, "enter", "esc", "num_enter", "k"]
    g.start()
    for n in range(count):
        roll, key = rng.random(), rng.choice(keys)
        if key in ("p", "enter", "num_enter") and rng.random() < .8:
            key = "down"
        (g.press if roll < .55 else g.release)(key)
        if roll > .985:
            g.pause()
        g.update(rng.random() * .06)
        test.assertIn(g.state, ("ready", "playing", "paused", "over"))
        if g.state != "playing" and rng.random() < .3:
            g.go()
        if n % 5 == 0:
            check_frame(test, g.render())
    return g


class BlocksFuzz(unittest.TestCase):
    def test_50000_inputs(self):
        for d in range(3):
            fuzz(self, lambda s: Blocks(s, d), 17000, d)


class PongFuzz(unittest.TestCase):
    def test_50000_inputs(self):
        for d, players in ((0, 1), (1, 1), (2, 1), (1, 2)):
            g = fuzz(self, lambda s: Pong(s, d, players), 13000, d)
            self.assertTrue(0 <= g.y <= pong.FLOOR and all(0 <= p <= grid.HIGH - pong.LONG for p in g.paddles))


class Pong_(unittest.TestCase):
    def serve(self, **options):
        g = Pong(1, **{"players": 2, **options})
        g.start()
        while g.wait:
            g.tick()
        return g

    def test_countdown(self):
        g = Pong(1, players=2)
        g.start()
        shown = []
        while g.wait:
            digit = tuple("".join("#" if any(g.render()[i]) else "." for i in row) for row in grid.PAD)
            shown += [digit] if not shown or shown[-1] != digit else []
            self.assertEqual((g.x, g.y), (5, 2))
            g.tick()
        self.assertEqual(shown, [pong.DIGITS[n] for n in (3, 2, 1)])
        g.tick()
        self.assertNotEqual((g.x, g.y), (5, 2))

    def test_no_speed_goes_through_a_paddle(self):
        rng = random.Random(1)
        for speed in (1, 14, 15, 59.9999, 60, 100, 1000, 12345.6):
            for _ in range(200):
                g = self.serve()
                side = rng.randrange(2)
                g.x, g.y, way = rng.uniform(1.01, 8.99), rng.uniform(0, 4), 1 if side else -1
                g.vx, g.vy = way * speed, rng.uniform(-3, 3) * speed
                far = (g.x - 1 if side == 0 else 9 - g.x) / speed
                g.paddles[side] = max(0, min(3, round(pong.fold(g.y + g.vy * far) - .5)))
                hits = []
                bounce = g._bounce
                g._bounce = lambda s: hits.append(s) or bounce(s) or self.fail("went through")
                while not hits:
                    g._fly(1 / 60)
                self.assertEqual(hits[0], side)

    def test_exactly_on_the_line_at_a_step(self):
        for side in (0, 1):
            g = self.serve()
            g.paddles = [1, 1]
            g.x, g.y, g.vy = (2.0, 2.0, 0.0) if side == 0 else (8.0, 2.0, 0.0)
            g.vx = 6.0 if side else -6.0
            for _ in range(11):
                g._fly(1 / 60)
            self.assertEqual(g.points, [0, 0])
            self.assertTrue(g.vx < 0 if side else g.vx > 0)

    def test_miss_scores_and_serves_to_the_loser(self):
        for side in (0, 1):
            g = self.serve()
            g.paddles = [3, 3]
            g.x, g.y, g.vx, g.vy = 5, 0, 6 if side else -6, 0
            while not any(g.points):
                g.tick()
            self.assertEqual(g.points, [1, 0] if side else [0, 1])
            while g.wait:
                g.tick()
            self.assertEqual(g.vx > 0, bool(side))

    def test_ends_at_five(self):
        g = self.serve()
        for _ in range(pong.WIN):
            self.assertEqual(g.state, "playing")
            g._point(1)
        self.assertEqual((g.state, g.winner, g.points), ("over", 1, [0, 5]))
        g.press("enter")
        self.assertEqual((g.state, g.points), ("playing", [0, 0]))

    def test_paddles(self):
        g = self.serve()
        g.paddles = [1, 1]
        for key, want in (("w", [0, 1]), ("tab", [1, 1]), ("s", [2, 1]), ("down", [2, 2]), ("grave", [1, 2])):
            g.press(key)
            g.release(key)
            self.assertEqual(g.paddles, want)
        g = self.serve(players=1)
        g.paddles = [1, 1]
        g.press("w")
        self.assertEqual(g.paddles, [1, 0])
        g.press("down")
        for _ in range(40):
            g._hold()
        self.assertEqual(g.paddles[1], 3)

    def test_the_ball_is_always_seen(self):
        g = self.serve(players=1)
        field = [i for row in grid.ROWS for i in row[1:]]
        for _ in range(8000):
            g.tick()
            if g.state == "over":
                g.start()
            if g.wait <= 3 * pong.COUNT and 0 <= g.x <= pong.LAST:
                f = g.render()
                lit = [i for i in field if min(f[i]) >= 250]
                paddle = {grid.ROWS[r][1 + (pong.LAST if s else 0)] for s, p in enumerate(g.paddles) for r in (p, p + 1)}
                on = grid.ROWS[round(g.y)][1 + round(g.x)]
                self.assertTrue(lit or on in paddle, (g.x, g.y))
                self.assertLessEqual(len(lit), 4)


class PongRallies(unittest.TestCase):
    def test_levels_differ(self):
        """Balls the computer lets through, against somebody who returns everything."""
        missed = []
        for d in range(3):
            g, hits = Pong(7, d), 0
            g.start()
            fly = g._bounce
            def bounce(side):
                if side == 1:
                    g.paddles[1] = max(0, min(3, round(g.y - .5)))
                nonlocal hits
                ok = fly(side)
                hits += side == 0 and ok
                return ok
            g._bounce = bounce
            lost = 0
            for _ in range(200000):
                g.tick()
                if g.state == "over":
                    lost += g.points[1]
                    self.assertEqual(g.points[0], 0)
                    g.start()
            missed.append(lost / (lost + hits))
        print("\ncomputer misses", [round(m, 2) for m in missed])
        self.assertTrue(missed[0] > 1.3 * missed[1] > 1.3 * 1.3 * missed[2], missed)
        self.assertTrue(missed[0] < .5 and missed[2] > .02, missed)


class Flashes(unittest.TestCase):
    """No more than 3 flashes in any second. A flash is a rise and a fall of the light by a tenth of full."""
    def count(self, levels, fps):
        turns, low, high, way = [], levels[0], levels[0], 0
        for n, v in enumerate(levels):
            low, high = min(low, v), max(high, v)
            if way <= 0 and v - low >= .1:
                turns, way, high = turns + [n], 1, v
            elif way >= 0 and high - v >= .1:
                turns, way, low = turns + [n], -1, v
        return max((sum(a <= t < a + fps for t in turns) / 2 for a in turns), default=0)

    def test_fast_play(self):
        """The whole board and its quarters, while a machine drops pieces as fast as it can."""
        def step_blocks(g, bot):
            bot.step()
        def step_pong(g, _):
            if g.vx > 0:
                g.paddles[1] = max(0, min(3, round(g.y - .5)))
            g.tick()
        for g, step in ((Blocks(1), step_blocks), (Blocks(2, 2), step_blocks), (Pong(1), step_pong), (Pong(2, 2), step_pong)):
            g.start()
            bot, seen = Bot(g), [[] for _ in range(4)]
            for n in range(12000):
                step(g, bot)
                if g.state == "over" and g.ticks - g.ended > 60:
                    g.go()
                if n % 4 == 0:
                    f = g.render()
                    for area, out in enumerate(seen):
                        keys = [i for r in grid.ROWS for i in r[area * 3:area * 3 + 3]]
                        out.append(sum(.2126 * r + .7152 * a + .0722 * b for r, a, b in map(f.get, keys)) / 255 / 15)
            for levels in (*seen, [sum(v) / 4 for v in zip(*seen)]):
                self.assertLessEqual(self.count(levels, 15), 3, g.name)


class Page(unittest.TestCase):
    """The page with the real worker and session, on the simulated keyboard."""
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from f98control import device
        from f98control.games import GamesPage
        from f98control.ui.session import Session
        from f98control.ui.worker import Worker
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.frames = []
        kb = device.FakeKeyboard()
        send = kb.live_frame
        kb.live_frame = lambda f: self.frames.append((time.monotonic(), f)) or send(f)
        self.worker = Worker(lambda: kb)
        self.addCleanup(self.worker.stop)
        self.session = Session(self.worker, self.folder.name)
        self.make = lambda: GamesPage(self.session, None)
        self.page = self.make()
        self.page.resize(1000, 640)
        self.worker.start()
        self.page.show()
        self.page.activateWindow()
        self.page.board.setFocus()
        self.wait(lambda: self.session.status == "ready" and self.page.board.hasFocus())

    def tearDown(self):
        self.page.hide()

    def wait(self, ready=lambda: False, seconds=3.0, must=True):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not ready():
            self.app.processEvents()
            time.sleep(.003)
        self.assertTrue(ready() or not must)

    def tap(self, key):
        from PySide6.QtTest import QTest
        QTest.keyClick(self.page.board, key)

    def test_plays_on_the_lights(self):
        from PySide6.QtCore import Qt
        self.assertIsNone(self.worker.wanted)           # looking at the page does not take the lights
        self.tap(Qt.Key.Key_Return)
        self.assertEqual(self.page.game.state, "playing")
        self.wait(seconds=1.2, must=False)
        self.assertTrue(12 <= len(self.frames) <= 20, len(self.frames))
        check_frame(self, self.frames[-1][1])
        score = self.page.game.score
        self.tap(Qt.Key.Key_Space)
        self.assertGreater(self.page.game.score, score)
        self.wait(lambda: self.page.score.text() == str(self.page.game.score))
        self.tap(Qt.Key.Key_Escape)
        self.assertEqual(self.page.game.state, "paused")

    def test_focus_and_the_effect_before(self):
        from PySide6.QtCore import Qt
        from f98control.live import ENGINES
        effect = next(iter(ENGINES.values()))()
        self.worker.play(effect)
        self.tap(Qt.Key.Key_Return)
        self.assertIs(self.worker.wanted, self.page.feed)
        self.page.game.press("down")
        self.page.main.setFocus()
        self.assertEqual((self.page.game.state, self.page.game.held), ("paused", {}))
        self.assertIs(self.worker.wanted, effect)
        self.page._main()
        self.assertEqual(self.page.game.state, "playing")
        self.page.hide()
        self.assertEqual(self.page.game.state, "paused")
        self.assertIs(self.worker.wanted, effect)
        self.assertFalse(self.page.timer.isActive())
        self.worker.play(None)

    def test_tab_and_shortcuts_while_playing(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        self.page.which.group.button(1).click()
        self.page.players.group.button(1).click()
        self.page._main()
        self.wait(seconds=.05, must=False)
        shown = [w.text() for w in self.page.help.parentWidget().children() if hasattr(w, "text") and w.isVisible()]
        self.assertEqual((len(shown), "Drop" in shown), (7, False))     # the title and three lines of two
        self.page.game.paddles[0] = top = 1
        self.tap(Qt.Key.Key_Tab)
        self.assertTrue(self.page.board.hasFocus())
        self.assertEqual(self.page.game.paddles[0], top + 1)
        def override(key):
            e = QKeyEvent(QEvent.Type.ShortcutOverride, key, Qt.KeyboardModifier.NoModifier)
            e.ignore()
            self.app.sendEvent(self.page.board, e)
            return e.isAccepted()
        self.assertTrue(override(Qt.Key.Key_W))
        self.assertFalse(override(Qt.Key.Key_F5))
        self.page.game.pause()
        self.assertFalse(override(Qt.Key.Key_W))
        self.tap(Qt.Key.Key_Tab)
        self.assertFalse(self.page.board.hasFocus())

    def test_choices_and_best_are_kept(self):
        self.page.hard.group.button(2).click()
        self.assertEqual(self.page.game.level, 7)
        self.page._main()
        self.page.game.score = 4321
        self.page.game.update = lambda dt: self.page.game.state == "over" or self.page.game._end()
        self.wait(lambda: self.page.saved["best"][2] == 4321)
        again = self.make()
        self.assertEqual((again.hard.index, again.game.best), (2, 4321))
        for text in ("{", "[]", '{"best": [1, "x", 2], "players": 9, "game": true}'):
            with open(os.path.join(self.folder.name, "games.json"), "w") as f:
                f.write(text)
            self.assertEqual(self.make().saved, {"game": 0, "difficulty": 0, "players": 1, "best": [0, 0, 0]})

    def test_options_wait_for_the_next_game(self):
        self.page._main()
        game = self.page.game
        game.pause()
        self.page.hard.group.button(1).click()
        self.assertIs(self.page.game, game)
        self.assertTrue(self.page.later.text())
        self.page._new()
        self.assertEqual((self.page.game.difficulty, self.page.game.state, self.page.later.text()), (1, "playing", ""))

    def test_a_click_starts_and_carries_on(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.page.main.setFocus()
        self.page._draw()
        self.assertIn("Click here", self.page.board.text)
        for _ in range(2):
            QTest.mouseClick(self.page.board, Qt.MouseButton.LeftButton)
            self.assertEqual((self.page.game.state, self.page.board.text), ("playing", ""))
            self.page.main.setFocus()
            self.assertEqual(self.page.game.state, "paused")

    def test_without_a_keyboard(self):
        self.session._lost("none", "")
        self.assertIn("not connected", self.page.note.text())
        self.page._main()
        self.wait(lambda: self.page.game.ticks > 20)

    def test_every_key_has_a_name(self):
        from f98control.games.page import NAMES
        self.assertLessEqual({*Blocks.actions, *Pong.actions, *NAMES.values()} - {"num_8", "num_2"}, set(NAMES.values()))
        self.assertLessEqual(set(NAMES.values()), set(core.KEY_ID))


if __name__ == "__main__":
    unittest.main()
