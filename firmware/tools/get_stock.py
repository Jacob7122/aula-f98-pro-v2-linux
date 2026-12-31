#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Take the keyboard's official firmware image out of AULA's Windows driver for the F98 Pro V2.

    python3 get_stock.py AULA-F98Pro-V2-1.0.0.0.exe stock.bin

The driver is only read, never run. Only the one known version is accepted, and
the image is checked by sha256. It belongs to AULA: keep it to yourself."""
import hashlib
import lzma
import os
import sys

DRIVER_SHA256 = "a599de21cc14aab5933ae1e639678d6e835b56784ab4ffeb04a87a1635aa683d"
STOCK_SHA256 = "533a76eaede3c340ffab2b9b2c264ceac514514ae78fd0e48b0aff1c0461195e"
STREAM = 843264 + 4                  # the packed files inside the installer
UPDATER, UPDATER_SIZE = 0x947A61, 2234368  # the firmware updater among them
IMAGE, IMAGE_SIZE = 0x1B964C, 0x40000      # the image inside the updater


def unpack(b):
    """The updater program, as it lies in the installer"""
    q, size = b[STREAM], int.from_bytes(b[STREAM + 1:STREAM + 5], "little")
    z = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[
        {"id": lzma.FILTER_LZMA1, "dict_size": size, "lc": q % 9, "lp": q // 9 % 5, "pb": q // 45}])
    out, at, end = bytearray(), STREAM + 5, UPDATER + UPDATER_SIZE
    while len(out) < end and at < len(b) and not z.eof:
        out += z.decompress(b[at:at + 262144])
        at += 262144
    return out[UPDATER:end]


def unfilter(b):
    """Undo the installer's change of jump and call addresses"""
    i, n = 0, len(b)
    while i < n:
        if b[i] in (0xE8, 0xE9) and 0x10000 - i % 0x10000 >= 5 and i + 5 <= n:
            if b[i + 4] in (0, 0xFF):
                rel = int.from_bytes(b[i + 1:i + 4], "little") - (i + 5) & 0xFFFFFF
                b[i + 1:i + 4] = rel.to_bytes(3, "little")
                if rel & 0x800000:
                    b[i + 4] ^= 0xFF
            i += 5
        else:
            i += 1
    return b


def extract(driver):
    if hashlib.sha256(driver).hexdigest() != DRIVER_SHA256:
        raise ValueError("this is not the known driver, version 1.0.0.0 for the F98 Pro V2")
    image = bytes(unfilter(unpack(driver))[IMAGE:IMAGE + IMAGE_SIZE])
    if hashlib.sha256(image).hexdigest() != STOCK_SHA256:
        raise ValueError("the image inside does not have the expected content")
    return image


def main():
    if len(sys.argv) != 3 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    try:
        with open(sys.argv[1], "rb") as f:
            image = extract(f.read(100_000_000))
        with open(sys.argv[2], "xb") as f:
            f.write(image)
        os.chmod(sys.argv[2], 0o444)
    except (OSError, ValueError, lzma.LZMAError) as e:
        sys.exit("Nothing written: %s" % e)
    print("Official image written to %s (sha256 checked)." % sys.argv[2])


if __name__ == "__main__":
    main()
