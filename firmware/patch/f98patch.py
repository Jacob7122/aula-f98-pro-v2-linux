#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Add F98 OS to your own copy of the official firmware image of the AULA F98 Pro V2 or first F98 Pro.

    python3 f98patch.py stock.bin build/f98os.elf patched.bin

It reads one of two exact images (256 KB, 16-bit sum 59DF or CAFE), puts our code into
empty flash, changes one call in the main loop, checks the result and writes a new
file. It cannot talk to a keyboard. Do not pass on the result: most of it is AULA's.
"""
import argparse
import hashlib
import os
import struct
import sys
import tempfile
from typing import NamedTuple

SIZE = 0x40000
STOCK_SHA256 = "533a76eaede3c340ffab2b9b2c264ceac514514ae78fd0e48b0aff1c0461195e"
HOOK = 0x804           # the main loop's call of the stock menu step ...
HOOK_TARGET = 0xFA18   # ... which is here; our hook calls it instead
FREE = (0x19400, 0x3C000)  # settings.c keeps its pages behind it
RAM = [(0x20002E00, 0x20004000),  # above the stock firmware's
       (0x20002790, 0x20002810)]  # its heap, which it never uses
END_MARK = bytes.fromhex("5555AAAA")

# FLASHING-PLAN.md, section 3: must stay as they are in every image. (first, last + 1)
PROTECTED = [
    ("vector table and start code", 0x0000, 0x015C),
    ("start code, second part", 0x13158, 0x13450),
    ("start of main, up to the main loop", 0x078C, 0x07E2),
    ("watchdog feeding in the main loop", 0x07E2, 0x07E4),
    ("hard fault restart", 0x0998, 0x09AA),
    ("USB interrupt", 0x0F40, 0x1040),
    ("USB magic check and the way to the updater", 0x18E6, 0x198C),
    ("USB data reception", 0x198C, 0x1A76),
    ("watchdog start", 0x124D8, 0x12532),
    ("factory settings and settings pages", 0x7000, 0xB000),
    ("everything else before our one call", 0x0000, 0x0804),
    ("everything else after our one call", 0x0808, 0x19400),
    ("end mark", 0x3FFFC, 0x40000),
]


class Model(NamedTuple):
    """One stock image we know, with the places above for it"""
    name: str
    word_sum: str
    sha256: str
    hook: int
    target: int
    ram: list
    protected: list
    tag: bytes      # in the patch made for it, so that the two cannot be mixed up


V2 = Model("AULA-F98Pro V2", "59DF", STOCK_SHA256, HOOK, HOOK_TARGET, RAM, PROTECTED, b"F98OS patch v1, not AULA code")
FIRST = Model(  # the first F98 Pro, firmware 1.07
    "AULA-F98Pro", "CAFE", "ba499454f6eb0ac720f846f17bc45120dfc036264bb80c2f1c13934fec8577f3", 0x742, 0xF56C,
    [(0x20002E00, 0x20004000), (0x20002518, 0x20002598)], [
        ("vector table and start code", 0x0000, 0x015C),
        ("start code, second part", 0x7F58, 0x8000),
        ("start of main, up to the main loop", 0x06D8, 0x0720),
        ("watchdog feeding in the main loop", 0x0720, 0x0722),
        ("hard fault restart", 0x08DA, 0x08EC),
        ("USB interrupt", 0x0E38, 0x0F38),
        ("USB magic check and the way to the updater", 0x17C6, 0x1864),
        ("USB data reception", 0x1864, 0x194E),
        ("watchdog start", 0x7ED8, 0x7F32),
        ("factory settings and settings pages", 0x7000, 0xB000),
        ("everything else before our one call", 0x0000, 0x0742),
        ("everything else after our one call", 0x0746, 0x19400),
        ("end mark", 0x3FFFC, 0x40000),
    ], b"F98OS patch v1 for AULA-F98Pro  ")
FIRST_120 = Model(  # the first F98 Pro, firmware 1.20: the hook and the RAM are as in the V2
    "AULA-F98Pro 1.20", "4ACA", "eca35d5ad27c7d9092b3a2f8ea80b8c6572ea0baede7912e5dc0e8f486208c84", HOOK, HOOK_TARGET, RAM, [
        ("vector table and start code", 0x0000, 0x015C),
        ("start code, second part", 0x13194, 0x1348C),
        ("start of main, up to the main loop", 0x078C, 0x07E2),
        ("watchdog feeding in the main loop", 0x07E2, 0x07E4),
        ("hard fault restart", 0x0998, 0x09AA),
        ("USB interrupt", 0x0F42, 0x1042),
        ("USB magic check and the way to the updater", 0x18EA, 0x1990),
        ("USB data reception", 0x1990, 0x1A7A),
        ("watchdog start", 0x12514, 0x1256E),
        ("factory settings and settings pages", 0x7000, 0xB000),
        ("everything else before our one call", 0x0000, 0x0804),
        ("everything else after our one call", 0x0808, 0x19400),
        ("end mark", 0x3FFFC, 0x40000),
    ], b"F98OS patch v1 for F98Pro 1.20  ")
MODELS = (V2, FIRST, FIRST_120)


class Refused(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Refused(why)


def model_of(stock):
    """Which known image this is; anything else is refused."""
    digest = hashlib.sha256(stock).hexdigest()
    for m in MODELS:
        if m.sha256 == digest:
            return m
    raise Refused("this is not an official image known here (F98 Pro V2 with sum 59DF, first F98 Pro with sum CAFE or 4ACA); "
                  "another version needs another patch")


def bl(at, to):
    """The two halves of a Thumb BL instruction."""
    off = to - (at + 4)
    need(off % 2 == 0 and -(1 << 24) <= off < 1 << 24, "call out of reach")
    s, i1, i2 = off >> 24 & 1, off >> 23 & 1, off >> 22 & 1
    return struct.pack("<HH", 0xF000 | s << 10 | off >> 12 & 0x3FF,
                       0xD000 | (i1 ^ s ^ 1) << 13 | (i2 ^ s ^ 1) << 11 | off >> 1 & 0x7FF)


def load(elf, model=V2):
    """Our code from the linked file: (flash address, bytes, entry). Checks where it wants to live."""
    need(elf[:7] == b"\x7fELF\x01\x01\x01" and len(elf) > 52, "the patch is not a 32-bit ELF file")
    entry, phoff = struct.unpack_from("<II", elf, 24)
    machine, = struct.unpack_from("<H", elf, 18)
    phsize, phnum = struct.unpack_from("<HH", elf, 42)
    need(machine == 40, "the patch is not ARM code")
    need(phsize == 32 and phoff + phsize * phnum <= len(elf), "the patch file is damaged")
    other = [m.name for m in MODELS if m is not model and m.tag in elf]
    need(not other, "this patch is for the %s, but the original image is for the %s" % ("".join(other), model.name))
    parts = []
    for i in range(phnum):
        kind, off, va, pa, filesz, memsz = struct.unpack_from("<6I", elf, phoff + i * phsize)
        if kind != 1 or not memsz:
            continue
        if va != pa or not filesz:
            need(any(a <= va and va + memsz <= b for a, b in model.ram), "the patch wants RAM at %08x-%08x" % (va, va + memsz))
        if filesz:
            need(off + filesz <= len(elf), "the patch file is cut off")
            need(FREE[0] <= pa and pa + filesz <= FREE[1], "the patch wants flash at %05x-%05x" % (pa, pa + filesz))
            parts.append((pa, elf[off:off + filesz]))
    need(parts, "the patch is empty")
    base, end = min(p for p, _ in parts), max(p + len(d) for p, d in parts)
    code = bytearray(b"\xff" * (end - base))
    for p, d in parts:
        code[p - base:p - base + len(d)] = d
    need(entry & 1 or entry % 4 == 0, "the patch has no usable entry")
    entry &= ~1
    need(base <= entry < end, "the patch has no usable entry")
    need(b"F98OS patch v1" in code[entry - base:entry - base + 96], "this is not an F98 OS patch")
    need(model.tag in code[entry - base:entry - base + 96], "this patch is for another keyboard version, not " + model.name)
    return base, bytes(code), entry


def changes(old, new):
    """Changed byte ranges as (first, last + 1)."""
    out, start = [], None
    for i, (x, y) in enumerate(zip(old, new)):
        if x != y and start is None:
            start = i
        elif x == y and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(new)))
    return out


def check(stock, image, code):
    """Independent of how the image was made. Raises Refused unless everything holds.
    code = (first, last + 1) of the flash that our code may fill."""
    model = model_of(stock)
    hook = model.hook
    need(len(image) == SIZE, "the new image does not have 256 KB")
    need(FREE[0] <= code[0] < code[1] <= FREE[1], "our code is not in the free flash")
    for name, a, b in model.protected:
        need(image[a:b] == stock[a:b], "protected part changed: " + name)
    need(image[-4:] == END_MARK, "the end mark is missing")
    for a, b in changes(stock, image):
        need((hook <= a and b <= hook + 4) or (code[0] <= a and b <= code[1]), "unexpected change at %05x-%05x" % (a, b))
    entry = image.find(model.tag, code[0], code[1])
    need(entry > 0, "our code is for another keyboard version")
    need(any(image[hook:hook + 4] == bl(hook, to) for to in range(max(code[0], entry - 96), entry, 2)),
         "the changed call does not lead into our code")


def patch(stock, elf):
    """The new image and where our code is in it."""
    need(len(stock) == SIZE, "the original must have exactly 256 KB")
    model = model_of(stock)
    hook = model.hook
    base, code, entry = load(elf, model)
    end = base + len(code)
    need(stock[base:end] == b"\xff" * len(code), "the flash for the patch is not empty")
    need(stock[hook:hook + 4] == bl(hook, model.target), "the call to replace is not there")
    image = bytearray(stock)
    image[base:end] = code
    image[hook:hook + 4] = bl(hook, entry)
    check(stock, bytes(image), (base, end))
    return bytes(image), (base, end)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stock", help="your copy of the official image")
    ap.add_argument("patch", help="our part, for example build/square.elf")
    ap.add_argument("output", help="new file; an existing one is not overwritten")
    a = ap.parse_args()
    try:
        with open(a.stock, "rb") as f:
            stock = f.read(SIZE + 1)
        with open(a.patch, "rb") as f:
            elf = f.read()
        image, code = patch(stock, elf)
        need(not os.path.lexists(a.output), "the output file exists already")
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(a.output)))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(image)
            with open(tmp, "rb") as f:
                check(stock, f.read(), code)  # what is really in the file
            os.link(tmp, a.output)  # fails if the name was taken meanwhile
        finally:
            os.unlink(tmp)
    except (Refused, OSError) as e:
        sys.exit("Nothing written: %s" % e)
    model = model_of(stock)
    print("For the %s only. Never write it to another version." % model.name)
    print("Changed bytes, everything else is identical to the original:")
    print("  %05x-%05x  %6d bytes  one call in the main loop" % (model.hook, model.hook + 3, 4))
    print("  %05x-%05x  %6d bytes  our code, in flash that was empty" % (code[0], code[1] - 1, code[1] - code[0]))
    print("Every single changed range:")
    print("  " + ", ".join("%05x-%05x" % (x, y - 1) for x, y in changes(stock, image)))
    print("Checked and unchanged:")
    for name, x, y in model.protected:
        print("  %05x-%05x  %s" % (x, y - 1, name))
    words = sum(struct.unpack("<%dH" % (SIZE // 2), image)) & 0xFFFF
    print("Size %d, sha256 %s" % (len(image), hashlib.sha256(image).hexdigest()))
    print("Sum of all bytes %04X; sum of all 16-bit words %04X (both cut to 16 bits)" % (sum(image) & 0xFFFF, words))
    print("Keep this file to yourself: most of it is AULA's firmware.")


if __name__ == "__main__":
    main()
