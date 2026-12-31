#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Patch the owner's image in memory and compare it with the original in the emulator.

    python3 test_patch.py stock.bin output-folder

The output folder gets pictures of the emulated screen. Images are only kept in memory."""
import contextlib
import io
import multiprocessing
import os
import random
import re
import subprocess
import sys
import time
import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import emu  # noqa: E402
import f98patch  # noqa: E402
from emu import (A, B, BREAK, ENTER, ESC, EV_FLASH, FN, KNOB, LCTRL, MAGIC, MS, ROM, C, Board)  # noqa: E402

STOCK = open(sys.argv[1], "rb").read()
MODEL = emu.use(STOCK)
CALL = MODEL.hook
RAM_END = 0x20000000 + emu.place(0x2D8F) + 1
OUT = os.path.abspath(sys.argv[2])
PIC = os.path.join(OUT, "pictures")
os.makedirs(PIC, exist_ok=True)
VARIANTS = ("square", "f98os", "hang", "crash")          # open only by the gesture
AUTO = ("f98os-auto", "hang-auto", "crash-auto")          # open by themselves
MAIN = "f98os-auto"                                       # the image for the keyboard
ELF = {v: open(os.path.join(OUT, "build", v + ".elf"), "rb").read() for v in VARIANTS + AUTO}
IMAGE = {"stock": STOCK}
fails = 0

# Stock variables that hook.c and app_f98os.c may write, see stock.h
MAY_WRITE = {0x1EB, 0x202, 0x205, 0x62, 0x7B, 0x7C, 0x5C, 0x5D, 0x5E, 0x5F, 0x114, 0x115} | set(range(0x262C, 0x2633))
# Chip registers our own code may write: screen data, screen select, reset, SVC priority
MAY_SET = {0x4001C01C, 0x40046024, 0x40046028}
# Before the gesture: read these stock variables, use our few bytes in the unused heap
MAY_READ_ASLEEP = {0, 0x18E, 0x171} | set(range(0x139E, 0x13B0)) | {0x137A}
IS_FREE = {0x205, 0x52, 0x20F, 0xB9, 0x27C}    # and, to open by itself, whether the screen is free
RSTST = 0x40060014
HEAP = range(0x2790, 0x2990)
STOCK_STACK = range(0x2990, 0x2D90)
SET_THEME = 8          # place in f98_setting_t
SCREEN = 30            # os.screen; the chosen line of screen n is at SCREEN + 1 + n
CLOCK_PAGE, MENU, EDIT, GAMES, PONG_MODE, ABOUT, PLAY = range(7)


def ok(name, good, info=""):
    global fails
    fails += not good
    print("%s  %s%s" % ("ok  " if good else "FAIL", name, "  (%s)" % info if info != "" else ""), flush=True)


def board(name, **kw):
    return Board(IMAGE[name], OUT, **kw)


def chord(b, ms=1700):
    b.key(FN, True)
    b.run(40)
    b.key(LCTRL, True)
    b.run(ms)
    b.key(LCTRL, False)
    b.run(40)
    b.key(FN, False)
    b.run(60)


def fn_knob(b):
    """Into the stock menu, or out of it"""
    b.key(FN, True)
    b.run(40)
    b.tap(KNOB)
    b.key(FN, False)
    b.run(40)


def long_push(b):
    b.key(KNOB, True)
    b.run(750)
    b.key(KNOB, False)
    b.run(60)


def ready(name, **kw):
    b = board(name, **kw)
    b.run(10600)
    return b


def opened(name, **kw):
    b = ready(name, **kw)
    if name not in AUTO:
        chord(b)
    b.run(600)
    return b


def same(a, b):
    return bytes(a.lcd) == bytes(b.lcd)


def diff(a, b):
    return int((a.rgb() != b.rgb()).any(axis=2).sum())


def is_open(b):
    """Stock leaves the screen alone while ours is open: nothing drawn by it for over a second."""
    n = b.get("lcd_stock")
    b.run(1200)
    return b.get("lcd_stock") == n


CODE = {}
for _v in VARIANTS + AUTO:
    IMAGE[_v], CODE[_v] = f98patch.patch(STOCK, ELF[_v])


def test_patcher():
    for v in VARIANTS + AUTO:
        lo, hi = CODE[v]
        d = f98patch.changes(STOCK, IMAGE[v])
        ok("patcher: %s changes the one call and %05x-%05x only" % (v, lo, hi - 1),
           all(CALL <= a and b <= CALL + 4 or lo <= a and b <= hi for a, b in d) and len(IMAGE[v]) == 0x40000)
    good, code = f98patch.patch(STOCK, ELF["square"])

    def refuses(f, *a):
        try:
            f(*a)
        except f98patch.Refused:
            return True
        return False

    bad = bytearray(STOCK)
    bad[0x5000] ^= 1
    ok("patcher: refuses another image, a short one, an already patched one",
       all(refuses(f98patch.patch, x, ELF["square"]) for x in (bytes(bad), STOCK[:-1], STOCK + b"\0", good, b"")))
    n = missed = 0
    spots = {x for _, a, b in MODEL.protected for x in (a, (a + b) // 2, b - 1)}
    spots |= {i for i in range(0, 0x40000, 509) if not code[0] <= i < code[1]} | {code[0] - 1, code[1]}
    for i in sorted(spots):
        if CALL <= i < CALL + 4:
            continue
        x = bytearray(good)
        x[i] ^= 0x10
        n += 1
        missed += not refuses(f98patch.check, STOCK, bytes(x), code)
    ok("patcher: the final check finds a changed byte anywhere outside our code", not missed, "%d places" % n)
    x = bytearray(good)
    x[CALL:CALL + 4] = f98patch.bl(CALL, 0x1000)
    ok("patcher: the final check wants the call to lead to our code", refuses(f98patch.check, STOCK, bytes(x), code))
    elf = ELF["square"]
    at = elf.find((0x19400).to_bytes(4, "little") * 2)  # virtual and physical address of the code
    wrong = [elf[:at] + t.to_bytes(4, "little") * 2 + elf[at + 8:]
             for t in (0, 0x100, 0x800, 0xF40, 0x18E6, 0x8000, 0x19000, 0x3FB00, 0x3FFF0, 0x20000000)]
    ok("patcher: refuses code for any other place, and damaged files",
       at > 0 and all(refuses(f98patch.patch, STOCK, w) for w in wrong + [b"", elf[:900], b"MZ" + elf[2:]]))
    src = open(os.path.join(HERE, "..", "f98patch.py")).read()
    ok("patcher: imports nothing that could reach a device",
       set(re.findall(r"^(?:import|from) (\S+)", src, re.M)) == {"argparse", "hashlib", "os", "struct", "sys", "tempfile", "typing"}
       and "/dev" not in src)
    p = os.path.join(OUT, "build", "exists.txt")
    open(p, "w").write("keep")
    r = subprocess.run([sys.executable, "-B", os.path.join(HERE, "..", "f98patch.py"), sys.argv[1],
                        os.path.join(OUT, "build", "square.elf"), p], capture_output=True, text=True)
    ok("patcher: never overwrites a file", r.returncode != 0 and open(p).read() == "keep")


def everyday(b):
    """Ordinary use, including Fn + left Ctrl for less than the gesture."""
    b.run(3500)        # the stock firmware reads no keys before about 2.6 seconds
    b.tap(A)
    b.turn(True)
    b.key(LCTRL, True)
    b.run(40)
    b.tap(B)
    b.key(LCTRL, False)
    b.run(7000)
    b.tap(KNOB)
    for i in range(6):
        b.tap((A, B, ENTER)[i % 3], 25, 25)
    b.turn(False)
    fn_knob(b)        # the stock menu
    b.run(400)
    menu = bytes(b.lcd)
    b.turn(True)
    b.turn(True)
    b.tap(KNOB)
    b.run(400)
    fn_knob(b)
    b.run(500)
    chord(b, 1200)
    b.run(1500)
    return menu


def test_same_before_gesture():
    base = board("stock")
    menu = everyday(base)
    base.picture(os.path.join(PIC, "stock-home.png"))
    writes = [(e[2], e[3]) for e in base.events(EV_FLASH)]
    for v in VARIANTS:
        b = board(v)
        m = everyday(b)
        f = [(e[2], e[3]) for e in b.events(EV_FLASH)]
        ok("%s: without the gesture everything is as in the stock firmware" % v,
           same(base, b) and m == menu and b.reports() == base.reports() and f == writes
           and b.get("patch_stray") == 0 and b.get("resets") == 0,
           "%d reports, %d flash steps, both screens" % (len(base.reports()), len(f)))
        late = max((abs(x[0] - y[0]) for x, y in zip(base.events(2), b.events(2))), default=0)
        ok("%s: reports leave at the same time" % v, late < 5, "at most %.1f ms apart" % late)


def test_start_rules():
    b = board("square")
    b.run(3000)
    chord(b, 2500)
    ok("the gesture does nothing in the first 10 seconds", b.get("patch_stray") == 0)
    b = board("square")
    b.key(ESC, True)
    b.run(5000)
    b.key(ESC, False)
    b.run(8000)
    chord(b, 2500)
    ok("Esc held for the first 5 seconds keeps it off", b.get("patch_stray") == 0)
    b = ready("square")
    b.key(A, True)
    chord(b, 2500)
    b.key(A, False)
    ok("a third key spoils the gesture", b.get("patch_stray") == 0)
    b.run(100)
    chord(b)
    ok("after that the gesture alone works", b.get("patch_stray") > 0)


def test_square():
    s, b = opened("stock"), opened("square")
    b.picture(os.path.join(PIC, "square-on.png"))
    p = b.rgb()
    r = p[35:99, 88:152].reshape(-1, 3)
    ok("square: a 64 x 64 square in one colour", (r == r[0]).all() and diff(s, b) > 3500)
    t = b.ms
    b.tap(A)
    ok("square: typing works", [d[2] for _, d in b.reports(t)] == [4, 0])
    t = b.ms
    b.turn(True)
    b.run(1500)
    s.run(b.ms - s.ms)
    ok("square: a turn of the knob removes it, without changing the volume", same(s, b) and b.reports(t) == [])
    b.picture(os.path.join(PIC, "square-off.png"))
    t = b.ms
    b.turn(True)
    ok("square: then the knob is the volume again", [d for _, d in b.reports(t)] == [b"\x03\xe9\0", b"\x03\0\0"])
    chord(b)
    ok("square: works a second time", (b.rgb()[35:99, 88:152].reshape(-1, 3) == r[0]).all())


def test_tour():
    """Through F98 OS with the knob."""
    s, b = ready("stock"), ready("f98os")
    snap = lambda n: b.picture(os.path.join(PIC, "f98os-%s.png" % n))
    for k in ("pass_max", "hook_max", "hook_busy_max"):
        b.set(k, 0)
    t = b.ms
    chord(b)
    b.run(400)
    snap("1-clock")
    ok("f98os: the gesture opens the clock, the stock drawing rests", is_open(b) and b.reports(t)[-1:] == [(1, bytes(8))])
    t = b.ms
    quiet = bytes(b.lcd)
    b.turn(True)
    b.turn(False)
    ok("f98os: on the clock the knob is still the volume",
       [d[1:] for _, d in b.reports(t)] == [b"\xe9\0", b"\0\0", b"\xea\0", b"\0\0"],
       " ".join(d.hex() for _, d in b.reports(t)))
    b.run(300)
    snap("1-volume")
    ok("f98os: and the clock shows that it was turned", bytes(b.lcd) != quiet)
    t = b.ms
    b.tap(KNOB)
    b.run(400)
    ok("f98os: a short push on the clock opens the menu, unseen by the computer", b.reports(t) == [])
    snap("1-pushed")
    long_push(b)
    b.run(600)
    t = b.ms
    long_push(b)
    b.run(600)
    snap("2-menu")
    menu = bytes(b.lcd)
    for _ in range(3):
        b.turn(True)
    b.run(400)
    ok("f98os: a long push opens the menu and turns move in it, unseen by the computer",
       b.reports(t) == [] and bytes(b.lcd) != menu)
    t = b.ms
    b.tap(A)
    b.key(LCTRL, True)
    b.run(40)
    b.tap(B)
    b.key(LCTRL, False)
    b.run(40)
    ok("f98os: typing in the menu", [(d[0], d[2]) for _, d in b.reports(t)] == [(0, 4), (0, 0), (1, 0), (1, 5), (1, 0), (0, 0)],
       " ".join(d.hex() for _, d in b.reports(t)))
    seen = {}
    for i in range(3, 15):  # every entry of the menu: in, look, back
        b.tap(KNOB)
        b.run(500)
        seen[i] = bytes(b.lcd)
        snap("menu-%02d" % (i + 1))
        long_push(b)
        b.run(300)
        b.turn(True)
        b.run(250)
    ok("f98os: menu entries open and close", len(set(seen.values())) >= 8, "%d different screens" % len(set(seen.values())))
    ok("f98os: no media key left the keyboard meanwhile", all(e == 1 for e, _ in b.reports(t)))
    t = b.ms
    chord(b)
    b.run(1500)
    s.run(b.ms - s.ms)
    ok("f98os: the gesture leads back to the unchanged stock screen", same(s, b), "%d pixels differ" % diff(s, b))
    snap("9-left")
    for x in (s, b):
        fn_knob(x)
        x.run(500)
    ok("f98os: and the stock menu works after it", same(s, b))


def core(b, at):
    return b.peek(elf_symbols(MAIN)["os"] + at)[0]


def go_line(b, screen, line):
    """Turn the knob until this line of a list is chosen."""
    for _ in range(40):
        d = line - core(b, SCREEN + 1 + screen)
        if not d:
            return
        b.turn(d > 0)
    raise RuntimeError("line %d of screen %d not reached" % (line, screen))


def go_menu(b):
    while core(b, SCREEN) != CLOCK_PAGE:
        long_push(b)
        b.run(500)
    long_push(b)
    b.run(500)


def to_theme(b, n):
    """Choose theme n in the menu, as a person would, and go back to the clock."""
    go_menu(b)
    for line in range(15):
        go_line(b, MENU, line)
        b.tap(KNOB)
        b.run(400)
        if core(b, SCREEN) == EDIT and core(b, 30 + 1 + PLAY + 1 + PLAY + 1) == SET_THEME:
            break
        long_push(b)
        b.run(400)
        if core(b, SCREEN) == CLOCK_PAGE:
            long_push(b)
            b.run(400)
    go_line(b, EDIT, n)
    b.tap(KNOB)
    b.run(400)
    long_push(b)
    b.run(700)
    return core(b, SET_THEME) == n and core(b, SCREEN) == CLOCK_PAGE


def test_kept():
    b = opened(MAIN)
    first = bytes(b.lcd)
    done = to_theme(b, 5)
    b.run(1500)
    ok("f98os: another theme changes the clock", done and bytes(b.lcd) != first)
    chord(b)
    b.run(500)
    chord(b)
    b.run(900)
    ok("f98os: the theme is kept while the keyboard has power", core(b, SET_THEME) == 5)


class Typist:
    """Presses and releases random letters at random times and knows what the computer must get."""

    KEYS = {(1, 3): 4, (6, 4): 5}

    def __init__(self, b, seed):
        self.b, self.rnd, self.since = b, random.Random(seed), b.ms
        self.want, self.down = [], []

    def step(self, ms):
        end = self.b.ms + ms
        while self.b.ms < end:
            k = self.rnd.choice(list(self.KEYS))
            if k in self.down:
                self.down.remove(k)
            else:
                self.down.append(k)
            self.b.key(k, k in self.down)
            self.want.append(frozenset(self.KEYS[x] for x in self.down))
            self.b.run(self.rnd.uniform(22, 90))

    def result(self):
        while self.down:
            k = self.down.pop()
            self.b.key(k, False)
            self.want.append(frozenset(self.KEYS[x] for x in self.down))
            self.b.run(40)
        got = [frozenset(d[2:]) - {0} for e, d in self.b.reports(self.since) if e == 1]
        return got == self.want, len(got)


def theme_run(n, **kw):
    b = opened(MAIN, **kw)
    good = to_theme(b, n)
    typed = Typist(b, n)
    typed.step(3000)           # on the clock
    b.picture(os.path.join(PIC, "theme-%02d-clock.png" % n))
    b.key(KNOB, True)          # opens the menu while typing
    typed.step(800)
    b.key(KNOB, False)
    typed.step(700)
    for i in range(12):        # turns move the list, so that it is drawn all the time
        b.turn(i % 5 != 4, 5, 0)
        typed.step(150)
    typed.step(500)
    in_menu = core(b, SCREEN) == MENU
    b.picture(os.path.join(PIC, "theme-%02d-menu.png" % n))
    typing, count = typed.result()
    fine = good and in_menu and typing and b.get("resets") == 0
    return n, fine, count, b.get("sp_low_patch"), b.get("sp_low_stock"), b.get("pass_max"), sorted(strays(b))


def themes(first, last):
    r = [theme_run(n) for n in range(first, last + 1)]
    ok("f98os: themes %d to %d of 0 to 18: clock and menu run, no key press lost or doubled" % (first, last), all(x[1] for x in r),
       "%d reports; bad: %s" % (sum(x[2] for x in r), [x[0] for x in r if not x[1]] or "none"))
    limits("themes", r)


def test_themes_a(): themes(0, 4)
def test_themes_b(): themes(5, 9)
def test_themes_c(): themes(10, 14)
def test_themes_d(): themes(15, 18)


def test_slow_flash():
    """The real flash makes the processor wait; how much is not known. Here one cycle per instruction."""
    r = [theme_run(n, slow=1) for n in (0, 11)]
    ok("f98os with a slow flash: no key press lost or doubled", all(x[1] for x in r),
       "%d reports, longest pass %.1f ms" % (sum(x[2] for x in r), max(x[5] for x in r) / MS))
    b = opened("f98os", slow=1)
    b.feature(MAGIC)
    ok("f98os with a slow flash: the updater is reached", b.run(200) == ROM)


def limits(what, r):
    y = elf_symbols(MAIN)
    top = y["stack_top"]
    used, stock = top - min(x[3] for x in r), RAM_END - min(x[4] for x in r)
    ok("%s: our stack stays under half" % what, used <= (top - y["stack_bottom"]) // 2, "%d of %d bytes" % (used, top - y["stack_bottom"]))
    ok("%s: the stock stack stays under 3/4" % what, stock <= 768, "%d of 1024 bytes" % stock)
    ok("%s: only the expected stock variables are written" % what, all(set(x[6]) <= MAY_WRITE | set(HEAP) for x in r),
       " ".join("%x" % i for i in sorted({i for x in r for i in x[6]} - set(HEAP))))


GAME = ("Blocks", "Pong", "Breakout", "3D maze")


def game_run(which, minutes, seed):
    b = opened(MAIN)
    go_menu(b)
    for line in range(8, 15):
        go_line(b, MENU, line)
        b.tap(KNOB)
        b.run(400)
        if core(b, SCREEN) == GAMES:
            break
        long_push(b)
        b.run(400)
        if core(b, SCREEN) == CLOCK_PAGE:
            long_push(b)
            b.run(400)
    go_line(b, GAMES, which)
    b.tap(KNOB)
    b.run(500)
    if which == 1:
        go_line(b, PONG_MODE, 1)
        b.tap(KNOB)
        b.run(500)
    started = core(b, SCREEN) == PLAY
    typed, rnd, looks = Typist(b, seed), random.Random(seed), set()
    end, n, others = b.ms + minutes * 60000, 0, 0
    while b.ms < end:
        x = rnd.random()
        if x < .75:
            b.turn(rnd.random() < .5, 5, 0)
        elif which != 1:
            b.key(KNOB, True)
            typed.step(60)
            b.key(KNOB, False)
        typed.step(rnd.choice((60, 150, 400)))
        n += 1
        if which and core(b, SCREEN) != PLAY:  # back into the same game
            others += 1
            if core(b, SCREEN) == GAMES:
                go_line(b, GAMES, which)
            b.tap(KNOB)
        if n % 20 == 0:
            if which and bytes(b.lcd) in looks:  # the game is over: once more
                b.tap(KNOB)
            looks.add(bytes(b.lcd))
        if n == 60:
            b.picture(os.path.join(PIC, "game-%s.png" % GAME[which].lower().replace(" ", "-")))
    typing, count = typed.result()
    fine = started and typing and len(looks) > n // 40 and b.get("resets") == 0 and core(b, SCREEN) in (PLAY, GAMES, PONG_MODE)
    return which, fine, count, b.get("sp_low_patch"), b.get("sp_low_stock"), b.get("pass_max"), sorted(strays(b)), core(b, SCREEN), len(looks), n, typing, others


def game(which, seed):
    name = GAME[which]
    r = game_run(which, 4, seed)
    ok("f98os: %s for 4 minutes with typing, no key press lost or doubled" % name, r[1], "%d reports, %d different of %d pictures" % (r[2], r[8], r[9] // 20))
    limits(name, [r])


def test_pong_modes():
    """Pong offers the three levels against the computer and nothing else."""
    b = opened(MAIN)
    go_menu(b)
    go_line(b, MENU, 11)
    b.tap(KNOB)
    b.run(500)
    go_line(b, GAMES, 1)
    b.tap(KNOB)
    b.run(500)
    chosen = SCREEN + 1 + PONG_MODE
    seen = {core(b, chosen)} if core(b, SCREEN) == PONG_MODE else set()
    for _ in range(9):
        b.turn(True)
        seen.add(core(b, chosen))
    b.run(400)
    b.picture(os.path.join(PIC, "pong-modes.png"))
    ok("f98os: Pong lists three levels, no two-player game", seen == {0, 1, 2}, str(sorted(seen)))


def test_blocks_a(): game(0, 1)
def test_blocks_b(): game(0, 2)
def test_blocks_c(): game(0, 3)
def test_pong_a(): game(1, 1)
def test_pong_b(): game(1, 2)
def test_pong_c(): game(1, 3)
def test_breakout_a(): game(2, 1)
def test_breakout_b(): game(2, 2)
def test_maze_a(): game(3, 1)
def test_maze_b(): game(3, 2)


def test_maze_speed():
    """Turning round must look like a movement: count the pictures of the maze in a second."""
    b = opened(MAIN)
    go_menu(b)
    go_line(b, MENU, 11)
    b.tap(KNOB)
    b.run(500)
    go_line(b, GAMES, 3)
    b.tap(KNOB)
    b.run(1000)
    rates = []
    for _ in range(4):
        for _ in range(2):
            b.turn(True, 5, 0)
        starts, before, at = [], np.frombuffer(b.lcd, "<u2").reshape(135, 240)[24:].copy(), 0
        t = b.ms
        while b.ms < t + 600:  # two quarter turns
            b.run(1)
            now = np.frombuffer(b.lcd, "<u2").reshape(135, 240)[24:].copy()
            rows = np.nonzero((now != before).any(1))[0]
            if len(rows):  # sent from top to bottom: further up again is the next picture
                if not starts or rows[0] < at - 40:
                    starts.append(b.ms)
                before, at = now, rows[0]
        rates.append((len(starts) - 1) * 1000 / (starts[-1] - starts[0]))
        b.run(600)
    b.picture(os.path.join(PIC, "maze-turned.png"))
    ok("f98os: the maze turns with at least 8 pictures a second", min(rates) >= 8, " ".join("%.0f" % x for x in rates))


def spin(b, pattern, ms):
    for right in pattern:
        b.turn(right, ms, 0)


def volumes(b, since):
    d = [x[1] for _, x in b.reports(since) if x[0] == 3]
    return d.count(0xE9), d.count(0xEA)


def knob_case(name, kw, ms):
    """Turn the knob on the clock and count the volume keys."""
    b = board(name, **kw)
    b.run(10600)
    if name == "f98os":
        chord(b, 2300)
        b.run(1000)
    rnd = random.Random(ms)
    got = []
    for pattern in ([True] * 15, [False] * 15):
        t = b.ms
        spin(b, pattern, ms)
        b.run(4000)
        got.append(volumes(b, t))
    # back and forth: clicks may cancel out before they are sent, the volume must be right
    pattern = [rnd.random() < .6 for _ in range(20)]
    t = b.ms
    spin(b, pattern, ms)
    b.run(4000)
    up, down = volumes(b, t)
    got.append(up - down - 2 * sum(pattern) + 20)
    return got == [(15, 0), (0, 15), 0], got


def test_knob_turns():
    slow = {"slow": 1, "spi_byte": 32}
    for what, kw, fast in (("normal passes", {}, (3, 5, 10, 30)), ("slow flash and slow screen", slow, (4, 6, 10, 30)),
                           ("every pass 3 ms longer", {"pass_extra": 3 * MS}, (5, 8, 20)),
                           ("every pass 6 ms longer", {"pass_extra": 6 * MS}, (9, 14, 40)),
                           ("every pass 12 ms longer", {"pass_extra": 12 * MS}, (18, 25, 60))):
        r = [knob_case("f98os", kw, ms) for ms in fast]
        ok("knob, open, %s: 15 up, 15 down, and 20 mixed clicks" % what, all(x[0] for x in r),
           "%s ms per contact: %s" % ("/".join(map(str, fast)), [x[1] for x in r]))
    for what, kw in (("normal passes", {}), ("slow", slow), ("3 ms longer", {"pass_extra": 3 * MS})):
        r = [[knob_case(n, kw, ms)[1] for ms in (4, 8, 25)] for n in ("stock", "f98os-closed")]
        near = all(abs(x[0] - y[0]) + abs(x[1] - y[1]) <= 1 for p, q in zip(*r) for x, y in zip(p[:2], q[:2]))
        ok("knob, closed, %s: as in the stock firmware" % what, near, "stock %s, ours %s" % ([p[:2] for p in r[0]], [p[:2] for p in r[1]]))


IMAGE["f98os-closed"] = IMAGE["f98os"]


def test_knob_menu():
    for what, kw in (("normal passes", {}), ("slow flash and slow screen", {"slow": 1, "spi_byte": 32}),
                     ("every pass 6 ms longer", {"pass_extra": 6 * MS}), ("every pass 12 ms longer", {"pass_extra": 12 * MS})):
        b = opened(MAIN, **kw)
        bad = []
        t = b.ms
        b.tap(KNOB, 200, 500)
        if core(b, SCREEN) != MENU:
            bad.append("short push")
        ms = 5 if "pass_extra" not in kw else 8 if kw["pass_extra"] == 6 * MS else 18
        for n, right in ((5, True), (3, False), (7, True), (4, False)):
            was = core(b, SCREEN + 1 + MENU)
            spin(b, [right] * n, ms)
            b.run(400)
            if core(b, SCREEN + 1 + MENU) - was != (n if right else -n):
                bad.append("%d clicks moved %d" % (n, core(b, SCREEN + 1 + MENU) - was))
        b.key(KNOB, True)
        b.run(900)
        b.key(KNOB, False)
        b.run(500)
        if core(b, SCREEN) != CLOCK_PAGE:
            bad.append("long push")
        ok("knob in the menu, %s: pushes and quick clicks" % what, not bad and not volumes(b, t)[0], ", ".join(bad))
    b = opened(MAIN)
    knob = C.c_uint8.in_dll(b.lib, "knob")
    t = b.ms
    for i in range(20):  # each contact bounces for 1.5 ms
        for bit in (1, 2):
            for _ in range(5):
                knob.value ^= bit
                b.run(.3)
            b.run(12)
    b.run(1500)
    ok("knob with bouncing contacts: no click lost or doubled", volumes(b, t) == (20, 0), str(volumes(b, t)))


def test_knob_rest():
    """The knob may rest with both contacts alike or, as far as we know the first F98 Pro, with them different."""
    if not emu.is_first():
        return
    for rest in (0, 1, 2, 3):
        b = board(MAIN)
        knob = C.c_uint8.in_dll(b.lib, "knob")
        knob.value = rest
        b.run(11000)
        ring, at, got = (0, 1, 3, 2), (0, 1, 3, 2).index(rest), []
        for way, n in ((1, 7), (-1, 5), (1, 1), (-1, 3)):
            t = b.ms
            for _ in range(n):
                for _ in range(2):
                    at = (at + way) % 4
                    knob.value = ring[at]
                    b.run(9)
                b.run(30)
            b.run(900)
            got.append(volumes(b, t) == ((n, 0) if way > 0 else (0, n)))
        at = (at + 1) % 4
        knob.value = ring[at]          # half a click and back
        b.run(20)
        at = (at - 1) % 4
        knob.value = ring[at]
        t = b.ms
        b.run(900)
        ok("knob resting at %d: every click counts once, half a click never" % rest, all(got) and volumes(b, t) == (0, 0), str(got))


def open_time(b, until):
    """When F98 OS opened, in ms after power-on, or None"""
    b.run(300)  # until the start code has cleared the RAM
    while b.ms < until:
        if b.peek(0x20002790)[0] == 3:
            return b.ms
        b.run(5)


def magic(b):
    b.feature(MAGIC)
    return b.run(200) == ROM and b.regs[15] == 0x1FFF0301


def test_auto_start():
    s, b = board("stock"), board(MAIN)
    b.run(900)
    rd, wr = touched(b)
    ok("auto: in the first second nothing but our few bytes and the stock stack is written, no chip register touched",
       wr <= set(HEAP) | set(STOCK_STACK) and rd - set(HEAP) - set(STOCK_STACK) <= MAY_READ_ASLEEP
       and b.get("patch_pern") == b.get("patch_rdn") == 0)
    at = open_time(b, 9000)
    ok("auto: after power-on it opens by itself, as soon as the screen is free", at and 900 < at < 2500, "after %.2f s" % (at / 1000 if at else -1))
    b.run(1200)
    b.picture(os.path.join(PIC, "auto-start.png"))
    t = b.ms
    b.run(2000)
    b.tap(A)
    ok("auto: typing works", [d[2] for _, d in b.reports(t)] == [4, 0])
    b.run(8000)
    chord(b)
    b.run(12000)
    s.run(b.ms - s.ms)
    ok("auto: the gesture closes it for good, and the stock screen is unchanged", same(s, b), "%d pixels differ" % diff(s, b))
    chord(b)
    b.run(300)
    ok("auto: and opens it again", b.peek(0x20002790)[0] == 3)
    b = board(MAIN)
    b.key(ESC, True)
    b.run(3500)
    b.key(ESC, False)
    b.run(12000)
    chord(b)
    ok("auto: Esc held from the start keeps it off", b.get("patch_stray") == 0)
    b = board(MAIN)
    b.run(4000)
    b.key(ESC, True)
    b.run(1300)
    b.key(ESC, False)
    b.run(9000)
    s = board("stock")
    s.run(4000)
    s.tap(ESC, 1300)
    s.run(b.ms - s.ms)
    ok("auto: Esc held later in the first 10 s closes it", b.peek(0x20002790)[0] == 1 and same(s, b))


def test_auto_guards():
    b = board(MAIN)
    b.run(5000)
    b.lib.warm(2)
    t = b.ms
    at = open_time(b, t + 15000)
    ok("auto: a restart soon after opening: by itself again, after 10 s", at and at - t >= 10000)
    b.run(3000)
    b.lib.warm(2)
    t = b.ms
    ok("auto: twice in a row: not by itself any more", open_time(b, t + 40000) is None)
    chord(b)
    b.run(500)
    ok("auto: but by the gesture", b.peek(0x20002790)[0] == 3)
    b.run(61500)
    b.lib.warm(2)
    t = b.ms
    at = open_time(b, t + 15000)
    ok("auto: opened by hand and fine for a minute: by itself again, 10 s after a restart", at and at - t >= 10000,
       "%.1f s" % ((at or t) / 1000 - t / 1000))
    b.run(61500)
    b.lib.restart()
    t = b.ms
    at = open_time(b, t + 15000)
    ok("auto: after switching off and on early again, also when the RAM kept its content", at and at - t < 2500)
    for v, kind in (("crash-auto", "hard fault"), ("hang-auto", "watchdog")):
        b = board(v)
        b.run(1000)
        b.run(60000)
        e = [x[0] for x in b.events(5) if x[2] in (1, 2)]
        ok("auto, %s: two restarts and no more, 10 s apart" % kind, b.get("resets") == 2 and e[1] - e[0] >= 10000, str(e))
        ok("auto, %s: then the updater is reached" % kind, magic(b))
        b = board(v)
        b.run(35000)
        chord(b, 2500)
        b.run(30000)
        ok("auto, %s: the gesture may crash it again, still no loop" % kind, b.get("resets") == 3)
    for mode, word in enumerate(("as documented", "", "always 0", "never cleared")):
        if mode == 1:
            continue
        for v in ("crash-auto", "hang-auto"):
            b = board(v, ram_lost=1, rst_mode=mode)
            b.run(45000)
            e = [x[0] for x in b.events(5) if x[2] in (1, 2)]
            gaps = [y - x for x, y in zip(e, e[1:])]
            got = []
            for i in range(3):  # the updater in the window after the first, second and third restart
                q = board(v, ram_lost=1, rst_mode=mode)
                q.run(e[i] + 3000)
                got.append(magic(q))
            ok("auto, %s, RAM lost at every restart, reset flags %s: 10 s for the updater each time" % (v, word),
               min(gaps) >= 10000 and all(got) and (mode == 0 or e[0] >= 10000),
               "restarts at %s s" % ", ".join("%.1f" % (x / 1000) for x in e))
    # the worst imaginable: RAM lost, and the chip calls every restart a power-on
    b = board("crash-auto", ram_lost=1, rst_mode=1)
    b.run(12000)
    e = [x[0] for x in b.events(5) if x[2] in (1, 2)]
    got = []
    for k in (0, 1, 4):
        for ms in (150, 300, 600, 1000, 1300):
            q = board("crash-auto", ram_lost=1, rst_mode=1)
            q.run(e[k] + ms)
            q.feature(MAGIC)
            got.append((ms, q.run(150) == ROM))
    print("numbers: RAM lost and every restart flagged as power-on: restarts every %.2f s; magic packet accepted when sent %s ms after a restart"
          % ((e[1] - e[0]) / 1000, ", ".join(sorted({str(m) for m, g in got if all(y for x, y in got if x == m)}, key=int))))


def test_auto_return():
    """Cable pulled soon after opening, and the stock firmware taking the screen for a while."""
    b = board(MAIN)
    b.run(6000)
    b.lib.restart()  # off and on, the RAM kept its content
    t = b.ms
    at = open_time(b, t + 15000)
    ok("return: off and on 3 s after opening: opens by itself", at and at - t >= 10000, "%.1f s" % (((at or t) - t) / 1000))
    b.run(21500)
    b.lib.restart()
    t = b.ms
    at = open_time(b, t + 15000)
    ok("return: and early again after 20 good seconds", at and at - t < 2500)
    b = board(MAIN)
    b.run(12000)
    fn_knob(b)
    b.run(1000)
    was = b.peek(0x20002790)[0]
    fn_knob(b)
    b.run(4000)
    ok("return: after the stock menu was left", was == 2 and b.peek(0x20002790)[0] == 3)
    b.ram[0x205] = 0x0E
    b.run(500)
    was = b.peek(0x20002790)[0]
    b.ram[0x205] = 1
    b.run(500)
    soon = b.peek(0x20002790)[0]
    b.run(3000)
    ok("return: after another page of the stock firmware, not at once", was == soon == 2 and b.peek(0x20002790)[0] == 3)
    chord(b)
    b.run(20000)
    ok("return: not when the owner closed it", b.peek(0x20002790)[0] == 2)


def test_auto_busy():
    b = board(MAIN)
    b.run(3000)
    chord(b)
    b.lib.warm(2)          # so that it would open after 10 s
    b.run(5000)
    fn_knob(b)
    b.run(200)
    s = board("stock")
    s.run(b.ms - 5000)
    s.lib.warm(2)
    s.run(5000)
    fn_knob(s)
    s.run(200)
    b.run(9000)
    s.run(9000)
    ok("auto: not while the stock menu is open", b.peek(0x20002790)[0] == 2 and same(s, b))
    fn_knob(b)
    b.run(300)
    ok("auto: but when it is left", b.peek(0x20002790)[0] == 3)
    for what, at, v in (("an upload page", 0x205, 0x0E), ("a transfer", 0xB9, 1)):
        b = board(MAIN)
        b.run(3000)
        chord(b)
        b.lib.warm(2)
        b.run(9900)
        b.ram[at] = v
        waited = early = 0
        for _ in range(140):  # the stock firmware gives up a silent transfer by itself, in under a second
            b.run(5)
            state = b.peek(0x20002790)[0]
            waited += b.ram[at] == v and state == 2
            early += b.ram[at] == v and state == 3
        b.ram[at] = 1 if at == 0x205 else 0
        b.run(300)
        ok("auto: not during %s, only after it" % what, waited > 1 and not early and b.peek(0x20002790)[0] == 3,
           "held back for %d ms after the 10 s" % (waited * 5))


def test_auto_small_ram():
    for size in (0x3000, 0x4000, 0x6000, 0x8000):
        for mode, word in enumerate(("faults", "mirrors", "reads 0")):
            enough = 0x20000000 + size >= elf_symbols(MAIN)["stack_top"]
            b = Board(IMAGE[MAIN], OUT, ram=(size, mode))
            b.run(30000)
            want = 2 if not enough and mode == 0 else 0  # two tries, 10 s apart, see MAX_FAILS
            t = b.ms
            b.tap(A)
            good = [d[2] for _, d in b.reports(t)] == [4, 0]
            ok("auto: RAM up to %08x, beyond it %s: %s" % (0x20000000 + size, word, "opens" if enough else "stays closed"),
               b.get("resets") == want and (b.peek(0x20002790)[0] == 3) == enough and good and magic(b), "%d restarts" % b.get("resets"))


def strays(b):
    return {emu.unplace(i) for i, x in enumerate((C.c_uint8 * 0x2D90).in_dll(b.lib, "stray_map")) if x}


def touched(b):
    t = (C.c_uint8 * 32768).in_dll(b.lib, "touched")
    return {emu.unplace(i) for i, x in enumerate(t) if x & 1}, {emu.unplace(i) for i, x in enumerate(t) if x & 2}


def test_asleep():
    """Everything our code touches before the gesture."""
    for name in ("f98os", "square"):
        b = board(name)
        everyday(b)
        rd, wr = touched(b)
        rd -= set(STOCK_STACK)
        wr -= set(STOCK_STACK)
        ours = [x for x in rd | wr if x in HEAP]
        ok("%s asleep: writes only our bytes in the unused heap and its stack frame" % name, wr <= set(HEAP), "%x-%x" % (min(ours), max(ours)))
        ok("%s asleep: reads only the stock tick and key table besides" % name, rd - set(HEAP) <= MAY_READ_ASLEEP)
        ok("%s asleep: touches no RAM above the stock firmware's, no chip register" % name,
           max(rd | wr) < 0x2D90 and b.get("patch_pern") == b.get("patch_rdn") == 0)
        ok("%s asleep: never leaves the stock stack" % name, b.get("sp_low_patch") == 0x20008000)
        q = board("stock")
        everyday(q)
        deep, was, own = (RAM_END - x for x in (b.get("sp_low_stock"), q.get("sp_low_stock"), b.get("sp_patch_on_stock")))
        # The stock firmware of the first keyboard goes less deep by itself, that of 1.20 least; 1024 bytes are there
        spare = 32 if emu.is_first() else 40 if MODEL.word_sum == "4ACA" else 0
        ok("%s asleep: the stock stack gets no deeper" % name, deep <= was + spare and own < was, "%d of 1024 bytes, stock alone %d, ours at most %d" % (deep, was, own))
    # the stock firmware itself never uses the heap: fill it after start-up, and look later
    b = board("stock")
    b.run(400)
    for i in HEAP:
        b.ram[i] = 0xA5
    everyday(b)
    b.feature(bytes(64))
    b.run(200)
    ok("stock: never touches its heap after start-up", all(b.ram[i] == 0xA5 for i in HEAP))
    low = 0x20000000 + emu.place(0x2790)
    n = [i for i in range(0, 0x19400, 4) if low <= int.from_bytes(STOCK[i:i + 4], "little") < low + 0x200]
    ok("stock: no address of the heap is in its code, except where the start code sets it up", n == ([0x7FAC, 0x117C4] if emu.is_first() else [0x131E8] if MODEL.word_sum == "4ACA" else [0x131AC])  # 117C4 is two instructions, not an address
      , " ".join("%x" % x for x in n))


def small_ram(size):
    """The chip may have less RAM than hoped. Missing RAM faults, shows the lower RAM again, or reads 0."""
    def magic(b):
        b.feature(MAGIC)
        return b.run(200) == ROM and b.regs[15] == 0x1FFF0301

    want = ready("stock")
    if True:
        for mode, word in enumerate(("faults", "mirrors", "reads 0")):
            enough = 0x20000000 + size >= elf_symbols("f98os")["stack_top"]
            bad = []
            for gesture in (False, True):
                b = Board(IMAGE["f98os"], OUT, ram=(size, mode))
                b.run(10600)
                if not same(b, want) or b.get("resets"):
                    bad.append("start")
                if gesture:
                    chord(b)
                    b.run(1500)
                    if (b.get("lcd_stock") and b.get("sp_low_patch") < 0x20008000) != enough:
                        bad.append("opened wrongly")
                    if b.get("resets") != (0 if enough or mode else 1):
                        bad.append("%d restarts" % b.get("resets"))
                    b.run(12000)
                    if not enough:
                        n = b.get("resets")
                        chord(b)
                        b.run(500)
                        s = ready("stock")
                        for x in (s,):
                            chord(x)
                        s.run(b.ms - s.ms)
                        if not mode:  # missing RAM that faults: one restart for each gesture, never by itself
                            n += 1
                            b.run(12000)
                            s.run(12000)
                        if b.get("resets") != n or not same(s, b):
                            bad.append("second gesture")
                t = b.ms
                b.tap(A)
                if [d[2] for _, d in b.reports(t)] != [4, 0]:
                    bad.append("typing")
                if not magic(b):
                    bad.append("magic")
            ok("RAM up to %08x, beyond it %s: stock runs, updater reached, F98 OS %s" % (0x20000000 + size, word, "opens" if enough else "stays off"),
               not bad, ", ".join(bad))


def test_small_ram_12k(): small_ram(0x3000)
def test_small_ram_16k(): small_ram(0x4000)
def test_small_ram_24k(): small_ram(0x6000)
def test_small_ram_32k(): small_ram(0x8000)


def test_handover():
    b, s = opened(MAIN), ready("stock")
    for x in (s, b):
        x.run(14000 - x.ms)
        fn_knob(x)
        x.run(1200)
    ok("f98os: Fn + knob gives the screen to the stock menu", same(s, b), "%d pixels differ" % diff(s, b))
    b = opened("f98os")
    b.ram[0x205] = 0x0D
    b.run(50)
    n = b.get("patch_stray")
    b.run(1000)
    ok("f98os: gives way to the stock test page", b.get("patch_stray") == n)
    b = opened("f98os")
    b.ram[0xB9] = 1  # the computer is storing a picture
    b.run(20)
    n = b.get("lcd_pixels")
    b.run(1000)
    ok("f98os: draws nothing while the computer stores something", b.get("lcd_pixels") == n)


def q0(ms):
    b = board(MAIN)
    b.run(ms)
    return b


def test_updater():
    def magic(b):
        b.feature(MAGIC)
        return b.run(200) == ROM and b.regs[15] == 0x1FFF0301

    ok("updater: reaches the ROM in the stock firmware", magic(ready("stock")))
    for v in VARIANTS:
        b = board(v)
        b.run(700)
        ok("updater: %s, just after plugging in" % v, magic(b))
        ok("updater: %s, before the gesture" % v, magic(ready(v)))
    n = good = 0
    ok("updater: the final image, just after power-on", magic(q0(700)))
    ok("updater: the final image, opened by itself", magic(q0(2500)) and magic(q0(12000)))
    for v, ms in [("square", 0), ("f98os", 0)] + [("f98os", x) for x in (3.1, 7.7, 40, 121, 333)]:
        b = ready(v)
        b.key(FN, True)
        b.key(LCTRL, True)
        b.run(1540 + ms)
        n += 1
        good += b.get("patch_stray") > 0 and magic(b)
    ok("updater: while ours is open and drawing", good == n, "%d moments" % n)
    b = ready("hang")
    b.key(FN, True)
    b.key(LCTRL, True)
    b.run(1600)
    p = b.get("passes")
    b.run(50)
    ok("updater: while our code hangs for good", b.get("passes") == p and b.get("resets") == 0 and magic(b))


def test_failures():
    for v, kind, why in (("hang", 1, "watchdog"), ("crash", 2, "hard fault")):
        b = ready(v)
        s = ready("stock")
        chord(b, 2400)
        ok("%s: ends in a restart by the %s" % (v, why), b.get("resets") == 1 and b.get("last_reset_kind") == kind)
        b.run(12000)
        s.run(b.ms - s.ms)
        ok("%s: the stock firmware is back" % v, same(s, b))
        b.run(62000)
        ok("%s: and nothing restarts by itself" % v, b.get("resets") == 1)
        chord(b, 2500)
        ok("%s: only the gesture tries again" % v, b.get("resets") == 2)
        b.run(5000)
        t = b.ms
        b.tap(A)
        ok("%s: typing works" % v, [d[2] for _, d in b.reports(t)] == [4, 0])
    b = opened("f98os")
    at = elf_symbols("f98os")["stack_bottom"] & 0x7FFF
    for i in range(4):
        b.ram[at + i] = 0
    b.run(50)
    ok("f98os: an overrun stack is noticed and ends in a restart", b.get("resets") == 1 and b.get("last_reset_kind") == 2)
    b.run(12000)
    shut = not is_open(b)
    chord(b)
    b.run(600)
    ok("f98os: closed after a crash, and the gesture opens it again", shut and is_open(b) and b.get("resets") == 1)
    b = opened("f98os")
    b.run(62000)
    m = elf_symbols("f98os")["mark"]
    ok("f98os: after 20 s the crash mark is cleared", b.peek(m, 8) == bytes(8))


def elf_symbols(v):
    r = subprocess.run(["llvm-nm", os.path.join(OUT, "build", v + ".elf")], capture_output=True, text=True, check=True)
    return {x.split()[2]: emu.symbol(int(x.split()[0], 16)) for x in r.stdout.splitlines() if len(x.split()) == 3}


def test_typing_speed():
    """The time from a key going down to its report, stock against open menu and animation."""
    out = {}
    for name in ("stock", "f98os"):
        b = ready(name)
        if name == "f98os":
            chord(b)
            long_push(b)
        b.run(20000 - b.ms)
        d = []
        for i in range(60):
            b.run(37 + i % 11 + i / 7)
            if name == "f98os" and i % 6 == 0:
                b.turn(True, 5, 0)
            t = b.ms
            b.key(A, True)
            b.run(30)
            e = [x[0] for x in b.events(2, t) if x[2] & 255 == 1]
            d.append(e[0] - t if e else 999)
            b.key(A, False)
            b.run(30)
        out[name] = d
    a, b = out["stock"], out["f98os"]
    ok("typing: every key press arrives, hardly later than in the stock firmware", max(b) < 30 and sum(b) / 60 < sum(a) / 60 + 3,
       "key to report %.1f ms on average, %.1f at most; stock %.1f and %.1f" % (sum(b) / 60, max(b), sum(a) / 60, max(a)))


def test_measure():
    b = opened(MAIN)
    per = (C.c_uint32 * 64).in_dll(b.lib, "patch_per")
    got = set(per[:b.get("patch_pern")])
    ok("f98os: writes only the chip registers it should", got <= MAY_SET | {RSTST}, " ".join("%x" % x for x in sorted(got)))
    ok("stock code never touches our RAM", b.get("foreign_reads") == b.get("foreign_writes") == 0)
    y = elf_symbols("f98os")
    print("numbers: RAM %08x-%08x" % (y["data_start"], y["stack_top"]))
    for name in ("stock", "f98os"):
        q = ready(name)
        n, t = q.get("passes"), q.ms
        q.run(5000)
        print("numbers: %s, no gesture: %.0f cycles per pass on average" % (name, (q.ms - t) * MS / (q.get("passes") - n)))
    for what in ("clock", "menu"):
        q = opened("f98os")
        for k in ("pass_max", "hook_max", "hook_busy_max"):
            q.set(k, 0)
        if what == "menu":
            long_push(q)
            q.run(500)
        n, t = q.get("passes"), q.ms
        q.run(5000)
        print("numbers: f98os, %s: %.0f cycles per pass on average, %d at most; our part %d at most, %d with interrupts"
              % (what, (q.ms - t) * MS / (q.get("passes") - n), q.get("pass_max"), q.get("hook_max"), q.get("hook_busy_max")))


def job(name):
    global fails
    fails = 0
    out = io.StringIO()
    t = time.time()
    with contextlib.redirect_stdout(out):
        try:
            globals()[name]()
        except Exception as e:  # a dead board is a failed test, not a failed run
            ok(name, False, repr(e))
    return "%s (%.0f s)" % (name, time.time() - t), out.getvalue(), fails


if __name__ == "__main__":
    from emu import library
    library(OUT)
    jobs = sorted((n for n in globals() if n.startswith("test_") and (len(sys.argv) < 4 or n[5:] in sys.argv[3:])),
                  key=lambda n: ("blocks" not in n and "pong" not in n and "breakout" not in n and "maze" not in n and "themes" not in n, n))
    total = 0
    with multiprocessing.Pool() as pool:
        for name, text, bad in pool.imap_unordered(job, jobs):
            print("== %s\n%s" % (name[5:], text), end="", flush=True)
            total += bad
    print("%d failed" % total if total else "all passed")
    sys.exit(total != 0)
