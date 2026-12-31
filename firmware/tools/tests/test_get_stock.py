# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests of get_stock.py without AULA's files: python3 -m unittest discover -s firmware/tools/tests"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True
import get_stock as gs  # noqa: E402


def line(at, kind, data):
    r = bytes([len(data)]) + at.to_bytes(2, "big") + bytes([kind]) + data
    return ":%s%02X\n" % (r.hex().upper(), -sum(r) & 0xFF)


END = line(0, 1, b"")


def program(data, number):
    """A Windows program with nothing but one RCDATA resource"""
    def folder(key, to):
        return bytes(12) + struct.pack("<2H2I", 0, 1, key, to)
    r = folder(10, 1 << 31 | 24) + folder(number, 1 << 31 | 48) + folder(1033, 72)
    r += struct.pack("<4I", 0x5000 + 88, len(data), 0, 0) + data
    head = bytes(60) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<2H12x2H", 0, 1, 0, 0)
    return head + b".rsrc\0\0\0" + struct.pack("<4I", len(r), 0x5000, len(r), 128) + bytes(16) + r


class GetStock(unittest.TestCase):
    def test_hex(self):
        image = gs.read_hex(line(4, 0, b"abc") + line(0, 4, b"\0\3") + line(0xFFFE, 0, b"yz") + END)
        self.assertEqual(len(image), gs.IMAGE_SIZE)
        self.assertEqual((image[:8], image[-3:]), (b"\xff" * 4 + b"abc\xff", b"\xffyz"))

    def test_bad_hex(self):
        good = line(4, 0, b"abc")
        for text in (good[:-3] + "00\n", good[:-3], good[1:], line(0, 4, b"\0\4") + good,
                     line(0, 4, b"\0\3") + line(0xFFFF, 0, b"yz")):
            with self.assertRaises(ValueError):
                gs.read_hex(text)

    def test_resource(self):
        self.assertEqual(gs.resource(program(b"hello", 4011), 4011), b"hello")
        with self.assertRaises(ValueError):
            gs.resource(program(b"hello", 4000), 4011)

    def test_unknown_driver(self):
        with self.assertRaisesRegex(ValueError, "not a known driver"):
            gs.extract(b"something else")


if __name__ == "__main__":
    unittest.main()
