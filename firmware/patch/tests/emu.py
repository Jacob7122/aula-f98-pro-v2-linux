# SPDX-License-Identifier: GPL-2.0-or-later
"""Python side of the pretend keyboard (board.c). Holds no firmware."""
import ctypes as C
import os
import shutil
import struct
import subprocess
import tempfile
import zlib

# The tests name stock variables by their place in the V2. In the first F98 Pro they lie
# lower, by these amounts from these places on (found by comparing the two, see src/stock_first.h).
MOVED = [(0, 0), (0xA, 2), (0x10, 4), (0x70, 5), (0x74, 8), (0xE0, 0xC), (0xF9, 0xE), (0x10C, 0x10), (0x1DF, 0x1B), (0x1E8, 0x1C),
         (0x1607, 0x78), (0x21C8, 0x278), (0x260A, 0x27A), (0x262C, 0x27C), (0x2790, 0x278), (0x2D90, 0)]
model = None


def use(stock):
    """Say which stock image the tests run on; returns its entry in f98patch.MODELS."""
    global model
    import f98patch
    model = f98patch.model_of(stock)
    return model


def is_first():
    return model is not None and model.word_sum == "CAFE"


def place(a):
    """V2 place in RAM (0-7FFF) to the real one"""
    return a - [s for at, s in MOVED if at <= a][-1] if is_first() else a


def unplace(a):
    """Back; places without a counterpart in the V2 answer 10000h and more"""
    if not is_first():
        return a
    for (at, s), (end, _) in reversed(list(zip(MOVED, MOVED[1:] + [(0x8000, 0)]))):  # the later one where bytes were dropped
        if at <= a + s < end:
            return a + s
    return 0x10000 + a


def symbol(a):
    """A place of ours from the linked file, as the tests would name it: the unused heap has moved too"""
    return 0x20000000 + unplace(a - 0x20000000) if 0x20000000 <= a < 0x20002D90 else a


class Ram:
    def __init__(self, raw):
        self.raw = raw

    def __getitem__(self, a):
        return self.raw[place(a)]

    def __setitem__(self, a, v):
        self.raw[place(a)] = v

HERE = os.path.dirname(os.path.abspath(__file__))
MS = 48000
TIME, ROM, RESET, DEAD, BREAK = range(5)
MAGIC = bytes.fromhex("AA42895AFF7162CC")

# matrix cells (column, row)
ESC, FN, LCTRL, KNOB = (0, 0), (10, 5), (0, 5), (17, 0)
A, B, ENTER = (1, 3), (6, 4), (13, 3)


class Ev(C.Structure):
    _fields_ = [("t", C.c_uint64), ("kind", C.c_uint32), ("a", C.c_uint32), ("b", C.c_uint32), ("c", C.c_uint32)]


EV_LCD, EV_USBIN, EV_FLASH, EV_CTRL, EV_RESET, EV_LIGHT = range(1, 7)


def library(out):
    so = os.path.join(out, "board.so")
    src = os.path.join(HERE, "board.c")
    if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(src):
        subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-shared", "-fPIC", "-Wl,-Bsymbolic", "-o", so, src], check=True)
    return so


def bcd(n):
    return n // 10 << 4 | n % 10


class Board:
    """One keyboard. Each has its own copy of the library, as board.c uses globals."""

    def __init__(self, image, out, seed=1, wdt_ms=250, ram=(0x8000, 0), slow=0, **more):
        t = tempfile.NamedTemporaryFile(dir=out, suffix=".so", delete=False)
        t.close()
        shutil.copy(library(out), t.name)
        self.lib = C.CDLL(t.name)
        os.unlink(t.name)
        L = self.lib
        self.rom = (C.c_uint8 * (1 << 18)).in_dll(L, "rom")
        self.ram = Ram((C.c_uint8 * 32768).in_dll(L, "ram"))
        self.ext = (C.c_uint8 * (1 << 24)).in_dll(L, "ext")
        self.keys = (C.c_uint8 * 18).in_dll(L, "keys")
        self.ev = (Ev * (1 << 20)).in_dll(L, "ev")
        self.lcd = (C.c_uint16 * (240 * 135)).in_dll(L, "lcd")
        self.err = (C.c_char * 200).in_dll(L, "err")
        self.regs = (C.c_uint32 * 16).in_dll(L, "r")
        L.run.argtypes = [C.c_uint64]
        L.power_on.argtypes = [C.c_uint32]
        C.memmove(self.rom, bytes(image), len(image))
        self.picture_chip()
        rtc = (C.c_uint8 * 16).in_dll(L, "rtc")
        for i, v in enumerate((56, 34, 12, 31, 4, 12, 26)):  # 2026-12-31, a Thursday
            rtc[2 + i] = bcd(v)
        g = (C.c_uint8 * 16).in_dll(L, "gauge")
        g[2], g[3], g[4], g[5], g[6] = 0x31, 0x00, 60, 0, 130
        if is_first():
            self.set("first", 1)
            self.set("patch_ram", 0x20002B18)
        self.set("ram_size", ram[0])
        self.set("ram_mode", ram[1])
        self.set("fetch_wait", slow)
        for k, v in more.items():
            self.set(k, v)
        self.set("wdt_cycles", wdt_ms * MS)
        L.power_on(seed)

    def picture_chip(self):
        """The real menu pictures are not known here: every picture is replaced by a pattern
        that depends on its address, so that two pictures never look alike."""
        import random
        n = 0x340000 + 0xFD20 * 3
        words = random.Random(98).randbytes(4096)
        blob = bytearray()
        for page in range(0, n, 4096):
            tint = zlib.crc32(struct.pack("<I", page >> 14)) & 0xE7
            blob += bytes((w & 0x18) | tint for w in words)
        for base, frames in ((0x330000, 2), (0x740000, 1)):
            head = bytes([frames] + [10] * 255)
            if base < n:
                blob[base:base + 256] = head
            else:
                C.memmove(C.addressof(self.ext) + base, head, 256)
        C.memmove(self.ext, bytes(blob), len(blob))

    def get(self, name):
        return C.c_uint32.in_dll(self.lib, name).value

    def set(self, name, v):
        C.c_uint32.in_dll(self.lib, name).value = v

    @property
    def ms(self):
        return C.c_uint64.in_dll(self.lib, "cycles").value / MS

    def run(self, ms):
        r = self.lib.run(int(ms * MS))
        if r == DEAD:
            raise RuntimeError(self.err.value.decode())
        return r

    def key(self, cell, down):
        c, row = cell
        self.keys[c] = self.keys[c] | 1 << row if down else self.keys[c] & ~(1 << row)

    def tap(self, cell, ms=60, after=60):
        self.key(cell, True)
        self.run(ms)
        self.key(cell, False)
        self.run(after)

    def turn(self, right, ms=20, after=60):
        """One click of the knob: two contact changes."""
        v = C.c_uint8.in_dll(self.lib, "knob")
        a, b = (1, 2) if right else (2, 1)  # contact that changes first
        v.value ^= a
        self.run(ms)
        v.value ^= b
        self.run(ms + after)

    def peek(self, a, n=1):
        return bytes(self.ram[(a & 0x7FFF) + i] for i in range(n)) if a >> 28 == 2 else bytes(self.rom[a:a + n])

    def feature(self, data):
        """Send a 64 byte feature report, as F98 Control and the updater do."""
        setup = bytes([0x21, 9, 0, 3, 3, 0, 64, 0])
        self.lib.usb_request(setup, bytes(data).ljust(64, b"\0"))

    def events(self, kind=None, since=0.0):
        n = self.get("evn")
        assert n < 1 << 20, "event log full"
        return [(e.t / MS, e.kind, e.a, e.b, e.c) for e in self.ev[:n]
                if (kind is None or e.kind == kind) and e.t >= since * MS]

    def reports(self, since=0.0):
        """Reports the computer received: (endpoint, bytes)."""
        out = []
        for _, _, a, b, c in self.events(EV_USBIN, since):
            n = a >> 8
            out.append((a & 255, struct.pack("<II", b, c)[:min(n, 8)]))
        return out

    def rgb(self):
        import numpy as np
        p = np.frombuffer(self.lcd, dtype=np.uint16).reshape(135, 240).astype(np.uint32)
        return np.dstack([(p >> 11 << 3) & 255, (p >> 5 << 2) & 255, (p << 3) & 255]).astype(np.uint8)

    def picture(self, path, scale=2):
        from PIL import Image
        im = Image.fromarray(self.rgb())
        im.resize((240 * scale, 135 * scale), Image.NEAREST).save(path)
