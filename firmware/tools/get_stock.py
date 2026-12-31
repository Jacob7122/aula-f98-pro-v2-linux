#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Take the keyboard's official firmware image out of the Windows driver for the F98 Pro V2 or the first F98 Pro.

    python3 get_stock.py AULA-F98Pro-V2-1.0.0.0.exe stock.bin [v2]
    python3 get_stock.py AULA_F98Pro_Software.exe stock.bin [first]
    python3 get_stock.py WOMIER_M87_Pro_Driver.exe stock.bin [first-1.20]

With the last word, only the driver for that keyboard is accepted.
The driver is only read, never run. Only the one known version for each keyboard is
accepted, and the image is checked by sha256. It belongs to AULA: keep it to yourself."""
import hashlib
import io
import lzma
import os
import struct
import sys
import zipfile
from typing import NamedTuple

STREAM = 843264 + 4  # the packed files inside AULA's two installers
IMAGE_SIZE = 0x40000


class Driver(NamedTuple):
    keyboard: str
    sha256: str
    stock_sha256: str
    updater: int       # where the firmware updater lies among the unpacked files
    updater_size: int
    stream: int = STREAM


V2_IMAGE = 0x1B964C                            # the V2's image lies in its updater as it is
RESOURCE = 4011                                # the first one's in a ZIP in this resource, ...
HEX_FILE = "Settings\\FWFiles\\SN32F290.hex"   # ... as an Intel HEX file
DRIVERS = {
    "v2": Driver("F98 Pro V2", "a599de21cc14aab5933ae1e639678d6e835b56784ab4ffeb04a87a1635aa683d",
                 "533a76eaede3c340ffab2b9b2c264ceac514514ae78fd0e48b0aff1c0461195e", 0x947A61, 2234368),
    "first": Driver("first F98 Pro", "d75ffce415aa10f291c7d26afb55e17f6a0308795b27efdabee6a38e510d5935",
                    "ba499454f6eb0ac720f846f17bc45120dfc036264bb80c2f1c13934fec8577f3", 0x394F6C, 1976832),
    # Womier's driver for its M87 Pro also holds AULA's updater "1.20" for the first F98 Pro, built like the V2's
    "first-1.20": Driver("first F98 Pro (firmware 1.20)", "7478decc50609d4de2a03e53910e8de8167ffcc7c823fe0bfd09fd2f44b0e52e",
                         "eca35d5ad27c7d9092b3a2f8ea80b8c6572ea0baede7912e5dc0e8f486208c84", 0x87A1A6, 2234368, 776704 + 4),
}


def unpack(b, start, length, stream=STREAM):
    """One program, as it lies in the installer"""
    q, size = b[stream], int.from_bytes(b[stream + 1:stream + 5], "little")
    z = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[
        {"id": lzma.FILTER_LZMA1, "dict_size": size, "lc": q % 9, "lp": q // 9 % 5, "pb": q // 45}])
    out, at, end = bytearray(), stream + 5, start + length
    while len(out) < end and at < len(b) and not z.eof:
        out += z.decompress(b[at:at + 262144])
        at += 262144
    return out[start:end]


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


def resource(b, number):
    """The data of RCDATA resource `number` of a Windows program"""
    pe, = struct.unpack_from("<I", b, 60)
    count, = struct.unpack_from("<H", b, pe + 6)
    table = pe + 24 + struct.unpack_from("<H", b, pe + 20)[0]
    for at in range(table, table + 40 * count, 40):
        if b[at:at + 8].rstrip(b"\0") == b".rsrc":
            _, address, size, start = struct.unpack_from("<4I", b, at + 8)
            break
    else:
        raise ValueError("the updater has no resources")
    r = b[start:start + size]

    def entry(folder, name=None):
        """The entry with this number, or the first one"""
        named, numbered = struct.unpack_from("<2H", r, folder + 12)
        for i in range(named + numbered):
            key, to = struct.unpack_from("<2I", r, folder + 16 + 8 * i)
            if name in (None, key):
                return to & 0x7FFFFFFF
        raise ValueError("the updater has no resource %d" % number)

    where, length = struct.unpack_from("<2I", r, entry(entry(entry(0, 10), number)))  # 10: RCDATA
    return r[where - address:where - address + length]


def read_hex(text):
    """The image an Intel HEX file describes; what it leaves out is empty flash (FF)"""
    image, base = bytearray(b"\xff" * IMAGE_SIZE), 0
    for line in text.split():
        r = bytes.fromhex(line[1:])
        if line[0] != ":" or len(r) < 5 or len(r) != r[0] + 5 or sum(r) & 0xFF:
            raise ValueError("damaged line in the HEX file")
        at, kind, data = base + int.from_bytes(r[1:3], "big"), r[3], r[4:-1]
        if kind == 0:
            if at + len(data) > IMAGE_SIZE:
                raise ValueError("the HEX file goes past the end of the flash")
            image[at:at + len(data)] = data
        elif kind == 1:
            break
        elif kind in (2, 4):
            base = int.from_bytes(data, "big") << (4 if kind == 2 else 16)
    return bytes(image)


def extract(data, only=None):
    """The official image and the name of its keyboard"""
    sha = hashlib.sha256(data).hexdigest()
    for key, driver in DRIVERS.items():
        if driver.sha256 == sha:
            break
    else:
        raise ValueError("this is not a known driver (version 1.0.0.0 for the F98 Pro V2, "
                         "AULA_F98Pro_Software.exe or WOMIER_M87_Pro_Driver.exe for the first F98 Pro)")
    if only not in (None, key):
        raise ValueError("this driver is for the %s, not for the %s" % (driver.keyboard, DRIVERS[only].keyboard))
    updater = unfilter(unpack(data, driver.updater, driver.updater_size, driver.stream))
    if key != "first":
        image = bytes(updater[V2_IMAGE:V2_IMAGE + IMAGE_SIZE])
    else:
        with zipfile.ZipFile(io.BytesIO(resource(updater, RESOURCE))) as z:
            image = read_hex(z.read(HEX_FILE).decode("ascii"))
    if hashlib.sha256(image).hexdigest() != driver.stock_sha256:
        raise ValueError("the image inside does not have the expected content")
    return image, driver.keyboard


def main():
    if len(sys.argv) not in (3, 4) or sys.argv[1].startswith("-") or sys.argv[3:] not in ([], *([k] for k in DRIVERS)):
        sys.exit(__doc__)
    try:
        with open(sys.argv[1], "rb") as f:
            image, keyboard = extract(f.read(100_000_000), *sys.argv[3:])
        with open(sys.argv[2], "xb") as f:
            f.write(image)
        os.chmod(sys.argv[2], 0o444)
    except (OSError, ValueError, KeyError, struct.error, zipfile.BadZipFile, lzma.LZMAError) as e:
        sys.exit("Nothing written: %s" % e)
    print("Official image of the %s written to %s (sha256 checked)." % (keyboard, sys.argv[2]))


if __name__ == "__main__":
    main()
