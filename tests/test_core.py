import json
import re
import unittest
from datetime import datetime
from pathlib import Path

from f98control import core
from f98control.core import (KEY, KEY_ID, KEYS, Event, Lighting, Macro, Profile, Settings, combo, describe, encode_clock,
                             encode_colors, encode_layer, encode_lighting, encode_live, encode_macros, encode_screen,
                             encode_settings, macro_binding)

PROTOCOL = Path(__file__).parent.parent / "docs/PROTOCOL.md"
hexed = lambda text, size=64: bytes.fromhex(text).ljust(size, b"\0")
FRAME = bytes(core.FRAME_BYTES)


def full_profile():
    return Profile("Töst 1", Lighting(12, (1, 2, 3), True, 4, 2, 1), {41: (255, 0, 0), 96: (0, 1, 2)}, True,
                   {55: combo(1), 41: macro_binding(0, 1, 3)}, {2: b"\x03\xe9\0\0"},
                   [Macro("Hi", [Event("key", 4, True, 10), Event("mouse", 2, False, 300)]), Macro("Empty")],
                   Settings(True, False, True, True, 3, 4))


class Keys(unittest.TestCase):
    @unittest.skipUnless(PROTOCOL.exists(), "no docs")
    def test_table_matches_protocol(self):
        rows = re.findall(r"^\| \d \| .+? \| (0x\w\w|none.*?) \| (\d+) \| 0x\w\w \| \d+ \| (\d+), (\d+), (\d+), (\d+) \|",
                          PROTOCOL.read_text(), re.M)
        self.assertEqual({(int(r[1]), int(r[0], 16) if r[0][0] == "0" else None, *map(int, r[2:])) for r in rows},
                         {(k.index, k.usage, k.x, k.y, k.w, k.h) for k in KEYS})

    def test_complete_and_unique(self):
        self.assertEqual((len(KEYS), len(KEY), len(KEY_ID)), (95, 95, 95))
        self.assertEqual((KEY[41].label, KEY[60].label, KEY[78].label, KEY[1].label), ("R", "G", "B", "Esc"))
        self.assertIsNone(KEY[core.FN].usage)


class Light(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(encode_lighting(Lighting(1, (255, 0, 0))),
                         hexed("01 FF 00 00 00 00 00 00 00 05 03 00 00 00 AA 55"))
        measured = encode_lighting(Lighting(1, (0xA0, 0, 0xFF)))
        self.assertEqual(sum(measured), 0x02A7)  # as the real keyboard replied
        self.assertEqual(sum(core.encode_custom_mode(5)), 0x0184)
        self.assertEqual(core.encode_custom_mode(3), hexed("80 00 00 00 00 00 00 00 00 03 00 00 00 00 AA 55"))

    def test_all_fields_and_off(self):
        self.assertEqual(encode_lighting(Lighting(11, (1, 2, 3), True, 4, 2, 1))[:16],
                         hexed("0B 01 02 03 00 00 00 00 01 04 02 01 00 00 AA 55", 16))
        self.assertEqual(encode_lighting(Lighting(0)), hexed("00" * 14 + "AA 55"))

    def test_ranges(self):
        for bad in (dict(effect=20), dict(effect=-1), dict(brightness=6), dict(speed=6), dict(direction=2), dict(rgb=(256, 0, 0)),
                    dict(rgb=(0, 0)), dict(rainbow=1), dict(speed=True), dict(effect=1.0)):
            with self.subTest(bad), self.assertRaises(ValueError):
                encode_lighting(Lighting(**bad))

    def test_effects(self):
        self.assertEqual([e.id for e in core.EFFECTS], list(range(20)))
        self.assertEqual({e.id for e in core.EFFECTS if e.directions}, {10, 11, 19})
        self.assertEqual({e.id for e in core.EFFECTS if not e.color}, {0, 6, 8})

    def test_tables(self):
        stored, live = encode_colors({41: (255, 2, 3)}), encode_live({41: (255, 2, 3)})
        for table, size in ((stored, 576), (live, 512)):
            self.assertEqual(len(table), size)
            self.assertEqual(table[164:168], b"\x29\xff\x02\x03")
            self.assertEqual(table[4:8], b"\x01\0\0\0")  # dark, but named
            self.assertEqual(table[:4], bytes(4))
        self.assertEqual(stored[-2:], b"\xaa\x55")
        self.assertEqual(live[-16:], bytes(16))
        self.assertEqual(encode_colors({41: (255, 2, 3)}, "BGR")[164:168], b"\x29\x03\x02\xff")
        for bad in ({0: (0, 0, 0)}, {14: (0, 0, 0)}, {41: (0, 0, 256)}, {41: None}):
            with self.subTest(bad), self.assertRaises(ValueError):
                encode_live(bad)

    def test_parse_rgb(self):
        self.assertEqual(core.parse_rgb(" #Ff8000"), (255, 128, 0))
        for bad in ("fff", "gg0000", "", "+12345", "ff 800"):
            with self.subTest(bad), self.assertRaises(ValueError):
                core.parse_rgb(bad)


class Layers(unittest.TestCase):
    def test_bytes(self):
        t = encode_layer({41: b"\x05\x03\0\0", 1: combo(0x01, 0x06), 119: b"\x03\xe9\0\0"})
        self.assertEqual((len(t), t[-2:]), (576, b"\xaa\x55"))
        self.assertEqual((t[164:168], t[4:8], t[476:480]), (b"\x05\x03\0\0", b"\x02\x01\x06\0", b"\x03\xe9\0\0"))
        self.assertEqual(sum(map(bool, t)), 2 + 3 + 2 + 2)

    def test_explicit_base(self):
        t = encode_layer({41: core.DEFAULT, 55: core.DISABLED}, explicit=True)
        self.assertEqual((t[164:168], t[220:224]), (b"\x02\0\x15\0", b"\x05\x03\0\0"))
        self.assertEqual((t[73 * 4:73 * 4 + 4], t[95 * 4:95 * 4 + 4]), (b"\x02\x02\0\0", b"\x02\x40\0\0"))
        self.assertEqual([k.index for k in KEYS if not any(t[4 * k.index:4 * k.index + 4])], [core.FN])

    def test_fn_and_unknown_refused(self):
        self.assertEqual(encode_layer({core.FN: core.DEFAULT}), encode_layer({}))
        for bad in ({core.FN: combo(0, 4)}, {core.FN: core.DISABLED}, {0: combo(0, 4)}, {14: core.DEFAULT},
                    {41: b"\x02\0\4"}, {41: b"\x02\0\0\0"}, {41: b"\x09\0\0\0"}, {41: b"\x02\0\4\1"}, {41: "text"},
                    {41: b"\x06\x64\0\1"}, {41: b"\x06\0\5\1"}, {41: b"\x05\x02\1\0"}, {41: b"\x03\x92\1\0"}):
            for explicit in (False, True):
                with self.subTest(bad), self.assertRaises(ValueError):
                    encode_layer(bad, explicit)

    def test_builders(self):
        self.assertEqual(macro_binding(2, 1, 7), b"\x06\x02\x01\x07")
        self.assertEqual(combo(0x05), b"\x02\x05\0\0")
        for bad in (lambda: combo(0), lambda: combo(256, 4), lambda: combo(0, 3), lambda: macro_binding(100, 0),
                    lambda: macro_binding(0, 5), lambda: macro_binding(0, 1, 0), lambda: macro_binding(0, 1, 256)):
            self.assertRaises(ValueError, bad)

    def test_categories(self):
        for title in ("Letters", "Numbers", "Function keys", "Navigation", "Numpad", "Modifiers", "Media", "Mouse",
                      "System", "Shortcuts", "Macros", "Disable"):
            self.assertTrue(core.CATEGORIES[title])
        for group in core.CATEGORIES.values():
            for name, code in group.items():
                encode_layer({41: code})
                self.assertNotIn("Unknown", describe(code))
        c = core.CATEGORIES
        self.assertEqual((c["Media"]["Volume up"], c["Media"]["Play / pause"], c["Mouse"]["Wheel down"]),
                         (b"\x03\xe9\0\0", b"\x03\xcd\0\0", b"\x01\x03\xff\0"))
        self.assertEqual((c["Modifiers"]["Right Win"], c["Letters"]["Z"]), (b"\x02\x80\0\0", b"\x02\0\x1d\0"))

    def test_describe(self):
        macros = [Macro("Hello")]
        for code, text in ((core.DEFAULT, "Default"), (core.DISABLED, "Disabled"), (combo(3, 0x2A), "Ctrl + Shift + Backspace"),
                           (combo(1, 6), "Copy"), (combo(5), "Ctrl + Alt"), (macro_binding(0, 0), "Macro: Hello"),
                           (macro_binding(0, 1, 3), "Macro: Hello, 3 times"), (macro_binding(0, 3), "Macro: Hello, while held"),
                           (macro_binding(4, 0), "Macro: 5 (missing)"), (b"\x09\0\0\0", "Unknown 09 00 00 00")):
            self.assertEqual(describe(code, macros), text)


class Macros(unittest.TestCase):
    def test_example(self):
        data = encode_macros([Macro("a", [Event("key", 4, True, 10), Event("key", 4, False, 300)])])
        self.assertEqual(data[:8], bytes.fromhex("90 01 00 00 00 00 00 00"))
        self.assertEqual(data[400:408], b"\x04" + bytes(7))
        self.assertEqual(data[408:424], bytes.fromhex("00 00 04 B0 0A 00 00 50 00 00 04 30 2C 01 00 50"))
        self.assertEqual((len(data), data[-2:]), (7 * 64, b"\xaa\x55"))

    def test_mouse_empty_and_minimum_delay(self):
        data = encode_macros([Macro("none"), Macro("m", [Event("mouse", 2, True, 0), Event("mouse", 2, False, 65535)])])
        self.assertEqual(data[:8], b"\xff\xff\xff\xff\x90\x01\0\0")
        self.assertEqual(data[408:424], bytes.fromhex("00 00 02 90 0A 00 00 50 00 00 02 10 FF FF 00 50"))
        self.assertEqual(encode_macros([])[:400], bytes(400))

    def test_marker_never_touches_a_macro(self):
        for n in range(1, 60):
            data = encode_macros([Macro("m", [Event("key", 4, True)] * n)])
            end = 408 + 8 * n
            self.assertEqual(len(data) // 64, -(-(end + 2) // 64))
            self.assertFalse(any(data[end:-2]))

    def test_limits(self):
        step = Event("key", 4, True)
        self.assertLessEqual(len(encode_macros([Macro("m", [step] * 332)])), 48 * 64)
        self.assertLessEqual(len(encode_macros([Macro("m", [step] * 2)] * 100)), 48 * 64)
        for bad in ([Macro("m", [step] * 333)], [Macro("m")] * 101):
            self.assertRaises(ValueError, encode_macros, bad)
        for e in (Event("key", 3, True), Event("key", 0xE8, True), Event("mouse", 3, True), Event("wheel", 1, True),
                  Event("key", 4, 1), Event("key", 4, True, 65536), Event("key", 4, True, -1)):
            with self.subTest(e), self.assertRaises(ValueError):
                encode_macros([Macro("m", [e])])


class Rest(unittest.TestCase):
    def test_settings(self):
        p = encode_settings(Settings(sleep=3, response=4, fn_toggle=True))
        self.assertEqual((len(p), p[:2], p[-2:], p[5:9]), (64, b"\0\1", b"\xaa\x55", b"\1\3\0\4"))
        for name, position in core.SETTINGS_BYTES.items():
            changed = encode_settings(Settings(**{"sleep": 0, "response": 1, name: 2 if name in ("sleep", "response") else True}))
            self.assertEqual([i for i in range(2, 62) if changed[i] > (i == 8)], [position])
        for bad in (Settings(sleep=4), Settings(response=0), Settings(response=6), Settings(win_lock=1)):
            self.assertRaises(ValueError, encode_settings, bad)

    def test_clock(self):
        self.assertEqual(encode_clock(datetime(2026, 9, 19, 16, 49, 38)),
                         hexed("00 01 5A 1A 09 13 10 31 26 00 06", 62) + b"\xaa\x55")
        self.assertEqual(encode_clock(datetime(2026, 9, 20))[10], 0)  # Sunday
        self.assertRaises(ValueError, encode_clock, datetime(1999, 1, 1))

    def test_screen(self):
        one = encode_screen([FRAME], [50])
        self.assertEqual((len(one), one[:3]), (16 * 4096, b"\x01\x32\0"))
        frames = [bytes([n]) * core.FRAME_BYTES for n in range(3)]
        data = encode_screen(frames, [1, 32, 255])
        self.assertEqual(data[:5], b"\x03\x10\x20\xff\0")
        self.assertEqual(data[256 + core.FRAME_BYTES], 1)
        self.assertEqual(core.decode_screen(data), (frames, [16, 32, 255]))

    def test_screen_limits(self):
        full = encode_screen([FRAME] * 141, [1] * 141)
        self.assertEqual((core.check_screen(full), core.screen_pages(141)), (2231, 2231))
        for frames, delays in (([FRAME] * 142, [1] * 142), ([], []), ([FRAME], [0]), ([FRAME], [256]), ([FRAME], [1, 1]),
                               ([FRAME[:-1]], [1]), ([FRAME + b"\0"], [1])):
            with self.subTest(len(frames)), self.assertRaises(ValueError):
                encode_screen(frames, delays)
        one = encode_screen([FRAME], [50])
        for bad in (full + bytes(4096), one[:-1], one + bytes(4096), one[:-4096], b"\x02" + one[1:], b"\x8e" + full[1:], b"",
                    b"\x01\0" + one[2:]):
            self.assertRaises(ValueError, core.check_screen, bad)


class Profiles(unittest.TestCase):
    def test_round_trip(self):
        for p in (Profile(), full_profile()):
            self.assertEqual(Profile.from_dict(json.loads(json.dumps(p.to_dict()))), p)

    def test_damage(self):
        good = full_profile().to_dict()
        changes = [("format", "x"), ("version", 3), ("name", ""), ("name", 5), ("name", "a\nb"), ("lighting", {}),
                   ("lighting", {**good["lighting"], "speed": 9}), ("lighting", {**good["lighting"], "extra": 1}),
                   ("per_key", {"0": "ff0000"}), ("per_key", {"41": "red"}), ("per_key", []), ("per_key_on", 1),
                   ("base", {"96": "02000400"}), ("base", {"41": "0a000000"}), ("fn", {"x": "02000400"}), ("fn", None),
                   ("macros", [{"name": "x"}]), ("macros", [{"name": "x", "events": [["key", 4]]}]), ("macros", 3),
                   ("settings", {"sleep": 9})]
        for key, value in changes:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                Profile.from_dict({**good, key: value})
        for bad in ([], None, {}, {k: v for k, v in good.items() if k != "fn"}):
            self.assertRaises(ValueError, Profile.from_dict, bad)

    def test_version_1_is_converted(self):
        old = {**full_profile().to_dict(), "version": 1, "base": {"41": "07010000"}, "fn": {"2": "0700ff00"}}
        for was, now in ((0, 2), (1, 2), (2, 3), (4, 5)):
            old["settings"] = {**old["settings"], "response": was}
            p = Profile.from_dict(old)
            self.assertEqual(p.settings.response, now)
        self.assertEqual((p.base[41], p.fn[2]), (core.MOUSE["Left click"], core.MOUSE["Wheel down"]))
        self.assertRaises(ValueError, core.check_binding, b"\x07\1\0\0")
        self.assertEqual(Profile.from_dict(p.to_dict()), p)

    def test_missing_macros(self):
        p = full_profile()
        self.assertEqual(p.missing_macros(), [])
        p.fn[3] = macro_binding(2, 0)
        self.assertEqual(p.missing_macros(), [3])


if __name__ == "__main__":
    unittest.main()
