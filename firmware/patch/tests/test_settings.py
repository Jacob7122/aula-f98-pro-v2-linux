#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Lights, sleep and saved settings (settings.c) in the emulator.

    python3 test_settings.py stock.bin output-folder [name ...]

Lives next to emu.py, usbcmd.py and board.c. The output folder holds build/f98os-auto.elf."""
import contextlib
import io
import multiprocessing
import os
import random
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import emu  # noqa: E402
import f98patch  # noqa: E402
import usbcmd as usb  # noqa: E402
from emu import C, ESC, EV_FLASH, FN, KNOB, LCTRL, MAGIC, ROM, Board, library  # noqa: E402

STOCK = open(sys.argv[1], "rb").read()
emu.use(STOCK)
OUT = os.path.abspath(sys.argv[2])
ELF = os.path.join(OUT, "build", "f98os-auto.elf")
IMAGE, CODE = f98patch.patch(STOCK, open(ELF, "rb").read())
SYM = {}
for _l in subprocess.run(["llvm-nm", ELF], capture_output=True, text=True, check=True).stdout.splitlines():
    _p = _l.split()
    if len(_p) == 3:
        SYM.setdefault(_p[2], emu.symbol(int(_p[0], 16)))
OS, KEPT, TODO = SYM["os"], SYM["kept"], SYM.get("w.0", SYM.get("w"))
OWN = (0x3C000, 0x3D000)
POWER = 5
EFFECT, BRIGHT, SPEED, COLOR, WAY, SLEEP, OSMODE, SLOT, THEME, SCREENLIGHT, CLOCK, PONG = range(12)
LINE = {EFFECT: 0, COLOR: 1, BRIGHT: 2, SPEED: 3, WAY: 4, THEME: 5, CLOCK: 7, SLEEP: 9}
HOME, MENU, EDIT = range(3)
COLORS = [None, (255, 0, 0), (255, 90, 0), (255, 200, 0), (0, 255, 0), (0, 255, 220), (0, 60, 255), (150, 0, 255), (255, 40, 140), (255, 255, 255)]
A, F6 = (1, 3), (6, 0)  # Fn + F6: brighter
fails = 0


def ok(name, good, info=""):
    global fails
    fails += not good
    print("%s  %s%s" % ("ok  " if good else "FAIL", name, "  (%s)" % (info,) if info != "" else ""), flush=True)


def pages(b):
    """1 KB pages erased or written since the last power-on, with times"""
    return [(t, (a & 0xFFFFF) & ~1023, a >> 28 == 1) for t, _, a, _, _ in b.events(EV_FLASH) if a >> 28 in (1, 2)]


BOARDS = []


def boot(rom=IMAGE, ms=3000, **kw):
    b = Board(rom, OUT, **kw)
    b.first = bytes(rom)
    BOARDS.append(b)
    b.run(ms)
    return b


def again(b, ms=3000, seed=77, rom=None):
    """Power off and on again"""
    check_writes(b)
    if rom:
        C.memmove(b.rom, bytes(rom), len(rom))
    b.set("cut_at", 0)
    b.lib.power_on(seed)
    b.keys[:] = [0] * 18
    b.first = bytes(b.rom)
    b.run(ms)


bad_writes = []


def check_writes(b):
    """No write in the first 10 s, and nothing but the five pages changed, whatever else a test does"""
    allowed = {0x8000, 0x9000, 0x9800, *OWN}
    now = bytes(b.rom)
    changed = {i & ~1023 for i in range(0, len(now), 1024) if now[i:i + 1024] != b.first[i:i + 1024]}
    if changed - allowed:
        bad_writes.append("changed " + " ".join("%05x" % x for x in changed - allowed))
    early = [(t, p) for t, p, _ in pages(b) if t < 10000]
    if early and not getattr(b, "may_early", False):
        bad_writes.append("early %r" % early[:2])
    if b.get("resets"):
        bad_writes.append("%d resets" % b.get("resets"))
    if b.get("overprogrammed"):
        bad_writes.append("programmed twice")


def core(b, at):
    return b.peek(OS + at)[0]


def line_to(b, screen, n):
    for _ in range(60):
        d = n - core(b, 31 + screen)
        if not d:
            return
        b.turn(d > 0, 8, 20)
    raise RuntimeError("line not reached")


def edit(b, key):
    """Open a setting from anywhere in the clock or the menu"""
    if core(b, 30) == HOME:
        b.tap(KNOB)
        b.run(400)
    line_to(b, MENU, LINE[key])
    b.tap(KNOB)
    b.run(400)
    if core(b, 30) != EDIT or core(b, 45) != key:
        raise RuntimeError("setting %d did not open" % key)


def push(b):
    b.tap(KNOB)
    b.run(400)


def back(b):
    b.key(KNOB, True)
    b.run(750)
    b.key(KNOB, False)
    b.run(400)


def choose(b, key, value):
    edit(b, key)
    line_to(b, EDIT, value)
    push(b)


def settle(b, ms=20000):
    """Until everything is written"""
    end = b.ms + ms
    b.run(2300)
    while b.peek(TODO)[0] and b.ms < end:
        b.run(200)
    return not b.peek(TODO)[0]


def own(rom):
    """Newest own block, read by this independent reader"""
    best = None
    for p in OWN:
        if rom[p:p + 8] != b"F98SAVE1":
            continue
        for at in range(p + 16, p + 1024, 48):
            r = rom[at:at + 48]
            c = 0xFFFF
            for x in r[:46]:
                c ^= x << 8
                for _ in range(8):
                    c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
            if r[4] and r[4] <= 41 and r[:4] != b"\xff" * 4 and c == int.from_bytes(r[46:], "little"):
                q = int.from_bytes(r[:4], "little")
                if best is None or q > best[0]:
                    best = q, r[5:5 + r[4]], at
    return best


# ---- Lights ------------------------------------------------------------------

def lights(key, values, first=None):
    """Turn through all values: each time the stock variables must be as after the USB command."""
    b, s = boot(), boot(STOCK, 6000)
    s.may_early = True
    if first is not None:
        choose(b, EFFECT, first)
    now = dict(effect=11, rgb=(0, 0, 0), rainbow=1, bright=4, speed=3, way=0)
    if first is not None:
        now["effect"] = first
        usb.store(s, 0x13, usb.light(**now))
    start, begin = dict(now), usb.state(b)
    edit(b, key)
    wrong = []
    for v in values:
        line_to(b, EDIT, v)
        if key == EFFECT:
            now["effect"] = v
        elif key == COLOR:
            now["rgb"], now["rainbow"] = COLORS[v] or (0, 0, 0), int(not v)
        else:
            now[{BRIGHT: "bright", SPEED: "speed", WAY: "way"}[key]] = v
        p = bytearray(usb.light(**now))
        if not now["effect"]:  # the menu keeps the rest while the light is off
            p[1:12] = bytes((*now["rgb"], 0, 0, 0, 0, now["rainbow"], now["bright"], now["speed"], now["way"]))
        usb.store(s, 0x13, p)
        x, y = usb.state(b), usb.state(s)
        if now == start:  # back where it began: exactly as it was
            y = begin
        if x != y:
            wrong.append((v, {k: (x[k], y[k]) for k in x if x[k] != y[k]}))
    ok("lights: every value of setting %d gives the stock state of the USB command" % key, not wrong, wrong[:3] or len(values))
    before = [p for _, p, _ in pages(b)]
    push(b)
    done = settle(b)
    ok("lights: nothing written while turning; then the same bytes in flash as after USB 13h and F0",
       not before and done and b.peek(0x9800, 16) == s.peek(0x9800, 16) and b.peek(0x8000, 0x12) == s.peek(0x8000, 0x12),
       [b.peek(0x9800, 16).hex(), s.peek(0x9800, 16).hex(), b.peek(0x8000, 18).hex(), s.peek(0x8000, 18).hex()] if done else "not done")
    x = usb.state(b)
    leds = b.peek(0x20001B6C, 3 * 126)
    again(b)
    y = usb.state(b)
    ok("lights: the same after a restart", x == y, {k: (x[k], y[k]) for k in x if x[k] != y[k]} or "")
    t = boot(STOCK[:0x7000] + bytes(b.rom)[0x7000:0xB000] + STOCK[0xB000:], 6000)
    y = usb.state(t)
    ok("lights: ... also without F98 OS", all(x[k] == y[k] for k in x if k not in ("rec",)) and x["rec"][2:] == y["rec"][2:],
       {k: (x[k], y[k]) for k in x if x[k] != y[k]} or "")
    del leds


def test_effects_a(): lights(EFFECT, [10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 1])
def test_effects_b(): lights(EFFECT, [12, 13, 14, 15, 16, 17, 18, 19])
def test_effect_off(): lights(EFFECT, [1, 0])
def test_colors(): lights(COLOR, list(range(1, 10)) + [0, 1, 2])
def test_bright(): lights(BRIGHT, [5, 4, 3, 2, 1, 0, 1])
def test_speed(): lights(SPEED, [2, 1, 0, 1, 2, 3, 4, 5])
def test_way_10(): lights(WAY, [1, 0, 1], 10)
def test_way_11(): lights(WAY, [1, 0, 1], 11)
def test_way_19(): lights(WAY, [1, 0, 1], 19)


def test_sleep():
    b, s = boot(ms=9000), boot(STOCK, 6000)
    s.may_early = True
    wrong = []
    for v in (3, 0, 1, 2, 1):
        choose(b, SLEEP, v)
        b.run(300)
        shown = core(b, SLEEP)
        settle(b)
        usb.store(s, 0x17, usb.options(s, v), f0=False)
        s.run(300)
        x, y = usb.state(b), usb.state(s)
        if x != y or shown != v or core(b, SLEEP) != v:
            wrong.append((v, shown, x, y))
    ok("sleep: each value as after the USB command", not wrong, wrong[:1] or "")
    ok("sleep: stored", b.peek(0x9006)[0] == 1 and b.peek(0x9000, 6) == STOCK[0x9000:0x9006])
    again(b)
    ok("sleep: the same after a restart", usb.state(b)["sleep"] == "01" and core(b, SLEEP) == 1)


def test_reading():
    """Changes from elsewhere show up in the menu and are not overruled at the next start."""
    b = boot(ms=4000)
    b.may_early = True
    usb.store(b, 0x13, usb.light(5, (250, 10, 5), 0, 2, 4, 0))
    usb.store(b, 0x17, usb.options(b, 3))
    b.run(400)
    ok("reading: USB lights and sleep appear in F98 OS", [core(b, k) for k in (EFFECT, BRIGHT, SPEED, COLOR, SLEEP)] == [5, 2, 4, 1, 3])
    x = usb.state(b)
    settle(b)
    b.may_early = True
    again(b)
    y = usb.state(b)
    ok("reading: USB lights survive the next start (stock alone loses them)", x == y, {k: (x[k], y[k]) for k in x if x[k] != y[k]} or "")
    b.key(FN, True)
    b.run(60)
    b.tap(F6)
    b.key(FN, False)
    b.run(400)
    ok("reading: an Fn light key shows up", b.peek(0x20000165)[0] == 3 and core(b, BRIGHT) == 3, core(b, BRIGHT))
    b.may_early = True
    again(b)
    ok("reading: ... and survives", core(b, BRIGHT) == 3 and b.peek(0x20001438, 11).hex() == x["rec"][:16] + "030400", b.peek(0x20001438, 11).hex())


def test_picture_mode():
    b = boot(ms=4000)
    b.may_early = True
    p = bytearray(64)
    p[0], p[9], p[14:16] = 0x80, 5, b"\xaa\x55"
    table = bytearray(576)
    for i in range(144):
        table[4 * i:4 * i + 4] = bytes((i, i, 255 - i, 77))
    usb.store(b, 0x23, table)
    usb.store(b, 0x13, p)
    b.run(300)
    b.first = bytes(b.rom)
    x = usb.state(b)
    leds = b.peek(0x200017FA, 252) + b.peek(0x20001920, 252)
    edit(b, EFFECT)
    n = core(b, 32 + 1)
    line_to(b, EDIT, n + 1)
    ok("picture mode: another effect replaces it", b.peek(0x20001438)[0] == n + 1)
    back(b)
    b.run(300)
    y = usb.state(b)
    ok("picture mode: going back restores it", {**y, "step": 0} == {**x, "step": 0} and leds == b.peek(0x200017FA, 252) + b.peek(0x20001920, 252), (x, y) if x != y else "")
    choose(b, BRIGHT, 2)
    b.run(200)
    ok("picture mode: brightness can be changed in it", b.peek(0x20001438)[0] == 0x80 and b.peek(0x20000165)[0] == 2)
    settle(b)
    x = usb.state(b)
    leds = b.peek(0x200017FA, 252) + b.peek(0x20001920, 252)
    b.may_early = True
    again(b, 4000)
    y = usb.state(b)
    ok("picture mode: survives a restart", x == y and leds == b.peek(0x200017FA, 252) + b.peek(0x20001920, 252) and any(leds), (x, y) if x != y else "")


def test_palette_back():
    """Trying a colour out and going back leaves the stock palette mode and the flash as they were."""
    b = boot(ms=11000)
    settle(b)
    x, rom = usb.state(b), bytes(b.rom)
    edit(b, COLOR)
    line_to(b, EDIT, 4)
    y = usb.state(b)
    back(b)
    b.run(6000)
    z = usb.state(b)
    ok("palette: going back restores the stock state, nothing is written", y != x and z == x and bytes(b.rom) == rom, (x, z) if x != z else "")


# ---- Own settings ----------------------------------------------------------------

def test_survive():
    b = boot()
    choose(b, THEME, 5)
    choose(b, CLOCK, 1)
    back(b)
    ok("own: written", settle(b) and own(bytes(b.rom)) is not None)
    t = [t for t, _, _ in pages(b)]
    ok("own: not before 10 s", t and min(t) >= 10000, "%.0f ms" % min(t))
    again(b)
    ok("own: theme and clock are there after a restart", (core(b, THEME), core(b, CLOCK)) == (5, 1))
    n = b.get("flash_ops")
    b.run(15000)
    ok("own: no write without a change", b.get("flash_ops") == n)
    choose(b, THEME, 7)
    b.key(FN, True); b.run(40); b.key(LCTRL, True); b.run(1700)
    b.key(LCTRL, False); b.key(FN, False)
    b.run(40)
    ok("own: closing F98 OS at once does not lose a change", b.peek(TODO)[0] and settle(b) and own(bytes(b.rom))[1][4 + THEME] == 7)
    again(b)
    ok("own: ... it is there after a restart", core(b, THEME) == 7)


def put(b, i):
    """A new block to save, without the menu: change the best score in kept[]"""
    d = bytearray(b.peek(KEPT, 22))
    d[16:20] = i.to_bytes(4, "little")
    x, y = 0xF9, 0x80
    for v in d[:20]:
        x = x + v & 255
        y = y + x & 255
    d[20], d[21] = x, y
    for k, v in enumerate(d):
        b.ram[(KEPT & 0x7FFF) + k] = v
    b.ram[(KEPT & 0x7FFF) + 32] = 1
    b.ram[TODO & 0x7FFF] = 1
    b.ram[(TODO & 0x7FFF) + 1] = 0
    return bytes(d)


def full_rom(n):
    """An image whose page 0 holds n records; found once by saving n times"""
    b = boot(ms=12500)
    for i in range(n):
        d = put(b, i + 1)
        b.run(300)
        while b.peek(TODO)[0]:
            b.run(100)
    return b, d


def test_closed_clock():
    """Closed, the stock clock redraws every second. That must not put off saving for good."""
    late = []
    for i in range(8):
        b = boot(ms=12500 + 130 * i, seed=i + 1)
        choose(b, THEME, 7)
        b.key(FN, True); b.run(40); b.key(LCTRL, True); b.run(1700)
        b.key(LCTRL, False); b.key(FN, False)
        b.run(40)
        t = b.ms
        if not settle(b) or b.ms - t > 6000 or own(bytes(b.rom))[1][4 + THEME] != 7:
            late.append((i, b.ms - t))
    ok("own: saved within 6 s after closing, at any moment of the second", not late, late)


def test_wear():
    b, d = full_rom(1)
    e0 = len([1 for _, _, e in pages(b) if e])
    for i in range(100):
        d = put(b, 1000 + i)
        for _ in range(20):
            b.run(105)
            if not b.peek(TODO)[0]:
                break
        if own(bytes(b.rom))[1] != d:
            ok("wear: save %d arrived" % i, False)
            return
    e = [p for _, p, er in pages(b) if er][e0:]
    ok("wear: 100 saves need 4 or 5 erases, taking turns", len(e) in (4, 5) and all(x != y for x, y in zip(e, e[1:])) and set(e) == set(OWN), len(e))
    again(b)
    ok("wear: the last one is read back", b.peek(KEPT, 22) == d)


def cuts(n, part, parts):
    """Power fails in each flash operation of a save, before, in the middle of and after it."""
    b, old = full_rom(n)
    rom = bytes(b.rom)
    ops = b.get("flash_ops")
    new = put(b, 5000)
    while b.peek(TODO)[0]:
        b.run(100)
    ops = b.get("flash_ops") - ops
    seen = {"old": 0, "new": 0}
    trouble = []
    for i, (cut, how) in enumerate((c, h) for c in range(1, ops + 1) for h in range(3)):
        if i % parts != part:
            continue
        b = boot(rom, 12500, seed=i + 5)
        if b.peek(KEPT, 22) != old:
            trouble.append("old block not read")
        put(b, 5000)
        b.set("cut_how", how)
        b.set("cut_at", b.get("flash_ops") + cut)
        r = b.run(4000)
        if r != POWER:
            trouble.append("no cut at %d" % cut)
        r = bytes(b.rom)
        again(b, 3000, i + 9)
        got = b.peek(KEPT, 22)
        what = "old" if got == old else "new" if got == new else None
        if not what:
            trouble.append((cut, how, got.hex()))
        else:
            seen[what] += 1
        if own(r)[1] != got:
            trouble.append("readers differ")
        b.run(9500)  # and the next save works on what was left behind
        d = put(b, 6000 + i)
        b.run(4000)
        if b.peek(TODO)[0] or own(bytes(b.rom))[1] != d:
            trouble.append(("next save", cut, how))
        check_writes(b)
    if n == 20 and ops != 8:
        trouble.append("no page change in this test")
    ok("power cut: %d operations, save after %d others: always the old or the new block" % (ops, n), not trouble and sum(seen.values()), trouble[:3] or seen)


def test_cut_append_a(): cuts(2, 0, 2)
def test_cut_append_b(): cuts(2, 1, 2)
def test_cut_full_a(): cuts(20, 0, 3)  # with the first one the page is full: erase, head, record
def test_cut_full_b(): cuts(20, 1, 3)
def test_cut_full_c(): cuts(20, 2, 3)


def first_cuts(part):
    """The very first save, nothing stored before"""
    trouble = []
    for cut in range(1 + part, 9, 2):
        for how in range(3):
            b = boot(ms=9900, seed=cut)
            b.set("cut_how", how)
            b.set("cut_at", cut)
            r = b.run(6000)
            if r != POWER:
                trouble.append(("no cut", cut))
            again(b, 3000)
            if core(b, THEME) != 0 or b.get("resets") or core(b, 30) != HOME:
                trouble.append((cut, how))
    ok("power cut: in the first save: defaults or the new block", not trouble, trouble[:3])


def test_cut_first_a(): first_cuts(0)
def test_cut_first_b(): first_cuts(1)


def light_ready():
    b = boot(ms=12700)
    choose(b, EFFECT, 1)
    choose(b, COLOR, 2)
    return b


def light_cuts(part, parts):
    """The same for the two stock pages of the lights. A cut there is as with the Fn keys."""
    b = light_ready()
    settle(b)
    ops, words, start = 0, 0, {}
    for _, _, a, _, _ in b.events(EV_FLASH):
        if a >> 28 == 1:
            ops += 1
            start[a & 0xFFFFF] = ops
        elif a >> 28 == 2:
            words += 1
            ops += words % 2 == 0
    seen, trouble = {}, []
    plan = [(p, k, h) for p in (0x9800, 0x8000) for k in (0, 1, 2, 3, 5, 40, 64, 128) for h in range(3)]
    for page, k, how in plan[part::parts]:
        b = light_ready()
        b.set("cut_how", how)
        b.set("cut_at", start[page] + k)
        if b.run(20000) != POWER:
            trouble.append(("no cut", page, k))
        rom = bytes(b.rom)
        check_writes(b)
        b.set("cut_at", 0)
        b.lib.power_on(5)
        b.may_early, b.first = True, rom
        b.run(8000)
        st = usb.state(b)
        what = ("new lights" if st["mode"] == "ff" and st["eff"] == "00" and st["rec"][2:8] == "ff5a00" else
                "old lights" if st["mode"] == "08" and st["eff"] == "0a" else "other lights")
        if rom[0x8000] != 0xA5:
            what += " after stock's factory reset"
        if b.peek(0x200000E6)[0] > 2:
            what += ", connection unknown"
        seen[what] = seen.get(what, 0) + 1
        good = own(rom) and own(bytes(b.rom)) == own(rom) and not b.get("resets") and b.get("passes") > 10000
        n = b.get("resets")
        if rom[0x8000] != 0xA5:  # the stock firmware answers USB only from the second start after its factory reset
            b.lib.power_on(6)
            b.run(4000)
        b.feature(MAGIC)
        if not good or (page == 0x9800 and what != "old lights") or b.run(500) != ROM or b.get("resets") != n:
            trouble.append((hex(page), k, how, what, b.get("resets"), b.get("passes")))
        BOARDS.remove(b)
    ok("power cut: in the light pages: the updater is reachable at the second start at the latest, own block untouched", not trouble, trouble[:3] or seen)


def test_cut_light_a(): light_cuts(0, 6)
def test_cut_light_b(): light_cuts(1, 6)
def test_cut_light_c(): light_cuts(2, 6)
def test_cut_light_d(): light_cuts(3, 6)
def test_cut_light_e(): light_cuts(4, 6)
def test_cut_light_f(): light_cuts(5, 6)


def test_cut_stock():
    """For comparison: the official firmware alone, power cut after Fn + F6 (brighter)."""
    seen = {}
    for k in (1, 2, 3, 5, 40):
        b = boot(STOCK, 6000)
        b.may_early = True
        b.key(FN, True)
        b.run(60)
        b.set("cut_at", b.get("flash_ops") + k)
        b.set("cut_how", 2)
        b.key(F6, True)
        r = b.run(500)
        b.set("cut_at", 0)
        b.lib.power_on(5)
        b.run(8000)
        what = ("stock's factory reset, " if any(e for _, _, e in pages(b)) else "") + ("connection unknown" if b.peek(0x200000E6)[0] > 2 else "starts normally")
        seen[what] = seen.get(what, 0) + (r == POWER)
        BOARDS.remove(b)
    ok("comparison: the stock firmware's own Fn keys have the same weak moment", "connection unknown" in seen, seen)


def test_weak_battery():
    b = boot(ms=12500)
    settle(b)
    C.c_uint8.in_dll(b.lib, "cable").value = 0
    (C.c_uint8 * 16).in_dll(b.lib, "gauge")[4] = 3
    b.run(3000)
    choose(b, COLOR, 3)
    choose(b, THEME, 3)
    b.run(12000)
    p = {p for t, p, _ in pages(b)}
    ok("battery nearly empty, no cable: stock pages are left alone, our block is saved", p == {OWN[0]} and b.peek(TODO)[0] == 2, (b.peek(0x200021D0), b.peek(0x2000005A)))
    C.c_uint8.in_dll(b.lib, "cable").value = 1
    b.run(6000)
    ok("... and with the cable the rest follows", b.peek(TODO)[0] == 0 and b.peek(0x9800)[0] == 11)


def test_stock_page_lost():
    """Page 0x8000 erased or half written: F98 OS and the official firmware behave alike, and the updater stays reachable."""
    got = {}
    for name, img in (("stock", STOCK), ("f98", IMAGE)):
        for torn in (False, True):
            b = boot(img, 6000)
            b.rom[0x8000:0x8400] = [0xFF] * 1024
            if torn:
                b.rom[0x8000] = 0xA5
            r = []
            for start in range(3):
                b.lib.power_on(5 + start)
                b.run(8000)
                r.append(b.peek(0x200000E6)[0])
                b.feature(MAGIC)
                r.append(b.run(500) == ROM)
            got[name, torn] = r
            BOARDS.remove(b)
    ok("comparison: a lost page 0x8000 acts as in the stock firmware", got["stock", False] == got["f98", False] and got["stock", True] == got["f98", True], got["f98", False] + got["f98", True])
    ok("... and the updater is reachable from the second start on", all(r[3] and r[5] for r in got.values()))


def test_garbage():
    rnd = random.Random(4)
    trouble = []
    for i in range(24):
        rom = bytearray(IMAGE)
        for p in OWN:
            rom[p:p + 1024] = rnd.randbytes(1024)
            if i % 3:
                rom[p:p + 8] = b"F98SAVE1"
            if i % 3 == 2:  # good frame, senseless content
                for at in range(p + 16, p + 1024, 48):
                    r = bytearray(rnd.randbytes(46))
                    r[4] = rnd.choice((1, 22, 41, 0, 60, 255))
                    c = 0xFFFF
                    for x in r:
                        c ^= x << 8
                        for _ in range(8):
                            c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
                    rom[at:at + 48] = r + c.to_bytes(2, "little")
        b = boot(rom, 2600, seed=i)
        good = [core(b, k) for k in (THEME, CLOCK, PONG)] == [0, 0, 0] and core(b, 30) == HOME
        if not good or b.get("resets"):
            trouble.append(i)
        if i < 6:
            b.run(9000)
            d = put(b, 9)
            b.run(4000)
            again(b, 2600)
            if b.peek(KEPT, 22) != d:
                trouble.append(("save", i))
    ok("damage: senseless pages give defaults, and the next save heals them", not trouble, trouble)


def test_bad_flash():
    b = boot(ms=9000)
    b.set("flash_fail", 1)
    choose(b, THEME, 3)
    b.run(12000)
    n = b.get("flash_ops")
    b.run(10000)
    ok("flash that refuses: gives up after a few tries, keeps running", b.get("flash_ops") == n and n < 20 and not b.get("resets") and core(b, THEME) == 3, n)


# ---- Beside the stock firmware ---------------------------------------------------------

def keys_got(b, since):
    return [d[2:].strip(b"\0") for e, d in b.reports(since) if e == 1]


def test_keys():
    """A key pressed at any moment of an erase arrives, if held longer than the erase takes."""
    lost = {}
    for erase, hold in ((5, 30), (20, 45), (40, 60), (100, 120)):
        b, _ = full_rom(1)
        b.set("erase_us", erase * 1000)
        n = 0
        for i in range(12):
            for k in range(OWN[0], OWN[0] + 8):  # damage the head, so that each save erases
                b.rom[k] = b.rom[k + 0x1000] = 0
            C.c_uint32.in_dll(b.lib, "overprogrammed").value = 0
            put(b, 100 + i)
            e = b.get("flash_ops")
            while b.get("flash_ops") == e:
                b.lib.run(4800)
            t = b.ms
            b.run(erase * i / 12)
            b.tap(A, hold, 100)
            n += keys_got(b, t) != [b"\4", b""]
            b.run(2500)
        b.set("overprogrammed", 0)
        lost[erase] = n
    ok("keys: none lost or doubled at 12 moments of an erase of 5, 20, 40, 100 ms", not any(lost.values()), lost)


def test_typing():
    """Nothing is written while someone types, turns the knob or the computer talks."""
    b = boot(ms=12500)
    settle(b)
    b.tap(A)
    put(b, 3)
    n, t = b.get("flash_ops"), b.ms
    rnd = random.Random(1)
    want = []
    for _ in range(60):
        b.tap(A, rnd.uniform(25, 80), rnd.uniform(30, 600))
        want += [b"\4", b""]
    ok("typing: every key arrives, nothing is written meanwhile", keys_got(b, t) == want and b.get("flash_ops") == n)
    for i in range(8):
        b.turn(i & 1, 15, 700)
    ok("knob: nothing is written while it turns", b.get("flash_ops") == n)
    for _ in range(4):
        usb.cmd(b, 0x18)
        b.run(700)
    b.feature([4, 0x18])  # begun and never finished
    b.run(1500)
    ok("USB: nothing is written while the computer talks", b.get("flash_ops") == n)
    ok("USB: a command that was never finished does not stop saving for good", settle(b))
    ok("the pause before writing was 2 s", b.peek(TODO)[0] == 0)


def test_beside_usb():
    """Own saves waiting while the computer stores tables: none falls between a command and its commit."""
    b = boot(ms=12500)
    settle(b)
    t = b.ms
    usb.cmd(b, 0x18)
    put(b, 1)
    for i in range(5):
        usb.store(b, 0x27, bytes(576))
        put(b, 2 + i)
        b.run(300)
    end = b.ms
    mine = [x for x, p, _ in pages(b) if p in OWN and t < x < end]
    ok("USB tables: no write of ours in between", not mine)
    ok("USB tables: ours follows", settle(b) and b.peek(0xAC00, 576) == bytes(576))
    b.first = bytes(b.rom)


def test_updater():
    b, _ = full_rom(1)
    for k in range(8):
        b.rom[OWN[0] + k] = b.rom[OWN[1] + k] = 0
    b.set("erase_us", 40000)
    put(b, 9)
    e = b.get("flash_ops")
    while b.get("flash_ops") == e:
        b.lib.run(4800)
    b.run(5)
    b.feature(MAGIC)
    ok("updater: its packet, sent in the middle of an erase, still gets through", b.run(400) == ROM, b.err.value.decode())
    BOARDS.remove(b)


def test_slow_erase():
    b, _ = full_rom(1)
    b.set("erase_us", 400000)
    choose(b, COLOR, 3)
    ok("watchdog: an erase of 0.4 s, longer than its limit, does no harm", settle(b, 40000) and not b.get("resets"))


def test_reset_all():
    b = boot(ms=4000)
    choose(b, THEME, 4)
    choose(b, COLOR, 3)
    choose(b, BRIGHT, 1)
    line_to(b, MENU, 13)
    push(b)
    b.turn(True)
    push(b)
    b.run(800)
    x = usb.state(b)
    ok("reset in F98 OS: theme and lights back to its defaults", core(b, THEME) == 0 and x["bright"][:2] == "04" and x["rec"][14:16] == "01" and x["eff"] == "09", x)
    settle(b)
    again(b)
    ok("reset in F98 OS: stays", core(b, THEME) == 0 and usb.state(b)["eff"] == "09")


def test_stock_reset():
    """The stock factory reset leaves our pages alone, and ours survive it."""
    b = boot(ms=4000)
    choose(b, THEME, 6)
    settle(b)
    keep = bytes(b.rom[OWN[0]:0x3E000])
    b.rom[0x8000] = 0xFF  # what stock takes as the sign to reset everything at its start
    b.may_early = True
    b.first = bytes(b.rom)
    BOARDS.remove(b)
    b.lib.power_on(3)
    b.run(6000)
    e = {p for _, p, _ in pages(b)}
    ok("stock factory reset: erases its own pages only", e == {0x8000, 0x8400, 0x9000, 0x9400, 0xAC00}, " ".join("%x" % x for x in sorted(e)))
    ok("stock factory reset: our settings stay", bytes(b.rom[OWN[0]:0x3E000]) == keep and core(b, THEME) == 6)


def test_square_rules():
    """The place itself: empty in the stock image, behind the code, far from the end mark"""
    ok("place: empty in the official image, 4 KB from everything else",
       all(STOCK[p - 4096:p + 4096] == b"\xff" * 8192 for p in OWN) and CODE[1] <= OWN[0] - 4096 and OWN[1] + 8192 <= 0x3FC00, "code ends at %05x" % CODE[1])


def job(name):
    global fails
    fails = 0
    out, t = io.StringIO(), time.time()
    with contextlib.redirect_stdout(out):
        try:
            globals()[name]()
            for b in BOARDS:
                check_writes(b)
            BOARDS.clear()
            ok("only the allowed pages, never before 10 s, no reset, nothing programmed twice", not bad_writes, bad_writes[:3] or "")
            bad_writes.clear()
        except Exception as e:
            ok(name, False, repr(e))
    return "%s (%.0f s)" % (name, time.time() - t), out.getvalue(), fails


if __name__ == "__main__":
    library(OUT)
    jobs = sorted(n for n in globals() if n.startswith("test_") and (len(sys.argv) < 4 or n[5:] in sys.argv[3:]))
    total = 0
    with multiprocessing.Pool(maxtasksperchild=1) as pool:
        for name, text, bad in pool.imap_unordered(job, jobs):
            print("== %s\n%s" % (name[5:], text), end="", flush=True)
            total += bad
    print("%d failed" % total if total else "all passed")
    sys.exit(total != 0)
