"""The F98 OS link: the app's class on one end of a simulated cable, the compiled firmware code on the other.
Needs a C compiler and make for that; the rest runs without. No real device is ever looked for."""
import contextlib
import io
import os
import random
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ["F98_FAKE"] = "1"

import numpy as np
from PIL import Image

from f98control import cli, device, f98os
from f98control.device import DeviceError

LINK = Path(__file__).resolve().parents[1] / "firmware" / "link"
HAVE_C = LINK.is_dir() and shutil.which("cc") and shutil.which("make")


def pictures(kind, n=4, w=240, h=135):
    r = np.random.default_rng(3)
    y, x = np.mgrid[:h, :w]
    if kind == "noise":
        return r.integers(0, 65536, (n, h, w), np.uint16)
    if kind == "flat":
        return np.stack([np.full((h, w), 1000 * k, np.uint16) for k in range(n)])
    if kind == "gradient":
        return np.stack([((x + 4 * k) * 31 // (w + 4 * n) << 11 | y * 63 // h << 5 | x * 31 // w).astype(np.uint16)
                         for k in range(n)])
    out = np.zeros((n, h, w), np.uint16)  # a square that moves over speckles
    out[:] = np.where(r.random((h, w)) < .05, 0xFFFF, 0x0841)
    for k in range(n):
        out[k, 20:60, 10 * k:10 * k + 40] = 0xF800
    return out


CLIP = {k: f98os.encode_clip(pictures(k), [40] * 4) for k in ("gradient", "square")}
CLIP["small"] = f98os.encode_clip(pictures("flat", 1), [100])


class Cable(f98os.Link):
    """The keyboard is a program of its own; time is simulated. `faults` is the chance that a report is lost,
    doubled, delayed (and so overtaken) or damaged, each way."""

    def __init__(self, faults=0.0, seed=0):
        self.board = subprocess.Popen([LINK / "build" / "cable"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.random, self.faults = random.Random(seed), faults
        self.clock, self.inbox, self.late = 0.0, [], []
        self.unplug_at = None
        self.plugged, self.sent = True, 0

    def stop(self):
        self.board.stdin.close()
        self.board.stdout.close()
        return self.board.wait(10)

    # the pipe
    def tell(self, command, data=b""):
        self.board.stdin.write(command + data)

    def ask(self, command, size, data=b""):
        self.tell(command, data)
        self.board.stdin.flush()
        answer = self.board.stdout.read(size)
        if len(answer) != size:
            raise AssertionError(f"The keyboard's program ended with {self.board.wait()}")
        return answer

    def numbers(self):
        return dict(zip(("faults", "most", "off", "slot", "saves", "writes", "pushes", "resets"),
                        struct.unpack("<8I", self.ask(b"Q", 32))))

    def stored(self, slot):
        size = int.from_bytes(self.ask(b"C", 4, bytes((slot,))), "little")
        return self.board.stdout.read(size)

    def decoded(self, slot, w=240, h=135):
        n = int.from_bytes(self.ask(b"D", 4, bytes((slot,))), "little")
        return np.frombuffer(self.board.stdout.read(n * w * h * 2), "<u2").reshape(n, h, w)

    def speed(self, erase, program, loop):
        self.tell(b"V", struct.pack("<3I", erase, program, loop))

    def power(self, steps):
        self.tell(b"L", struct.pack("<i", steps))

    def restart(self):
        self.tell(b"B")
        self.plugged, self.unplug_at, self.inbox, self.late = True, None, [], []

    # Link
    def now(self): return self.clock

    def sleep(self, seconds):
        self.clock += seconds
        n = int.from_bytes(self.ask(b"T", 4, struct.pack("<I", round(seconds * 1e6))), "little")
        data = self.board.stdout.read(n * 32)
        for i in range(n):
            self._spoil(data[i * 32:i * 32 + 32], self.inbox.append, "in")

    def _spoil(self, report, deliver, way):
        for late in [x for x in self.late if x[0] == way]:
            if self.random.random() < .3:
                self.late.remove(late)
                deliver(late[1])
        if self.random.random() >= self.faults:
            return deliver(report)
        kind = self.random.randrange(4)
        if kind == 1:
            deliver(report), deliver(report)
        elif kind == 2:
            self.late.append((way, report))
        elif kind == 3:
            bad = bytearray(report)
            for _ in range(self.random.randint(1, 4)):
                bad[self.random.randrange(32)] ^= 1 << self.random.randrange(8)
            deliver(bytes(bad))

    def _check(self):
        if self.unplug_at is not None and self.sent >= self.unplug_at:
            self.plugged = False
        if not self.plugged:
            raise OSError(19, "No such device")

    def send(self, report):
        assert len(report) == 32
        self._check()
        self.sent += 1
        self._spoil(report, lambda r: self.tell(b"R", r), "out")
        self.sleep(.001)  # one report in each frame of the bus

    def receive(self, timeout):
        self._check()
        while not self.inbox and timeout > 0:
            self.sleep(.001)
            timeout -= .001
        return self.inbox.pop(0) if self.inbox else None


@unittest.skipUnless(HAVE_C, "needs the firmware folder, a C compiler and make")
class WithFirmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["make", "-s", "-C", LINK, "cable"], check=True, timeout=300)

    def cable(self, *args, **kw):
        c = Cable(*args, **kw)
        self.addCleanup(lambda: (self.healthy(c), self.assertEqual(c.stop(), 0)))
        return c

    def healthy(self, c):
        n = c.numbers()
        self.assertEqual((n["faults"], n["resets"]), (0, 0))
        self.assertLessEqual(n["most"], 1)  # one step of the chip in each pass of the main loop

    def test_everyday(self):
        c = self.cable()
        kb = f98os.Keyboard(c)
        self.assertEqual(kb.identity[2:], (240, 135, 8))
        self.assertIsNone(kb.status().time)
        when = datetime(2026, 12, 31, 23, 59, 58)
        kb.set_time(when)
        self.assertEqual((kb.status().time, kb.status().battery), (when, 77))
        settings = kb.settings()
        self.assertEqual(tuple(settings), f98os.SETTINGS)
        for name, (_, count) in settings.items():
            if name not in ("pong", "slot"):
                kb.set_setting(name, count - 1)
                self.assertEqual(kb.settings()[name], (count - 1, count))
                self.assertRaises(ValueError, kb.set_setting, name, count)
        c.sleep(5)
        self.assertGreater(c.numbers()["saves"], 0)  # the core has seen and stored them
        self.assertEqual(c.ask(b"G", 1, b"\x01")[0], settings["brightness"][1] - 1)
        self.assertRaises(ValueError, kb.set_setting, "pong", 0)

        seen = []
        kb.upload(2, CLIP["square"], lambda *a: seen.append(a))
        self.assertEqual(seen[0], (0, len(CLIP["square"])))
        self.assertEqual(seen[-1], (len(CLIP["square"]),) * 2)
        self.assertEqual(c.stored(2), CLIP["square"])
        self.assertEqual(kb.slots(), [0, len(CLIP["square"])] + [0] * 6)
        kb.set_setting("slot", 2)
        c.sleep(1)
        self.assertEqual(c.numbers()["slot"], 2)
        kb.upload(8, CLIP["small"])
        kb.upload(2, CLIP["gradient"])  # replaced while it is shown
        c.sleep(1)
        self.assertEqual((c.numbers()["slot"], kb.settings()["slot"][0]), (2, 2))
        self.assertEqual(c.stored(2), CLIP["gradient"])
        kb.erase(2)
        c.sleep(1)
        self.assertEqual((c.stored(2), c.stored(8), kb.settings()["slot"][0]), (b"", CLIP["small"], 0))
        for bad in (0, 9, -1):
            self.assertRaises(ValueError, kb.erase, bad)
            self.assertRaises(ValueError, kb.upload, bad, CLIP["small"])

    def test_refused_clips(self):
        c = self.cable()
        kb = f98os.Keyboard(c)
        kb.upload(1, CLIP["small"])
        self.assertRaises(ValueError, kb.upload, 1, b"GIF89a" * 100)
        self.assertRaises(ValueError, kb.upload, 1, CLIP["small"][:-1])
        self.assertRaises(ValueError, kb.upload, 1, f98os.encode_clip(pictures("flat", 1, 128, 128), [9]))
        huge = f98os.encode_clip(pictures("noise", 40), [40] * 40)
        with self.assertRaisesRegex(DeviceError, "free space"):
            kb.upload(1, huge)
        with mock.patch.object(f98os, "check_clip", return_value=(240, 135)):  # the keyboard checks for itself
            for bad in (bytes(5000), CLIP["small"][:-1] + b"\x55", b"F98A" + bytes(60)):
                with self.assertRaisesRegex(DeviceError, "damaged"):
                    kb.upload(1, bad)
        self.assertEqual(c.stored(1), CLIP["small"])

    def test_bad_cable(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                c = self.cable(faults=(.01, .05, .2)[seed % 3], seed=seed)
                kb = f98os.Keyboard(c)
                clip = CLIP["square"]
                kb.upload(3, clip)
                self.assertEqual(c.stored(3), clip)
                kb.upload(4, CLIP["small"])
                for value in (3, 1, 4, 2, 0):
                    kb.set_setting("brightness", value)
                    self.assertEqual(kb.settings()["brightness"][0], value)
                kb.erase(3)
                self.assertEqual((c.stored(3), c.stored(4)), (b"", CLIP["small"]))

    def test_slow_chip(self):
        c = self.cable(faults=.02, seed=5)
        c.speed(400000, 3000, 3000)
        kb = f98os.Keyboard(c)
        kb.upload(1, CLIP["gradient"])
        self.assertEqual(c.stored(1), CLIP["gradient"])

    def test_unplugged(self):
        """At any moment; keyboards with a battery run on, and the upload goes on after plugging in again."""
        old, new = CLIP["small"], CLIP["square"]
        c = self.cable()
        f98os.Keyboard(c).upload(1, old)
        start = c.sent
        f98os.Keyboard(c).upload(1, new)
        whole = c.sent - start
        for n in random.Random(1).sample(range(whole), 25) + [0, 1, 2, whole - 2, whole - 1]:
            f98os.Keyboard(c).upload(1, old)
            c.unplug_at = c.sent + n
            with self.assertRaises(DeviceError) as e:
                f98os.Keyboard(c).upload(1, new)
            self.assertEqual(e.exception.kind, "none")
            c.plugged, c.unplug_at = True, None
            c.sleep(.5)
            left = c.stored(1)
            self.assertIn(left, (old, new))
            before = c.sent
            f98os.Keyboard(c).upload(1, new)
            if left == old:
                self.assertLess(c.sent - before, whole - n + 80)  # went on where it was
            self.assertEqual(c.stored(1), new)

    def test_power_cut(self):
        """At every erase and program of an upload that replaces a clip."""
        old, new = CLIP["small"], CLIP["square"]
        c = self.cable()
        f98os.Keyboard(c).upload(5, CLIP["small"])
        f98os.Keyboard(c).upload(1, old)
        before = c.numbers()["writes"]
        f98os.Keyboard(c).upload(1, new)
        steps = c.numbers()["writes"] - before
        self.assertGreater(steps, 20)
        results = []
        for n in range(steps):
            f98os.Keyboard(c).upload(1, old)
            c.power(n)
            with self.assertRaises(DeviceError):
                f98os.Keyboard(c).upload(1, new)
            self.assertTrue(c.numbers()["off"])
            results.append(c.stored(1))
            self.assertIn(results[-1], (old, new))
            self.assertEqual(c.stored(5), CLIP["small"])
            c.restart()
            self.assertEqual(f98os.Keyboard(c).slots()[0], len(results[-1]))
        self.assertEqual(results.count(new), 0)
        self.assertEqual(c.stored(5), CLIP["small"])

    def test_restart_in_the_middle(self):
        c = self.cable()
        kb = f98os.Keyboard(c)
        kb.upload(1, CLIP["small"])

        def cut(done, total):
            if done > total // 2:
                c.tell(b"B")
        with self.assertRaisesRegex(DeviceError, "not changed"):
            kb.upload(1, CLIP["square"], cut)
        with self.assertRaisesRegex(DeviceError, "restarted"):
            kb.status()
        kb = f98os.Keyboard(c)
        for clip in (CLIP["square"], CLIP["small"], CLIP["gradient"]):
            kb.upload(1, clip)
            self.assertEqual(c.stored(1), clip)
            self.assertEqual(kb.slots()[0], len(clip))

    def test_stopped(self):
        class Stop(BaseException):
            pass

        def stop(done, total):
            if done > total // 3:
                raise Stop
        c = self.cable()
        kb = f98os.Keyboard(c)
        kb.upload(1, CLIP["small"])
        self.assertRaises(Stop, kb.upload, 1, CLIP["square"], stop)
        self.assertEqual(c.stored(1), CLIP["small"])
        kb.erase(1)  # at once, without waiting for the old upload to time out
        with mock.patch.object(kb, "_abort"):
            self.assertRaises(Stop, kb.upload, 1, CLIP["square"], stop)
        kb.upload(2, CLIP["small"])  # ends the one that was left behind
        self.assertEqual((c.stored(1), c.stored(2)), (b"", CLIP["small"]))

    def test_silence(self):
        c = self.cable()
        kb = f98os.Keyboard(c)

        def deaf(done, total):
            if done > total // 2:
                c.faults, c.random.randrange = 1, lambda *_: 0
        start = c.now()
        with self.assertRaisesRegex(DeviceError, "stopped answering"):
            kb.upload(1, CLIP["square"], deaf)
        self.assertLess(c.now() - start, 15)

    def test_encoder_against_the_firmware(self):
        c = self.cable()
        kb = f98os.Keyboard(c)
        for kind in ("noise", "flat", "gradient", "square"):
            for n in (1, 5):
                with self.subTest(kind=kind, n=n):
                    px = pictures(kind, n)
                    kb.upload(1, f98os.encode_clip(px, [30] * n))
                    shown = c.decoded(1)
                    np.testing.assert_array_equal(shown[:n], px)
                    if len(shown) > n:
                        np.testing.assert_array_equal(shown[n], px[0])

    def test_speed(self):
        """500 KB with usual times of a flash chip: 45 ms to erase, 0.7 ms to program, 1 ms a pass."""
        c = self.cable()
        kb = f98os.Keyboard(c)
        body = bytes(500 * 1024 - 64)
        clip = struct.pack("<4sBBHHHHHII32sI", b"F98A", 1, 2, 0, 240, 135, 1, 0, len(body) + 64, zlib.crc32(body),
                           bytes(32), 0)
        clip += struct.pack("<I", zlib.crc32(clip)) + body
        start = c.now()
        kb.upload(1, clip)
        seconds = c.now() - start
        if os.environ.get("F98_SHOW_SPEED"):
            print(f"\n500 KB in {seconds:.1f} s, {c.sent} reports sent")
        self.assertLess(seconds, 45)
        self.assertEqual(kb.slots()[0], len(clip))


class Finder(unittest.TestCase):
    def node(self, root, name, hid_id, descriptor, product="F98"):
        usb = root / "usb" / name
        hid = usb / "if0" / "hid"
        hid.mkdir(parents=True)
        (usb / "product").write_text(product + "\n")
        (hid / "uevent").write_text(f"DRIVER=hid-generic\nHID_ID={hid_id}\n")
        (hid / "report_descriptor").write_bytes(descriptor + bytes(20))
        node = root / "class" / name
        node.mkdir(parents=True)
        (node / "device").symlink_to(hid)
        (node / "dev").write_text("240:7\n")

    def test_never_the_other_firmware(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "class").mkdir()
            self.assertIsNone(f98os.find(root / "class"))
            stock = "0003:00000C45:0000800A"
            self.node(root, "hidraw0", stock, device.CONFIG_USAGE, device.PRODUCT)
            self.node(root, "hidraw1", stock, f98os.USAGE, device.PRODUCT)
            self.node(root, "hidraw2", "0003:0000FEED:0000F982", b"\x05\x01\x09\x06\xa1")  # its keys
            self.node(root, "hidraw3", "0003:00003434:00000361", f98os.USAGE)  # another QMK keyboard
            self.assertIsNone(f98os.find(root / "class"))
            self.node(root, "hidraw4", "0003:0000FEED:0000F982", f98os.USAGE, device.PRODUCT)
            self.assertEqual(f98os.find(root / "class", "/nowhere"), ("/nowhere/hidraw4", "240:7"))
            self.assertIsNone(device.find(root / "class"))

    def test_real_keyboard_is_off_limits_here(self):
        with mock.patch.object(f98os, "find", side_effect=AssertionError):
            self.assertRaises(DeviceError, f98os.HidrawLink)


class Impostor(f98os.Link):
    def __init__(self, answer):
        self.answer, self.sent, self.clock, self.inbox = answer, [], 0.0, []

    def now(self): return self.clock
    def sleep(self, seconds): self.clock += seconds

    def send(self, report):
        self.sent.append(report)
        self.inbox.append(self.answer(report))

    def receive(self, timeout):
        self.clock += .01
        return self.inbox.pop(0) if self.inbox else None


class Identification(unittest.TestCase):
    def test_wrong_answers(self):
        def reply(report, name=b"F98 OS", major=1, nonce=None):
            return f98os.seal(report[:1] + bytes((report[1] | 0x80, report[2], 0)) + name + (nonce or report[7:11])
                              + bytes((major, 0, 240, 0, 135, 0, 8, 12, 24)) + b"0.1.0")
        f98os.Keyboard(Impostor(reply))
        for name, answer in {
                "silent": lambda r: None, "echo": lambda r: r, "refusal of QMK": lambda r: b"\xff" + r[1:],
                "stock": lambda r: bytes(64), "short": lambda r: reply(r)[:20], "noise": lambda r: os.urandom(32),
                "other name": lambda r: reply(r, b"F99 OS"), "recording": lambda r: reply(r, nonce=b"abcd"),
                "newer": lambda r: reply(r, major=2)}.items():
            with self.subTest(name):
                link = Impostor(answer)
                with self.assertRaises(DeviceError):
                    f98os.Keyboard(link)
                self.assertEqual({r[1] for r in link.sent}, {f98os.IDENTIFY})  # nothing else was sent


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp.name}),
                      mock.patch.object(f98os, "find", side_effect=AssertionError),
                      mock.patch.object(device, "find", side_effect=AssertionError)):
            patch.start(), self.addCleanup(patch.stop)

    def run_cli(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                result = cli.main(list(args))
            except SystemExit as e:
                result = e.code
        self.assertEqual(result, code, out.getvalue())
        return out.getvalue()

    def test_commands(self):
        Image.new("RGB", (60, 40), "red").save(self.dir / "cat.gif")
        text = self.run_cli("os", "status")
        self.assertIn("screen 240x135", text)
        self.assertIn("slot 8      empty", text)
        self.run_cli("os", "time")
        self.run_cli("os", "set", "theme", "3")
        self.assertIn("from 0 to 8", self.run_cli("os", "set", "theme", "99", code=1))
        self.assertIn("brightness", self.run_cli("os", "set", "volume", "1", code=1))
        self.assertIn("Done.", self.run_cli("os", "send", str(self.dir / "cat.gif"), "--slot", "2", "--show"))
        self.run_cli("os", "erase", "2")
        self.assertIn("1 to 8", self.run_cli("os", "erase", "9", code=1))
        self.assertIn("1 to 8", self.run_cli("os", "send", str(self.dir / "cat.gif"), "--slot", "0", code=1))
        self.run_cli("os", "send", str(self.dir / "none.gif"), "--slot", "1", code=1)
        self.run_cli("os", "send", str(self.dir / "cat.gif"), code=2)

    def test_dry_run(self):
        with mock.patch.dict(os.environ, {"F98_FAKE": "0"}), \
                mock.patch.object(f98os, "HidrawLink", side_effect=AssertionError):
            lines = self.run_cli("--dry-run", "os", "erase", "2").splitlines()
            self.assertTrue(all(x.startswith("send   98 ") for x in lines))
            self.assertIn(" 02 00", lines[-2])
            Image.new("RGB", (60, 40), "red").save(self.dir / "cat.png")
            clip = f98os.make_clip(self.dir / "cat.png", 240, 135)
            lines = self.run_cli("--dry-run", "os", "send", str(self.dir / "cat.png"), "--slot", "2").splitlines()
            blocks = [bytes.fromhex(x[7:]) for x in lines if x.startswith("send   98 08")]
            self.assertEqual(b"".join(b[6:30] for b in blocks)[:len(clip)], clip)


if __name__ == "__main__":
    unittest.main()
