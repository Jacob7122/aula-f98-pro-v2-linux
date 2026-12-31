import ctypes
import errno
import fcntl
import os
import struct
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ["F98_FAKE"] = "1"  # the real keyboard is refused while this is set

from f98control import core, device
from f98control.core import Event, Lighting, Macro, Profile, Settings, combo, macro_binding
from f98control.device import FIRST, DeviceError, FakeKeyboard, FakeLink, HidrawLink, Paths, find

FRAME = bytes(core.FRAME_BYTES)
CONFIG_DESC = bytes.fromhex("0613ff0901a101150026ff007508954009028102090391020a00ffb102c0")
SCREEN_DESC = bytes.fromhex("0668ff0961a1010962150026ff009540750881020963150026ff0096001075089102c0")


class Base(unittest.TestCase):
    def setUp(self):
        self.kb = FakeKeyboard()
        self.link = self.kb.link
        self.addCleanup(device.Keyboard._stuck.clear)

    def fails(self, kind, call, *args):
        with self.assertRaises(DeviceError) as e:
            call(*args)
        self.assertEqual(e.exception.kind, kind, e.exception)
        return str(e.exception)


class Transactions(Base):
    def check(self, commands, op, data):
        self.assertEqual(self.link.commands, commands)
        self.assertEqual(self.link.memory[op], data)
        self.assertTrue(all(len(p) == 64 for p in self.link.packets))

    def test_ping(self):
        self.kb.ping()
        self.assertEqual([p[:2] for p in self.link.packets], [b"\x04\x18"])
        self.assertEqual(self.link.memory, {})

    def test_lighting(self):
        l = Lighting(1, (255, 0, 0))
        self.kb.set_lighting(l)
        self.check([0x18, 0x13, 0x02, 0xF0], 0x13, core.encode_lighting(l))
        self.assertEqual(self.link.packets[1], bytes((4, 0x13, 0, 0, 0, 0, 0, 0, 1)) + bytes(55))

    def test_colors(self):
        self.kb.set_colors({41: (255, 0, 0)}, 3)
        self.check([0x18, 0x13, 0x02, 0xF0, 0x18, 0x23, 0x02, 0xF0], 0x23, core.encode_colors({41: (255, 0, 0)}))
        self.assertEqual(self.link.memory[0x13], core.encode_custom_mode(3))

    def test_base_layer_is_explicit(self):
        self.kb.set_layer("base", {55: combo(1)})
        self.check([0x18, 0x11, 0x02, 0xF0], 0x11, core.encode_layer({55: combo(1)}, explicit=True))
        self.assertRaises(ValueError, self.kb.set_layer, "tap", {})

    def test_fn_layer(self):
        with mock.patch.object(device, "FN_LAYER_PROVEN", False):
            self.fails("protocol", self.kb.set_layer, "fn", {})
        self.assertEqual(self.link.packets, [])
        self.kb.set_layer("fn", {})
        self.check([0x18, 0x27, 0x02, 0xF0], 0x27, core.encode_layer({}))

    def test_macros(self):
        macros = [Macro("a", [Event("key", 4, True), Event("key", 4, False)])]
        self.kb.set_macros(macros)
        self.check([0x19, 0x15, 0x02], 0x15, core.encode_macros(macros))
        self.assertEqual(self.link.packets[1][8], 7)
        step = Event("key", 4, True)
        self.kb.set_macros([Macro("m", [step] * 332)])      # the longest that fits
        self.assertEqual(self.link.packets[-50][8], 48)

    def test_bootloader_pattern_is_never_sent(self):
        magic = device.BOOTLOADER + bytes(56)
        self.assertRaises(ValueError, self.link.send, magic)
        self.assertRaises(ValueError, self.kb._store, 0x23, bytes(64) + magic + bytes(448))
        self.assertEqual(self.link.packets, [])

    def test_settings_and_clock(self):
        self.kb.set_settings(Settings(sleep=3))
        self.check([0x18, 0x17, 0x02, 0xF0], 0x17, core.encode_settings(Settings(sleep=3)))
        self.assertEqual(self.link.packets[1][:9], bytes((4, 0x17, 1, 0, 0, 0, 0, 0, 1)))
        when = datetime(2026, 9, 19, 16, 49, 38)
        self.kb.set_clock(when)
        self.check([0x18, 0x17, 0x02, 0xF0, 0x18, 0x28, 0x02], 0x28, core.encode_clock(when))

    def test_profile_order(self):
        p, done = Profile(macros=[Macro("a", [Event("key", 4, True)])], base={41: macro_binding(0, 0)}), []
        self.kb.apply_profile(p, done=done.append)
        self.assertEqual(done, ["macros", "base", "fn", "settings", "lighting"])
        p.per_key_on = True
        self.kb.apply_profile(p, ("lighting",))
        self.assertIn(0x23, self.link.memory)

    def test_profile_refused_before_anything_is_sent(self):
        self.assertRaises(ValueError, self.kb.apply_profile, Profile(base={41: macro_binding(0, 0)}))
        with mock.patch.object(device, "FN_LAYER_PROVEN", False):
            self.fails("protocol", self.kb.apply_profile, Profile(fn={41: combo(0, 4)}))
        self.assertEqual(self.link.packets, [])

    def test_delays(self):
        self.kb.set_macros([])
        packets = len(self.link.packets)
        self.assertAlmostEqual(self.link.clock, packets * .035 + 4 * .035 + 2 * .03)


class Allowlist(Base):
    def test_only_known_commands(self):
        self.assertEqual(set(device.COMMANDS),
                         {0x18, 0x02, 0xF0, 0x13, 0x20, 0x23, 0x11, 0x27, 0x19, 0x15, 0x17, 0x28, 0x72})
        for op in range(256):
            for arg in (0, 1, 2):
                for count in (0, 1, 8, 9, 16, 57, 2232):
                    known = device.COMMANDS.get(op)
                    if known and arg == known[0] and known[1] <= count <= known[2]:
                        continue
                    link = FakeLink()
                    with self.assertRaises(ValueError):
                        link.send(bytes((4, op, arg, 0, 0, 0, 0, 0, count & 255, count >> 8)) + bytes(54))
                    self.assertEqual(link.packets, [])

    def test_no_stray_bytes(self):
        for bad in (b"\x05\x18" + bytes(62), bytes(64), b"\x04\x18" + bytes(61), b"\x04\x18\0\1" + bytes(60),
                    b"\x04\x18" + bytes(61) + b"\1", b"\x04\x18" + bytes(63)):
            self.assertRaises(ValueError, self.link.send, bad)
        self.assertRaises(ValueError, self.link.send_page, bytes(4096))
        self.assertEqual(self.link.packets, [])

    def test_data_only_where_announced(self):
        self.link.send(bytes((4, 0x13, 0, 0, 0, 0, 0, 0, 1)) + bytes(55))
        self.link.send(b"\x09" * 64)
        self.assertRaises(ValueError, self.link.send, b"\x09" * 64)

    def test_pages_only_where_announced(self):
        self.link.send(bytes((4, 0x72, 1, 0, 0, 0, 0, 0, 16)) + bytes(55))
        self.assertRaises(ValueError, self.link.send_page, bytes(4095))
        self.assertRaises(ValueError, self.link.send, b"\x04\x02" + bytes(62))
        for _ in range(16):
            self.link.send_page(bytes(4096))
        self.assertRaises(ValueError, self.link.send_page, bytes(4096))

    def test_public_methods_stay_inside(self):
        kb = self.kb
        kb.ping(), kb.set_lighting(Lighting()), kb.set_colors({}), kb.live_frame({}), kb.set_layer("base", {})
        kb.set_macros([]), kb.set_settings(Settings()), kb.set_clock(datetime.now()), kb.upload_screen([FRAME], [50])
        self.assertLessEqual(set(self.link.commands), set(device.COMMANDS))
        n = len(self.link.packets)
        for call in (lambda: kb.set_lighting(Lighting(effect=0x80)), lambda: kb.set_colors({0: (0, 0, 0)}),
                     lambda: kb.set_layer("base", {96: combo(0, 4)}), lambda: kb.set_layer("base", {41: b"\x04\x1f\0\0"}),
                     lambda: kb.upload_screen([FRAME] * 142, [1] * 142), lambda: kb.set_settings(Settings(sleep=9))):
            self.assertRaises(ValueError, call)
        self.assertEqual(len(self.link.packets), n)


class Faults(Base):
    def test_missing_ack_stops_everything(self):
        for bad in (None, 0, 0xFF):
            for step, sent in ((0, 1), (1, 2), (2, 12), (3, 13)):
                with self.subTest(bad=bad, step=step):
                    kb = FakeKeyboard()
                    kb.link.bad_acks = {step: bad}
                    self.fails("protocol", kb.set_layer, "base", {})
                    self.assertEqual(len(kb.link.packets), sent)  # not retried, nothing after it

    def test_refusal_is_not_read_again(self):
        replies = []
        self.link.trace = lambda what, data: what == "reply" and replies.append(data)
        self.link.bad_acks = {0: 0xFF}
        self.fails("protocol", self.kb.ping)
        self.assertEqual(len(replies), 1)

    def test_works_again_after_a_failure(self):
        self.link.bad_acks = {1: 0xFF}
        self.fails("protocol", self.kb.set_layer, "base", {})
        self.kb.set_lighting(Lighting())
        self.link.bad_acks = {len(self.link.commands) + 1: None}  # the command arrives, its answer is lost
        self.assertIn("a few seconds", self.fails("protocol", self.kb.set_layer, "base", {}))
        before = self.link.clock
        self.kb.set_layer("base", {})  # waits until the keyboard has given up on the first one
        self.assertGreater(self.link.clock - before, device.SETTLE_SECONDS)
        self.assertEqual(self.link.memory[0x11], core.encode_layer({}, explicit=True))

    def test_half_sent_table_is_never_committed(self):
        for lost in (0, 4, 8):
            with self.subTest(lost):
                kb = FakeKeyboard()
                kb.link.lost = {lost}
                self.fails("protocol", kb.set_layer, "base", {})
                self.assertEqual(kb.link.commands, [0x18, 0x11])  # its commit was taken for the missing packet
                self.assertEqual(len(kb.link.packets), 12)
                self.assertTrue(kb.live_frame({}))  # ends with a commit of its own, so it has to wait
                self.assertEqual(set(kb.link.memory), {0x20})

    def test_slow_replies(self):
        self.link.slow = 20
        self.kb.set_lighting(Lighting())
        self.assertIn(0x13, self.link.memory)
        self.link.slow = 200
        self.fails("protocol", self.kb.ping)

    def test_missing_echo(self):
        real, self.link._get = self.link._get, lambda: bytes(64)
        self.fails("protocol", self.kb.ping)
        self.link._get = lambda: real() if real()[0] == 4 else b"\x01" * 64  # commands fine, data comes back different
        self.fails("protocol", self.kb.set_lighting, Lighting(5))
        self.assertNotIn(0x13, self.link.memory)

    def test_checksum_resends_once(self):
        calls = {0x13: lambda: self.kb.set_lighting(Lighting()), 0x15: lambda: self.kb.set_macros([]),
                 0x11: lambda: self.kb.set_layer("base", {}), 0x17: lambda: self.kb.set_settings(Settings())}
        for op, call in calls.items():
            with self.subTest(op):
                self.link.commands.clear()
                self.link.bad_sums = 1
                before = self.link.clock
                call()
                self.assertGreater(self.link.clock - before, device.SETTLE_SECONDS)
                self.assertEqual(self.link.commands.count(op), 2)
                self.link.commands.clear()
                self.link.bad_sums = 2
                self.fails("protocol", call)
                self.assertEqual(self.link.commands.count(op), 2)

    def test_checksum_ignored_where_it_is_zero(self):
        self.kb.set_clock(datetime.now())
        self.kb.live_frame({41: (255, 0, 0)})
        self.kb.upload_screen([b"\1" * core.FRAME_BYTES], [50])
        self.assertEqual([self.link.commands.count(op) for op in (0x28, 0x20, 0x72)], [1, 1, 1])

    def test_unplug(self):
        self.link.unplug_after = 4
        self.assertIn("unplugged", self.fails("none", self.kb.set_layer, "base", {}))
        self.assertFalse(self.kb.present())
        self.fails("none", self.kb.ping)
        self.link.replug()
        self.kb.ping()

    def test_other_errors(self):
        with mock.patch.object(self.link, "_set", side_effect=OSError(errno.EPIPE, "Broken pipe")):
            self.fails("io", self.kb.ping)

    def test_closed(self):
        self.kb.close()
        self.assertFalse(self.kb.present())
        self.fails("none", self.kb.ping)


class Live(Base):
    def test_frame(self):
        self.assertTrue(self.kb.live_frame({41: (1, 2, 3)}))
        self.assertEqual(self.link.commands, [0x20, 0x02])
        self.assertEqual(self.link.memory[0x20], core.encode_live({41: (1, 2, 3)}))

    def test_rate(self):
        for _ in range(33):
            self.kb.live_frame({})
        self.assertGreaterEqual(self.link.clock, 32 / 16)
        self.assertLess(self.link.clock, 2.2)

    def test_bad_frames(self):
        """One lost packet costs one frame, because the second commit ends it."""
        self.link.lost = {8 * 2 + 5}
        start = self.link.clock
        self.assertEqual([self.kb.live_frame({}) for _ in range(6)], [True, True, False, True, True, True])
        self.assertLess(self.link.clock - start, 1)
        self.assertEqual(self.link.commands, [0x20, 2] * 2 + [0x20, 2] + [0x20, 2] * 3)

    def test_refused_commit(self):
        self.link.bad_acks = {1: 0xFF}  # as measured: 04 02 00 ff
        self.assertEqual([self.kb.live_frame({}) for _ in range(3)], [False, True, True])
        self.assertEqual(self.link.commands[:4], [0x20, 2, 2, 0x20])

    def test_without_the_second_commit_it_refuses_for_two_seconds(self):
        self.link.lost = {3}
        with mock.patch.object(self.kb, "_end_live_frame"), mock.patch.object(device, "LIVE_BAD_FRAMES", 1000):
            frames = [self.kb.live_frame({}) for _ in range(40)]
        self.assertEqual(frames, sorted(frames))
        self.assertAlmostEqual(frames.count(False), 33, delta=2)  # the real keyboard: 33

    def test_real_fault(self):
        self.link.bad_acks = dict.fromkeys(range(200), 0xFF)
        quiet = device.LIVE_BAD_FRAMES - 1
        self.assertEqual([self.kb.live_frame({}) for _ in range(quiet)], [False] * quiet)
        self.fails("protocol", self.kb.live_frame, {})

    def test_never_commits_another_programs_half_sent_table(self):
        for lost in (0, 3, 8):
            with self.subTest(lost=lost):
                link = device.FakeLink()
                link.lost = {lost}
                self.fails("protocol", device.Keyboard(link).set_layer, "base", {})
                other = device.Keyboard(link)
                frames = [other.live_frame({}) for _ in range(40)]
                self.assertNotIn(0x11, link.memory)
                self.assertTrue(frames[-1])  # and it recovers without an error

    def test_stored_writes_get_no_second_commit(self):
        self.link.bad_acks = {2: 0xFF}
        self.fails("protocol", self.kb.set_layer, "base", {})
        self.assertEqual(self.link.commands, [0x18, 0x11, 0x02])

    def test_unplug_is_reported_at_once(self):
        self.link.unplug_after = 3
        self.fails("none", self.kb.live_frame, {})


class Screen(Base):
    def test_upload(self):
        frames, seen = [bytes([n]) * core.FRAME_BYTES for n in range(3)], []
        self.kb.upload_screen(frames, [16, 20, 30], lambda *a: seen.append(a))
        self.assertEqual(self.link.commands, [0x18, 0x72, 0x02])
        self.assertEqual(self.link.packets[1][:10], bytes((4, 0x72, 1, 0, 0, 0, 0, 0, 48, 0)))
        self.assertEqual(core.decode_screen(self.link.memory[0x72]), (frames, [16, 20, 30]))
        self.assertEqual((seen[0], seen[-1], len(seen)), ((1, 48), (48, 48), 48))

    def test_largest(self):
        self.kb.upload_screen([FRAME] * 141, [1] * 141)
        self.assertEqual(self.link.packets[1][8:10], (2231).to_bytes(2, "little"))
        self.assertAlmostEqual(device.upload_seconds(141), 323.5, 1)

    def test_checked_again_before_sending(self):
        one = core.encode_screen([FRAME], [50])
        for bad in (one + bytes(4096), b"\x02" + one[1:], bytes(4096 * 2232)):
            kb = FakeKeyboard()
            with mock.patch.object(core, "encode_screen", return_value=bad), self.assertRaises(ValueError):
                kb.upload_screen([FRAME], [50])
            self.assertEqual(kb.link.commands, [0x18])

    def test_page_fails_midway(self):
        self.link.short_page = 5
        self.assertIn("plug it back in once", self.fails("io", self.kb.upload_screen, [FRAME], [50]))
        self.assertEqual(self.link._page, 6)
        packets = len(self.link.packets)
        self.assertIn("Unplug", self.fails("protocol", self.kb.set_lighting, Lighting()))  # until it is replugged
        self.assertEqual(len(self.link.packets), packets)
        self.link.replug()
        self.link.short_page = None
        self.kb.upload_screen([FRAME], [50])

    def test_unplug_midway(self):
        self.link.unplug_after = 9
        self.assertIn("plug it back in once", self.fails("none", self.kb.upload_screen, [FRAME], [50]))

    def test_refused_before_pages(self):
        self.link.bad_acks = {0: 0xFF}
        self.fails("protocol", self.kb.upload_screen, [FRAME], [50])
        self.assertEqual(len(self.link.packets), 1)
        self.kb.ping()  # nothing was started, so nothing is stuck

    def test_silent_pages(self):
        self.link.silent_pages = {3}
        self.kb.upload_screen([FRAME], [50])
        self.assertIn(0x72, self.link.memory)
        self.assertGreater(self.link.clock, 15 * device.PAGE_SECONDS + 1)

    def test_broken_progress_does_not_stop_it(self):
        self.kb.upload_screen([FRAME], [50], lambda *_: 1 / 0)
        self.assertIn(0x72, self.link.memory)

    def test_one_at_a_time(self):
        kb, errors = FakeKeyboard(), []

        def work(n):
            try:
                for _ in range(20):
                    kb.set_lighting(Lighting(n)) if n % 2 else kb.live_frame({})
            except Exception as e:
                errors.append(e)
        threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(errors, [])


class Sysfs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "class").mkdir()

    def node(self, number, usb, interface, desc, product="AULA-F98Pro V2", ids="0003:00000C45:0000800A"):
        hid = self.root / usb / f"{usb}:1.{interface}" / f"hid{number}"
        node = self.root / "class" / f"hidraw{number}"
        hid.mkdir(parents=True), node.mkdir()
        (hid / "uevent").write_text(f"DRIVER=hid-generic\nHID_ID={ids}\nHID_NAME=SONiX {product}\n")
        (hid / "report_descriptor").write_bytes(desc)
        (self.root / usb / "product").write_text(product + "\n")
        (node / "dev").write_text(f"243:{number}\n")
        (node / "device").symlink_to(hid)

    def find(self):
        return find(self.root / "class", "/fake")

    def test_found(self):
        self.node(1, "1-1", 0, b"\x05\x01\x09\x06\xa1")
        self.node(8, "1-1", 1, b"\x05\x0c\x09\x01\xa1")
        self.node(9, "1-1", 2, SCREEN_DESC)
        self.node(10, "1-1", 3, CONFIG_DESC)
        self.assertEqual(self.find(), Paths("/fake/hidraw10", "/fake/hidraw9", "243:10", "243:9"))

    def test_first_f98_pro(self):
        self.node(3, "1-1", 3, CONFIG_DESC, FIRST)      # its screen may be missing: only pictures need it
        self.assertEqual(self.find(), Paths("/fake/hidraw3", "", "243:3", "", FIRST))
        self.node(2, "1-1b", 2, SCREEN_DESC, FIRST)
        self.node(4, "1-1b", 3, CONFIG_DESC, FIRST)
        self.node(8, "1-2", 2, SCREEN_DESC)
        self.node(9, "1-2", 3, CONFIG_DESC)
        self.assertEqual(self.find(), Paths("/fake/hidraw9", "/fake/hidraw8", "243:9", "243:8"))    # the V2 goes first

    def usb(self, usb="1-1", product=FIRST, told=b"\x09\x02" + device.NO_INPUT, busnum="5\n", devnum="16\n"):
        """A keyboard whose settings interface has no HID driver"""
        self.node(5, usb, 2, SCREEN_DESC, product)
        for name, value in (("descriptors", told), ("busnum", busnum), ("devnum", devnum), ("dev", "189:527\n")):
            if value is not None:
                (self.root / usb / name).write_bytes(value if isinstance(value, bytes) else value.encode())

    def test_first_f98_pro_without_hidraw(self):
        self.usb()
        self.assertEqual(self.find(), Paths("/fake/bus/usb/005/016", "/fake/hidraw5", "189:527", "243:5", FIRST))
        self.node(6, "1-1", 3, CONFIG_DESC, FIRST)
        self.assertEqual(self.find(), Paths("/fake/hidraw6", "/fake/hidraw5", "243:6", "243:5", FIRST))

    def test_usb_only_when_it_fits(self):
        for change in (dict(told=b"\x09\x02"), dict(told=device.NO_INPUT[:-1]), dict(told=None), dict(busnum=None), dict(devnum=None),
                       dict(devnum="x\n"), dict(product=device.PRODUCT)):
            with self.subTest(change), tempfile.TemporaryDirectory() as tmp:
                self.root = Path(tmp)
                (self.root / "class").mkdir()
                self.usb(**change)
                self.assertIsNone(self.find())

    def test_others_ignored(self):
        self.assertIsNone(self.find())
        for n, (product, ids) in enumerate((("AULA-F98Pro ", "0003:00000C45:0000800A"), ("AULA-F98Pro V3", "0003:00000C45:0000800A"),
                                            ("AULA-F98Pro V2 ", "0003:00000C45:0000800A"), ("AULA-F98Pro V2", "0003:0000258A:0000010C"))):
            self.node(2 * n, f"2-{n}", 2, SCREEN_DESC, product, ids)
            self.node(2 * n + 1, f"2-{n}", 3, CONFIG_DESC, product, ids)
        self.assertIsNone(self.find())

    def test_both_from_one_keyboard(self):
        self.node(1, "1-1", 3, CONFIG_DESC)
        self.assertIsNone(self.find())
        self.node(2, "1-2", 2, SCREEN_DESC)
        self.assertIsNone(self.find())
        self.node(3, "1-2", 3, CONFIG_DESC)
        self.assertEqual(self.find().config, "/fake/hidraw3")
        (self.root / "class/hidraw9").mkdir()  # disappears while looking


class First(unittest.TestCase):
    """The first F98 Pro: the same commands, but no Fn layer"""
    def test_limits(self):
        link = FakeLink()
        link.product = FIRST
        kb = device.Keyboard(link)
        self.assertIn("first version", kb.name)
        kb.set_lighting(core.Lighting())
        kb.set_layer("base", {})
        kb.set_settings(core.Settings())
        kb.set_clock(datetime(2026, 12, 31))
        kb.apply_profile(core.Profile())                # an empty Fn layer is left out
        self.assertNotIn(device.FN, link.memory)
        before = dict(link.memory)
        with self.assertRaises(DeviceError):
            kb.set_layer("fn", {})
        self.assertEqual(link.memory, before)
        self.assertTrue(device.Keyboard(FakeLink()).fn_open)

    def test_pictures(self):
        link = FakeLink()
        link.product = FIRST
        kb = device.Keyboard(link)
        kb.upload_screen([FRAME] * 141, [50] * 141)
        self.assertEqual(link.commands, [0x18, 0x72, 0x02])
        self.assertEqual(link.packets[1][8:10], (2231).to_bytes(2, "little"))
        sent = len(link.packets)
        with self.assertRaises(ValueError):             # more would run over the menu's own graphics
            kb.upload_screen([FRAME] * 142, [50] * 142)
        self.assertEqual(len(link.packets), sent)

    def test_screen_missing(self):
        link = device.HidrawLink.__new__(device.HidrawLink)
        link.paths, link.screen = Paths("/fake/hidraw3", "", "243:3", "", FIRST), None
        with mock.patch.object(device, "_open") as opened, self.assertRaises(DeviceError) as e:
            link.open_screen()
        self.assertEqual(str(e.exception), device.NO_SCREEN)
        opened.assert_not_called()


class Missing(unittest.TestCase):
    """What the user is told when no keyboard was found"""
    def why(self, *devices):
        with tempfile.TemporaryDirectory() as tmp:
            for n, (vendor, product, name) in enumerate(devices):
                d = Path(tmp) / f"1-{n}"
                d.mkdir()
                (d / "idVendor").write_text(vendor + "\n"), (d / "idProduct").write_text(product + "\n")
                if name is not None:
                    (d / "product").write_text(name + "\n")
            (Path(tmp) / "usb1:1.0").mkdir()    # an interface has none of these files
            return device.why_missing(tmp)

    def test_reasons(self):
        mouse = "046d", "c53f", "USB Receiver"
        self.assertEqual(self.why().kind, "none")
        self.assertEqual(self.why(mouse, ("258a", "010c", "Gaming Keyboard")).kind, "none")
        for name in ("AULA-F108Pro", "AULA-F98Pro V3", "AULA-F98Pro V2 "):
            e = self.why(mouse, ("0c45", "800a", name))
            self.assertEqual(e.kind, "model")
            self.assertIn(f'"{name}"', str(e))
        self.assertIn("no name", str(self.why(("0c45", "800a", None))))
        self.assertEqual(self.why(("0c45", "7140", None)).kind, "boot")
        self.assertEqual(self.why(("0c45", "800a", "AULA-F98Pro V3"), ("0c45", "800a", "AULA-F98Pro V2")).kind, "partial")
        self.assertEqual(self.why(("0c45", "800a", FIRST)).kind, "partial")
        self.assertIn("does not see it at all", str(self.why()))
        self.assertNotIn("\x1b", str(self.why(("0c45", "800a", "\x1b[31mX" + "y" * 200))))


class Seen(unittest.TestCase):
    def test_lists_only_keyboards(self):
        with tempfile.TemporaryDirectory() as tmp:
            for n, (usb_id, name, protocol) in enumerate((("258a:010c", "Gaming\x1b Keyboard ", "01"), ("046d:c077", "Mouse", "02"),
                                                          ("1234:5678", None, "01"))):
                d = Path(tmp, f"1-{n}")
                (d / f"1-{n}:1.0").mkdir(parents=True)
                (d / "idVendor").write_text(usb_id[:4] + "\n"), (d / "idProduct").write_text(usb_id[5:] + "\n")
                if name:
                    (d / "product").write_text(name + "\n")
                (d / f"1-{n}:1.0/bInterfaceClass").write_text("03\n"), (d / f"1-{n}:1.0/bInterfaceProtocol").write_text(protocol + "\n")
            self.assertEqual(device.keyboards(tmp), ["Gaming Keyboard (258a:010c)", "no name (1234:5678)"])
            e = device.why_missing(tmp)
            self.assertEqual(e.kind, "none")
            self.assertIn("258a:010c", str(e))


class Hidraw(unittest.TestCase):
    """The Linux part, on ordinary files, with the ioctl replaced."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config, self.screen = Path(tmp.name, "config"), Path(tmp.name, "screen")
        self.config.touch(), self.screen.touch()
        self.paths = Paths(str(self.config), str(self.screen), "0:0", "0:0")
        self.fake, self.calls = FakeLink(), []
        for name, new in (("fake_wanted", lambda: False), ("find", mock.Mock(side_effect=AssertionError))):
            patch = mock.patch.object(device, name, new)
            patch.start(), self.addCleanup(patch.stop)
        patch = mock.patch.object(device.fcntl, "ioctl", self.ioctl)
        patch.start(), self.addCleanup(patch.stop)

    def ioctl(self, fd, request, buf):
        self.assertTrue(os.path.samestat(os.fstat(fd), os.stat(self.config)))
        self.calls.append((request, len(buf)))
        if request == 0xC0414806:
            self.assertEqual(buf[0], 0)
            self.fake._set(bytes(buf))
        else:
            buf[1:] = self.fake._get()
        return 65

    def open(self):
        link = HidrawLink(self.paths)
        self.addCleanup(link.close)
        link.sleep = lambda s: None
        return link

    def test_requests(self):
        kb = device.Keyboard(self.open())
        kb.set_lighting(Lighting(3))
        self.assertEqual(set(self.calls), {(0xC0414806, 65), (0xC0414807, 65)})
        self.assertIn(0x13, self.fake.memory)

    def test_pages_use_write(self):
        link = self.open()
        link.open_screen()
        link.restart()
        link.send(bytes((4, 0x72, 1, 0, 0, 0, 0, 0, 16)) + bytes(55))
        link.send_page(b"\0\1" * 2048)
        self.assertEqual(self.screen.read_bytes(), b"\0" + b"\0\1" * 2048)
        self.assertEqual(len(self.calls), 1)
        link.close_screen()

    def test_no_permission(self):
        with mock.patch.object(device.os, "open", side_effect=PermissionError), self.assertRaises(DeviceError) as e:
            HidrawLink(self.paths)
        self.assertEqual(e.exception.kind, "noperm")
        self.assertIn("udev", str(e.exception))

    def test_wrong_file(self):
        for paths in (self.paths._replace(config_dev="243:10"), self.paths._replace(config=str(self.config) + "x")):
            with self.assertRaises(DeviceError) as e:
                HidrawLink(paths)
            self.assertEqual(e.exception.kind, "none")

    def test_replugged(self):
        link = self.open()
        self.assertTrue(link.present())
        new = self.config.with_name("new")
        new.touch()
        new.replace(self.config)
        self.assertFalse(link.present())

    def test_busy(self):
        one, two = self.open(), self.open()
        with one.exclusive(), mock.patch.object(device.time, "monotonic", side_effect=range(100)), \
                self.assertRaises(DeviceError) as e, two.exclusive():
            pass
        self.assertEqual(e.exception.kind, "busy")
        with two.exclusive():
            pass

    def test_not_found_and_fake_mode(self):
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(device, "find", lambda: None), \
                mock.patch.object(device.why_missing, "__defaults__", (empty,)), self.assertRaises(DeviceError) as e:
            HidrawLink()    # the empty folder: no keyboard that is really plugged in
        self.assertEqual(e.exception.kind, "none")
        with mock.patch.object(device, "fake_wanted", lambda: True):
            self.assertRaises(DeviceError, HidrawLink, self.paths)
            self.assertIsInstance(device.connect(), FakeKeyboard)


class Usb(unittest.TestCase):
    """The settings interface without a HID driver, on an ordinary file, with the ioctl replaced."""
    CLAIM, RELEASE, CONTROL = 0x8004550F, 0x80045510, 0xC0185500

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name, "bus/usb/005/016")
        self.file.parent.mkdir(parents=True)
        self.file.touch()
        self.fake, self.calls, self.errors, self.short = FakeLink(), [], {}, False
        self.addCleanup(device.Keyboard._stuck.clear)
        for target, name, new in ((device, "fake_wanted", lambda: False), (device, "find", mock.Mock(side_effect=AssertionError)),
                                  (device.fcntl, "ioctl", self.ioctl)):
            patch = mock.patch.object(target, name, new)
            patch.start(), self.addCleanup(patch.stop)

    def locked(self):
        with open(self.file) as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
        return False

    def ioctl(self, fd, request, buf):
        self.assertTrue(os.path.samestat(os.fstat(fd), os.stat(self.file)))
        self.assertTrue(self.locked(), "used without the lock")
        name = {self.CLAIM: "claim", self.RELEASE: "release", self.CONTROL: "control"}[request]
        if name != "control":
            self.assertEqual(bytes(buf), struct.pack("I", 3))
        else:
            kind, req, value, index, size, timeout, where = struct.unpack("@BBHHHIP", buf)
            self.assertEqual((value, index, size), (0x0300, 3, 64))
            self.assertGreater(timeout, 0)
            name = {(0x21, 9): "set", (0xA1, 1): "get"}[kind, req]
        self.calls.append(name)
        if name in self.errors:
            raise OSError(self.errors[name], os.strerror(self.errors[name]))
        if name == "set":
            self.fake._set(b"\0" + ctypes.string_at(where, 64))
        elif name == "get":
            ctypes.memmove(where, bytes(self.fake._get()), 64)
        return (63 if self.short else 64) if name in ("set", "get") else 0

    def open(self):
        link = HidrawLink(Paths(str(self.file), "", "0:0", "", FIRST))
        self.addCleanup(link.close)
        link.sleep = lambda s: None
        return link

    def test_commands(self):
        link = self.open()
        self.assertEqual(self.calls, [])        # opening alone claims nothing
        device.Keyboard(link).set_lighting(Lighting(3))
        self.assertEqual(self.fake.memory[0x13], core.encode_lighting(Lighting(3)))
        self.assertEqual(self.fake.packets[0][:2], b"\x04\x18")      # no report number in front
        self.assertEqual((self.calls[0], self.calls[-1]), ("claim", "release"))
        self.assertEqual((self.calls.count("claim"), self.calls.count("release")), (1, 1))
        self.assertEqual(set(self.calls[1:-1]), {"set", "get"})
        self.assertFalse(self.locked())

    def test_released_after_an_error(self):
        link = self.open()
        for errors in ({}, {"release": errno.ENODEV}):  # a failed release must not hide the first error
            self.calls, self.errors = [], errors
            with self.assertRaisesRegex(ValueError, "first"), link.exclusive():
                raise ValueError("first")
            self.assertEqual(self.calls, ["claim", "release"])
            self.assertFalse(self.locked())

    def test_claimed_by_another_program(self):
        link = self.open()
        self.errors = {"claim": errno.EBUSY}
        with self.assertRaises(DeviceError) as e, link.exclusive():
            self.fail("must not get here")
        self.assertEqual((e.exception.kind, self.calls), ("busy", ["claim"]))
        self.assertFalse(self.locked())
        self.errors = {}
        with link.exclusive():
            pass

    def test_unplugged(self):
        link = self.open()
        self.errors = dict.fromkeys(("claim", "release", "set", "get"), errno.ENODEV)
        with self.assertRaises(DeviceError):
            device.Keyboard(link).ping()
        self.assertFalse(self.locked())

    def test_short_transfers(self):
        link = self.open()
        self.short = True
        with link.exclusive():
            for call in (lambda: link._set(b"\0\4\x18" + bytes(62)), link._get):
                with self.assertRaises(OSError) as e:
                    call()
                self.assertEqual(e.exception.errno, errno.EIO)


if __name__ == "__main__":
    unittest.main()
