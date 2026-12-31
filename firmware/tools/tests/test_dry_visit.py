# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests of dry_visit.py against a pretend bootloader: python3 -m unittest discover -s firmware/tools/tests

The pretend keyboard is a folder that looks like /sys and /dev, and a function in place of ioctl().
No real device is opened: os.open refuses everything below /dev here.
"""
import ast
import contextlib
import ctypes
import errno
import io
import os
import re
import signal
import sys
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parent.parent / "dry_visit.py"
sys.path.insert(0, str(SOURCE.parent))
sys.dont_write_bytecode = True
import dry_visit as dv  # noqa: E402

GOOD = bytes.fromhex("20050000ffff5a5a")
real_open = os.open


def safe_open(path, *args, **kwargs):
    assert not str(path).startswith("/dev"), "a test tried to open a real device"
    return real_open(path, *args, **kwargs)


class Fake:
    """A keyboard with stock firmware and a ROM. Time passes only in sleep() and in slow calls.

    looks     product and version that it keeps when it restarts
    no_input  like 1.07 of the first F98 Pro: interface 3 has no IN endpoint, so Linux makes no hidraw device for it
    """

    def __init__(self, root, identity=GOOD, total=0xB0EF, **quirks):
        self.root, self.identity, self.total, self.quirks = Path(root), identity, total, quirks
        self.sent, self.time, self.state, self.reply, self.events = [], 0.0, "app", bytes(64), []
        self.number, self.hidraw, self.plugged = 5, 3, False
        self.looks, self.no_input, self.claimed = quirks.pop("looks", {}), quirks.pop("no_input", False), None
        (self.root / "dev").mkdir()
        (self.root / "log").mkdir()
        (self.root / "proc").mkdir()
        self.roots = dict(sys_root=str(self.root / "sys"), dev_root=str(self.root / "dev"))
        self.plug()

    # ---- the pretend /sys
    def add(self, port="1-1", usb_id=dv.STOCK_ID, version="0101", product=dv.PRODUCT, number=None,
            descriptor=dv.DESCRIPTOR, no_input=None):
        usb = self.root / "sys/bus/usb/devices" / port
        no_input = usb_id == dv.STOCK_ID and (self.no_input if no_input is None else no_input)
        for i in range(3 if no_input else 4) if usb_id == dv.STOCK_ID else [0]:
            name = f"hidraw{self.hidraw}"
            self.hidraw += 1
            hid = usb / f"{port}:1.{i}/0003:0C45:X.{self.hidraw:04X}"
            (hid / "hidraw" / name).mkdir(parents=True)
            (hid / "hidraw" / name / "dev").write_text("0:0\n")
            (hid.parent / "bInterfaceNumber").write_text(f"{i:02}\n")
            (hid / "report_descriptor").write_bytes(descriptor if i == 3 or usb_id == dv.BOOT_ID else b"\5\1")
            (self.root / "dev" / name).write_bytes(b"")
        for key, value in dict(idVendor=usb_id[:4], idProduct=usb_id[5:], bcdDevice=version, product=product,
                               devnum=number or self.number).items():
            (usb / key).write_text(f"{value}\n")
        if no_input:
            (usb / "descriptors").write_bytes(b"\x12\1" + bytes(16) + dv.NO_INPUT)
            (usb / "busnum").write_text("1\n")
            (usb / "dev").write_text("0:0\n")
            node = self.root / f"dev/bus/usb/001/{int(number or self.number):03}"
            node.parent.mkdir(parents=True, exist_ok=True)
            node.write_bytes(b"")

    def plug(self, **kw):
        if kw.get("usb_id", dv.STOCK_ID) == dv.STOCK_ID:
            kw = {**self.looks, **kw}
        self.add(**kw)
        self.plugged = True

    def unplug(self):
        import shutil
        shutil.rmtree(self.root / "sys/bus/usb/devices/1-1")
        self.plugged = False
        self.number += 1

    # ---- time
    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds
        for event in [e for e in self.events if e[0] <= self.time]:
            self.events.remove(event)
            event[1]()

    def later(self, seconds, action):
        self.events.append((self.time + seconds, action))

    def restart(self, after=1, **kw):
        self.unplug()
        self.state = "gone"

        def up():
            self.plug(**kw)
            self.state = "rom" if kw.get("usb_id") == dv.BOOT_ID else "app"
        if after is not None:
            self.later(after, up)

    # ---- the pretend ioctl
    def ioctl(self, fd, request, buffer):
        os.fstat(fd)  # must be open
        if request == dv.USB_CLAIM:
            assert struct.unpack(dv.CLAIM, buffer)[:2] == (3, 2) and buffer[8:14] == b"usbfs\0"
            self.claimed = 3
            return 0
        if request == dv.USB_CONTROL:
            kind, req, value, index, size, _, where = struct.unpack(dv.CTRL, buffer)
            assert (value, index, size) == (0x300, self.claimed, 64)
            assert (kind, req) in ((0x21, 9), (0xA1, 1))
            data = bytearray(b"\0" + ctypes.string_at(where, 64))
            moved = self.ioctl(fd, dv.SET_FEATURE if req == 9 else dv.GET_FEATURE, data)
            if req == 1:
                ctypes.memmove(where, bytes(data[1:]), 64)
            return moved - 1
        assert len(buffer) == 65 and buffer[0] == 0
        if not self.plugged or self.state == "gone":
            raise OSError(errno.ENODEV, "No such device")
        if request == dv.GET_FEATURE:
            hook = self.quirks.get("on_get")
            if hook:
                hook(self)
            if self.quirks.get("silent"):
                self.time += 5
                raise OSError(errno.ETIMEDOUT, "Connection timed out")
            buffer[1:] = self.reply
            return self.quirks.get("size", 65)
        assert request == dv.SET_FEATURE
        report = bytes(buffer[1:])
        self.sent.append(report)
        hook = self.quirks.get("on_send")
        if hook:
            hook(self, report)
            if self.state == "gone":
                raise OSError(errno.ENODEV, "No such device")
        if self.state == "app":
            if report == dv.MAGIC and not self.quirks.get("deaf"):
                self.state, self.reply = "rom", bytes(64)
            return 65
        op = report[0]
        if op == 1:
            self.answer(report, self.identity)
        elif op == 6:
            self.answer(report, self.total.to_bytes(2, "little") + b"\0\0" + self.identity[4:])
        elif op == 7 and self.quirks.get("stay", 0) > 0:
            self.quirks["stay"] -= 1
        elif op == 7:
            self.restart(self.quirks.get("back", 1))
            if self.quirks.get("leave_error"):
                raise OSError(errno.EPROTO, "Protocol error")
        return 65

    def answer(self, report, data):
        if self.quirks.get("half"):
            data, report = b"", report[:4]
            self.reply = report.ljust(64, b"\0")
        else:
            self.reply = (report[:4] + b"\xfa" * 4 + data).ljust(64, b"\0")

    def names(self):
        table = {dv.MAGIC: "magic", dv.IDENTIFY: "1", dv.CHECKSUM: "6", dv.LEAVE: "7"}
        return " ".join(table[r] for r in self.sent)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        patch = mock.patch("os.open", safe_open)
        patch.start()
        self.addCleanup(patch.stop)

    def visit(self, fake, *argv, word="visit"):
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out):
            code = dv.main(list(argv), ask=lambda _: word, now=fake.now, sleep=fake.sleep,
                           port_type=lambda node: dv.connect(node, fake.ioctl), proc=str(fake.root / "proc"),
                           folder=str(fake.root / "log"), **fake.roots)
        self.text = self.out.getvalue()
        return code

    def logs(self, fake):
        return [p.read_text() for p in (fake.root / "log").iterdir()]


class Visits(Case):
    def test_good(self):
        f = Fake(self.root)
        self.assertEqual(self.visit(f), 0)
        self.assertEqual(f.names(), "magic 1 6 7")
        for part in ("family 32, type 5", "FFFF", "5A5A", "B0EF", "back on the USB", "GO ON"):
            self.assertIn(part, self.text)
        self.assertIn("GO ON", self.logs(f)[0])
        self.assertLess(f.time, 15)

    def test_leave_that_reports_an_error_is_fine(self):
        f = Fake(self.root, leave_error=True)
        self.assertEqual(self.visit(f), 0)

    def test_wrong_chip(self):
        f = Fake(self.root, bytes.fromhex("20030000ffff5a5a"))
        self.assertEqual(self.visit(f), 1)
        self.assertEqual(f.names(), "magic 1 7")
        self.assertIn("another type", self.text)

    def test_code_option(self):
        for option in ("feff", "fbff", "0000"):
            with self.subTest(option), tempfile.TemporaryDirectory(dir=self.root) as root:
                f = Fake(root, bytes.fromhex(f"20050000{option}5a5a"))
                self.assertEqual(self.visit(f), 1)
                self.assertEqual(f.names(), "magic 1 6 7")
                self.assertIn("the code option is not FFFF", self.text)

    def test_security_and_empty_memory(self):
        f = Fake(self.root, bytes.fromhex("20050000ffffa5a5"), total=0)
        self.assertEqual(self.visit(f), 1)
        self.assertIn("unknown security level", self.text)
        self.assertIn("reads as empty", self.text)
        self.assertTrue(f.names().endswith("7"))

    def test_no_answer(self):
        f = Fake(self.root, silent=True)
        self.assertEqual(self.visit(f), 1)
        self.assertEqual(f.names(), "magic 1 7")
        self.assertIn("No valid answer", self.text)
        self.assertLess(f.time, 60)

    def test_magic_ignored(self):
        f = Fake(self.root, deaf=True)
        self.assertEqual(self.visit(f), 1)
        self.assertEqual(f.names(), "magic 1 7 7")
        self.assertIn("No restart of the keyboard was seen", self.text)
        self.assertLess(f.time, 60)

    def test_half_an_answer(self):
        for quirk in (dict(half=True), dict(size=33), dict(size=0)):
            with self.subTest(quirk), tempfile.TemporaryDirectory(dir=self.root) as root:
                f = Fake(root, **quirk)
                self.assertEqual(self.visit(f), 1)
                self.assertEqual(f.names(), "magic 1 7")
                self.assertIn("did not say who it is", self.text)

    def test_disappears_and_returns(self):
        for moment in (dv.MAGIC, dv.IDENTIFY, dv.CHECKSUM):
            with self.subTest(moment[0]), tempfile.TemporaryDirectory(dir=self.root) as root:
                f = Fake(root, on_send=lambda f, r, m=moment: r == m and f.restart(2))
                self.assertEqual(self.visit(f), 1)
                self.assertIn("left the USB", self.text)
                self.assertIn("back on the USB", self.text)
                self.assertIn("STOP", self.text)

    def test_disappears_for_good(self):
        f = Fake(self.root, on_get=lambda f: f.restart(None))
        self.assertEqual(self.visit(f), 1)
        self.assertIn("did not come back", self.text)
        self.assertIn("wait 10 seconds", self.text)
        self.assertLess(f.time, 60)

    def test_turns_into_the_other_id(self):
        def drop(f, report):
            if report == dv.IDENTIFY:
                f.restart(1, usb_id=dv.BOOT_ID, product="")
        f = Fake(self.root, on_send=drop)
        self.assertEqual(self.visit(f), 1)
        self.assertEqual(f.names(), "magic 1 7")  # the 7 went to the bootloader on the same place
        self.assertTrue(f.state == "app" and f.plugged)

    def test_leave_is_repeated_once(self):
        f = Fake(self.root, stay=1)
        self.assertEqual(self.visit(f), 0)
        self.assertEqual(f.names(), "magic 1 6 7 7")

    def test_ctrl_c_at_every_report(self):
        for moment in (dv.MAGIC, dv.IDENTIFY, dv.CHECKSUM, dv.LEAVE):
            for number in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
                with self.subTest((moment[0], number)), tempfile.TemporaryDirectory(dir=self.root) as root:
                    f = Fake(root, on_send=lambda f, r, m=moment, n=number: r == m and os.kill(os.getpid(), n))
                    before = signal.getsignal(number)
                    self.assertEqual(self.visit(f), 1)
                    self.assertEqual(f.names().split()[-1], "7")
                    self.assertEqual(f.names().count("7"), 1)
                    self.assertIn("back on the USB", self.text)
                    self.assertIn("interrupted", self.text)
                    self.assertEqual(signal.getsignal(number), before)

    def test_ctrl_c_before_the_magic_sends_nothing(self):
        f = Fake(self.root)
        f.later(1, lambda: os.kill(os.getpid(), signal.SIGINT))
        self.assertEqual(self.visit(f), 2)
        self.assertEqual(f.sent, [])

    def test_unexpected_error_still_leaves(self):
        def bug(f):
            raise RuntimeError("bug")
        f = Fake(self.root, on_get=bug)
        self.assertEqual(self.visit(f), 1)
        self.assertEqual(f.names(), "magic 1 7")

    def test_closed_terminal_still_leaves(self):
        f = Fake(self.root)
        board = dv.pick(**f.roots)

        class Broken(io.StringIO):
            def write(self, *_):
                raise BrokenPipeError
        log = dv.Log(f.root / "log")
        v = dv.Visit(board, log, lambda n: dv.Port(n, f.ioctl), f.now, f.sleep, **f.roots)
        with contextlib.redirect_stdout(Broken()):
            v.run()
        log.close()
        self.assertEqual(f.names(), "magic 1 6 7")
        self.assertTrue(v.back)


class WithoutHidraw(Case):
    """Firmware 1.07 of the first F98 Pro, as Linux shows it: the settings interface has no driver."""
    LOOKS = {"product": dv.FIRST, "version": "0107"}

    def test_visit_over_the_usb_device(self):
        f = Fake(self.root, no_input=True, looks=self.LOOKS, total=dv.KNOWN[dv.FIRST, "0107"])
        node = dv.control_node(dv.pick(**f.roots))
        self.assertTrue(node.path.endswith("/dev/bus/usb/001/005"), node)
        self.assertEqual(self.visit(f), 0, self.text)
        self.assertEqual((f.names(), f.claimed), ("magic 1 6 7", 3))
        self.assertNotIn("not seen", self.text)

    def test_only_the_four_reports(self):
        f = Fake(self.root, no_input=True, looks=self.LOOKS)
        port = dv.connect(dv.control_node(dv.pick(**f.roots)), f.ioctl)
        self.addCleanup(port.close)
        self.assertIsInstance(port, dv.UsbPort)
        for report in (b"", bytes(64), dv.MAGIC[:-1], dv.MAGIC + b"\0", b"\4" + dv.IDENTIFY[1:], b"\5" + dv.IDENTIFY[1:]):
            with self.assertRaises(ValueError):
                port.send(report)
        self.assertEqual(f.sent, [])
        port.send(dv.IDENTIFY)
        self.assertEqual(f.sent, [dv.IDENTIFY])

    def test_replugged_or_locked(self):
        f = Fake(self.root, no_input=True, looks=self.LOOKS)
        node = dv.control_node(dv.pick(**f.roots))
        with self.assertRaises(dv.Problem):
            dv.connect(node._replace(dev="189:527"), f.ioctl)
        port = dv.connect(node, f.ioctl)
        with self.assertRaises(dv.Problem):
            dv.connect(node, f.ioctl)
        port.close()
        dv.connect(node, f.ioctl).close()
        self.assertEqual(f.sent, [])

    def test_only_for_this_model_and_description(self):
        def without(f, told=None):
            if told is not None:
                (f.root / "sys/bus/usb/devices/1-1/descriptors").write_bytes(told)
            self.assertIsNone(dv.control_node(dv.boards(dv.STOCK_ID, **f.roots)[0]))
            self.assertEqual(self.visit(f), 2)
            self.assertEqual(f.sent, [])
        for looks, told in (({}, None), ({"product": dv.PRODUCT, "version": "0107"}, None),
                            (self.LOOKS, b""), (self.LOOKS, dv.NO_INPUT[:-1] + b"\2")):
            with self.subTest(looks=looks, told=told), tempfile.TemporaryDirectory(dir=self.root) as root:
                without(Fake(root, no_input=True, looks=looks), told)

    def test_unknown_version_comes_back(self):
        f = Fake(self.root, looks={"product": dv.FIRST, "version": "0125"})
        self.visit(f)
        self.assertEqual(f.names(), "magic 1 6 7")
        self.assertNotIn("not seen", self.text)

    def test_something_else_comes_back(self):
        f = Fake(self.root, looks={"product": dv.FIRST, "version": "0125"})
        f.quirks["on_send"] = lambda f, report: f.looks.update(version="0126")
        self.assertEqual(self.visit(f), 1)
        self.assertIn("not seen", self.text)


class Before(Case):
    def refused(self, f, text, **kw):
        self.assertEqual(self.visit(f, **kw), 2)
        self.assertEqual(f.sent, [])
        self.assertIn(text, self.text)

    def test_any_version_of_a_known_name(self):
        for product, version in ((dv.FIRST, "0125"), (dv.PRODUCT, "0110"), (dv.PRODUCT, "")):
            with tempfile.TemporaryDirectory(dir=self.root) as root:
                f = Fake(root)
                f.unplug()
                f.plug(product=product, version=version)
                board = dv.pick(**f.roots)
                self.assertFalse(dv.is_ours(board))
                visit = dv.Visit(board, lambda text: None, dv.Port, f.now, f.sleep, **f.roots)
                visit.sum = 0x1234
                self.assertIn("nothing to compare", "\n".join(dv.judge(visit)[0]))

    def test_other_model_version_interface(self):
        for change in (dict(product="AULA F75Max"), dict(product="AULA-F98Pro V3"), dict(product=""),
                       dict(descriptor=dv.DESCRIPTOR + b"\0")):
            with self.subTest(change), tempfile.TemporaryDirectory(dir=self.root) as root:
                f = Fake(root)
                f.unplug()
                f.plug(**change)
                self.refused(f, "Nothing was sent")

    def test_none_two_or_a_waiting_bootloader(self):
        f = Fake(self.root)
        f.add("1-2")
        self.refused(f, "2 keyboards")
        f.add("1-2", usb_id=dv.BOOT_ID, product="")
        self.refused(f, "already waiting")
        import shutil
        shutil.rmtree(f.root / "sys")
        self.refused(f, "No keyboard")

    def test_other_word_and_lock(self):
        f = Fake(self.root)
        self.refused(f, "Stopped.", word="yes")
        import fcntl
        with open(dv.control_node(dv.pick(**f.roots)).path) as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.refused(f, "talking to the keyboard")

    def test_plan_opens_nothing_and_warns(self):
        f = Fake(self.root)
        app = f.root / "proc/77"
        (app / "fd").mkdir(parents=True)
        (app / "cmdline").write_text("python3\0/x/f98-control/run.py\0")
        (app / "fd/9").symlink_to(dv.control_node(dv.pick(**f.roots)).path)
        with mock.patch("os.open", side_effect=AssertionError("opened something")):
            self.assertEqual(self.visit(f, "--plan"), 2)
        self.assertIn("F98 Control, has the keyboard open (process 77)", self.text)
        self.assertEqual((f.sent, self.logs(f)), ([], []))


class OnlyFourReports(Case):
    def test_everything_else_is_refused(self):
        f = Fake(self.root)
        port = dv.Port(dv.control_node(dv.pick(**f.roots)), f.ioctl)
        self.addCleanup(port.close)
        allowed = {dv.MAGIC, dv.IDENTIFY, dv.CHECKSUM, dv.LEAVE}
        self.assertEqual({r[:8].hex() for r in allowed}, {"aa42895aff7162cc", "01aa550000000000", "06aa550000000000",
                                                          "07aa550000000000"})
        self.assertTrue(all(len(r) == 64 and not any(r[8:]) for r in allowed))
        tries = [bytes([op, 0xAA, 0x55, 0]).ljust(64, b"\0") for op in range(256)]
        tries += [r[:i] + bytes([r[i] ^ 1 << bit]) + r[i + 1:] for r in allowed for i in range(64) for bit in range(8)]
        tries += [b"", bytes(64), dv.LEAVE[:4], b"\0" + dv.LEAVE, dv.LEAVE + b"\0"]
        for report in tries:
            if report in allowed:
                continue
            with self.assertRaises(ValueError):
                port.send(report)
        self.assertEqual(f.sent, [])

    def test_source_has_one_place_that_writes(self):
        tree = ast.parse(SOURCE.read_text())
        # The device is reached from the two port classes only, and every send() starts with the check.
        def users(tree):
            return [(fn.name, ast.unparse(c.args[1])) for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef)
                    for c in ast.walk(fn) if isinstance(c, ast.Call) and ast.unparse(c.func).endswith(("ioctl", ".control"))]
        parts = {c.name: users(c) for c in tree.body if isinstance(c, ast.ClassDef) and users(c)}
        self.assertEqual(parts, {"Port": [("send", "SET_FEATURE"), ("get", "GET_FEATURE")],
                                 "UsbPort": [("__init__", "USB_CLAIM"), ("control", "USB_CONTROL"), ("send", "9"), ("get", "1")]})
        self.assertEqual(len(users(tree)), 6)
        sends = [fn for c in tree.body if isinstance(c, ast.ClassDef) and c.name in parts
                 for fn in c.body if isinstance(fn, ast.FunctionDef) and fn.name == "send"]
        self.assertEqual(len(sends), 2)
        for send in sends:
            self.assertEqual(ast.unparse(send.body[0]).split("\n")[0],
                             "if report not in (MAGIC, IDENTIFY, CHECKSUM, LEAVE):")
            self.assertIsInstance(send.body[0].body[0], ast.Raise)
        calls = {ast.unparse(c.func) for c in ast.walk(tree) if isinstance(c, ast.Call)}
        self.assertFalse(calls & {"os.write", "os.writev", "os.pwrite", "os.sendfile", "exec", "eval", "os.system"})
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertFalse(imported & {"subprocess", "ctypes", "socket", "usb", "hid"})
        self.assertEqual(set(re.findall(r"0([0-9a-f])aa55", SOURCE.read_text().lower())), {"1", "6", "7"})


if __name__ == "__main__":
    unittest.main()
