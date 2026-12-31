# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests of f98flash.py against a pretend bootloader: python3 -m unittest discover -s firmware/tools/tests

The pretend keyboard has 256 KB of memory, a bootloader with a command and a packet mode, two USB IDs, and
starts whatever ends with the "valid" mark. No real device is opened: os.open refuses everything below /dev.
"""
import ast
import contextlib
import ctypes
import errno
import fcntl
import hashlib
import io
import os
import random
import re
import signal
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / "patch")]
import dry_visit as dv  # noqa: E402
import f98flash as fl  # noqa: E402
import f98patch  # noqa: E402
import test_dry_visit as base  # noqa: E402

SOURCE = HERE.parent / "f98flash.py"
PRIVATE = Path.home() / ".cache/f98-firmware-study"


def pretend_stock():
    """Random code with the right frame: no byte of AULA's firmware is needed for the tests."""
    d = bytearray(random.Random(98).randbytes(0x19400).ljust(fl.SIZE - 4, b"\xff") + fl.END_MARK)
    d[0x804:0x808] = f98patch.bl(f98patch.HOOK, f98patch.HOOK_TARGET)
    return bytes(d)


def pretend_patch(stock):
    d, code = bytearray(stock), f98patch.V2.tag.ljust(96, b"\0") + random.Random(5).randbytes(20000)
    d[0x19440:0x19440 + len(code)] = code
    d[0x19400:0x19440] = bytes(range(64))
    d[0x804:0x808] = f98patch.bl(f98patch.HOOK, 0x19400)
    return bytes(d)


STOCK = pretend_stock()
PATCHED = pretend_patch(STOCK)
SUM = fl.word_sum(STOCK)

# The same for the first F98 Pro. Its USB description lies in the image, as in the real one.
CONFIG = bytes.fromhex("09027400040100a032") + random.Random(7).randbytes(82) + dv.NO_INPUT
DEVICE = bytes.fromhex("12010002000000 40 450c 0a80 0701 01020001".replace(" ", ""))


def pretend_first():
    d = bytearray(random.Random(107).randbytes(0x18400).ljust(fl.SIZE - 4, b"\xff") + fl.END_MARK)
    d[0x12000:0x12000 + len(CONFIG)], d[0x8F62:0x8F62 + 18] = CONFIG, DEVICE
    d[0x742:0x746] = f98patch.bl(f98patch.FIRST.hook, f98patch.FIRST.target)
    return bytes(d)


def pretend_first_patch(stock):
    d, code = bytearray(stock), f98patch.FIRST.tag.ljust(96, b"\0") + random.Random(5).randbytes(20000)
    d[0x19440:0x19440 + len(code)] = code
    d[0x19400:0x19440] = bytes(range(64))
    d[0x742:0x746] = f98patch.bl(0x742, 0x19400)
    return bytes(d)


FIRST = pretend_first()
FIRST_PATCHED = pretend_first_patch(FIRST)
FIRST_SHA = hashlib.sha256(FIRST).hexdigest()
# Its firmware 1.20 has an IN endpoint at interface 3, so Linux makes a hidraw device for it
def pretend_120():
    d = bytearray(random.Random(120).randbytes(0x18400).ljust(fl.SIZE - 4, b"\xff") + fl.END_MARK)
    d[0x804:0x808] = f98patch.bl(f98patch.FIRST_120.hook, f98patch.FIRST_120.target)
    return bytes(d)


def pretend_120_patch(stock, tag=f98patch.FIRST_120.tag):
    d, code = bytearray(stock), tag.ljust(96, b"\0") + random.Random(6).randbytes(20000)
    d[0x19440:0x19440 + len(code)] = code
    d[0x19400:0x19440] = bytes(range(64))
    d[0x804:0x808] = f98patch.bl(0x804, 0x19400)
    return bytes(d)


FIRST_120 = pretend_120()
FIRST_120_PATCHED = pretend_120_patch(FIRST_120)
FIRST_120_SHA = hashlib.sha256(FIRST_120).hexdigest()


class Board(base.Fake):
    def __init__(self, root, state="app", memory=None, **quirks):
        settings = bytearray(STOCK)
        settings[0x8000:0x8010] = b"my own settings!"
        self.memory = bytearray(memory if memory is not None else settings)
        self.before = bytes(self.memory)
        self.good = {self.before, STOCK, PATCHED, FIRST, FIRST_PATCHED, FIRST_120, FIRST_120_PATCHED}  # what runs when started
        self.count, self.faults, self.left, self.commands = 0, {}, 0, []
        self.option, self.security, self.silent_until = quirks.pop("option", 0xFFFF), quirks.pop("security", 0x5A5A), 0
        self.kind = quirks.pop("kind", 5)
        self.told, self.names = quirks.pop("told", None), {k: quirks.pop(k) for k in ("product", "version") if k in quirks}
        super().__init__(root, **quirks)
        if state == "waiting":
            self.unplug()
            self.power_up()
        self.state = "rom" if state == "waiting" else state

    # ---- USB
    def add(self, port="1-1", usb_id=dv.STOCK_ID, **kw):
        if usb_id == dv.STOCK_ID:
            kw = {**self.names, "no_input": dv.NO_INPUT in (self.told or b""), **kw}
        super().add(port, usb_id, **kw)
        usb = self.root / "sys/bus/usb/devices" / port
        if self.told is not None:
            (usb / "descriptors").write_bytes(self.told)
        if usb_id == dv.BOOT_ID:  # Linux binds no HID driver to it
            import shutil
            for folder in usb.glob("*:*"):
                shutil.rmtree(folder)
        (usb / "busnum").write_text("1\n")
        (usb / "dev").write_text("0:0\n")
        node = self.root / f"dev/bus/usb/001/{int((usb / 'devnum').read_text()):03}"
        node.parent.mkdir(parents=True, exist_ok=True)
        node.write_bytes(b"")

    def power_up(self, back=True):
        """What the chip does when it starts."""
        self.left, self.reply = 0, bytes(64)
        if self.memory[-4:] != fl.END_MARK:
            self.state = "rom"
            self.plug(usb_id=dv.BOOT_ID, product="")
        elif bytes(self.memory) in self.good:
            self.state = "app"
            if bytes(self.memory) in (FIRST, FIRST_PATCHED):
                self.names["version"] = "0107"
                if self.told is not None:
                    self.told = DEVICE + CONFIG
            elif bytes(self.memory) in (FIRST_120, FIRST_120_PATCHED):
                self.names["version"], self.told = "0120", b"described in another way"
            elif bytes(self.memory) in (STOCK, PATCHED):
                self.names.pop("version", None)
            self.plug()
        else:
            self.state = "DEAD"  # damaged firmware with the mark: only the BOOT pads help

    def off(self, seconds=2):
        self.unplug()
        self.state = "gone"
        if seconds is not None:
            self.later(seconds, self.power_up)

    def port_reset(self):
        """The kernel resets the port: the bootloader starts again with its own ID."""
        self.unplug()
        self.state = "gone"

        def up():
            self.left, self.state = 0, "rom"
            self.plug(usb_id=dv.BOOT_ID, product="")
        self.later(1, up)

    # ---- requests
    def ioctl(self, fd, request, buffer):
        os.fstat(fd)
        if request == dv.USB_CLAIM:
            interface, flags, _ = struct.unpack("=II256s", buffer)
            assert flags == 2 and buffer[8:14] == b"usbfs\0"
            running = dv.boards(dv.STOCK_ID, **self.roots)
            assert interface == (3 if running else 0), "the wrong interface"
            self.claimed = interface
            self.bound = False
            if self.quirks.get("claimed"):
                raise OSError(errno.EBUSY, "Device or resource busy")
            return 0
        if not self.plugged or self.state == "gone":
            raise OSError(errno.ENODEV, "No such device")
        if request == dv.USB_CONTROL:
            kind, req, value, index, size, _, where = struct.unpack(dv.CTRL, buffer)
            assert (value, index, size) == (0x300, self.claimed, 64)
            if kind == 0xA1 and req == 1:
                ctypes.memmove(where, self.answer_now(), 64)
            else:
                assert (kind, req) == (0x21, 9)
                self.arrive(ctypes.string_at(where, 64))
            return 64
        assert len(buffer) == 65 and buffer[0] == 0
        if request == dv.GET_FEATURE:
            buffer[1:] = self.answer_now()
            return 65
        assert request == dv.SET_FEATURE
        self.arrive(bytes(buffer[1:]))
        return 65

    def answer_now(self):
        self.time += .001
        if self.time < self.silent_until:
            self.time += 5
            raise OSError(errno.ETIMEDOUT, "Connection timed out")
        if 0 < self.left < fl.CHUNKS and self.quirks.get("busy") == "error":
            raise OSError(errno.EPIPE, "Broken pipe")
        return self.reply

    def arrive(self, report):
        number, self.count = self.count, self.count + 1
        self.time += .003
        self.sent.append(report)
        fault = self.faults.pop(number, None) or self.faults.get("all")
        if self.time < self.silent_until:
            self.time += 5
            raise OSError(errno.ETIMEDOUT, "Connection timed out")
        if fault in ("lost", "lost, error"):
            pass
        elif fault == "corrupted":
            self.take(report[:9] + bytes([report[9] ^ 1]) + report[10:])
        elif fault == "off before":
            self.off()
        elif fault == "off for good":
            self.off(None)
        elif fault == "reset":
            self.port_reset()
        elif fault == "hang":
            self.silent_until = self.time + 40
        else:
            self.take(report)
        if fault == "doubled":
            self.take(report)
        elif fault == "off after" and self.plugged:
            self.off()
        elif callable(fault):
            fault()
        if fault in ("lost, error", "arrived, error"):
            raise OSError(errno.EPROTO, "Protocol error")
        if self.state == "gone" and fault:
            raise OSError(errno.EPROTO, "Protocol error")

    def take(self, report):
        if not self.plugged:
            return
        if self.state == "app":
            if report == dv.MAGIC and not self.quirks.get("deaf"):
                self.state, self.reply = "rom", bytes(64)
            return
        if self.left:
            at = fl.SIZE - self.left * 64
            self.memory[at:at + 64] = report
            self.left -= 1
            if self.quirks.get("busy") == "echo":
                self.reply = report
            if not self.left and self.quirks.get("busy") == "stale":  # the start answer with a new end, for a while
                self.reply = self.reply[:60] + report[-4:]
                self.later(3, lambda: self.tell(5, self.memory_sum(), report[-4:]))
            elif not self.left:
                self.tell(5, self.memory_sum(), report[-4:])
            return
        op = report[0]
        if report[1:4] != b"\xaa\x55\0":
            return
        self.commands.append(op)
        if op == 1:
            self.reply = (report[:4] + b"\xfa" * 4 + struct.pack("<BBBBHH", 32, self.kind, 0, 0, self.option,
                                                                 self.security)).ljust(64, b"\0")
        elif op == 4:
            assert report == fl.ERASE
            self.time += 1
            self.memory[:] = b"\xff" * fl.SIZE if not self.quirks.get("bad erase") else b"\0" * fl.SIZE
            self.security = 0xFFFF
            self.option = self.quirks.get("option after", self.option)
            self.tell(4, self.memory_sum())
        elif op == 5:
            assert report == fl.WRITE and self.memory == b"\xff" * fl.SIZE, "writing into memory that is not empty"
            self.left = fl.CHUNKS
            self.tell(5, 0)
        elif op == 6:
            total, wrong = self.memory_sum(), self.quirks.get("later sums", [])
            self.tell(6, wrong.pop(0) if wrong and total == fl.word_sum(PATCHED) else total)
        elif op == 7:
            if self.quirks.get("stay", 0) > 0:
                self.quirks["stay"] -= 1
                return
            assert bytes(self.memory) in self.good, "sent home with a wrong image"
            self.off(1)
        else:
            raise AssertionError(f"command {op} must never be sent")

    def memory_sum(self):
        s = fl.word_sum(self.memory) if self.memory != b"\xff" * fl.SIZE else 0
        return s ^ (self.quirks.get("wrong sum", 0) if s else 0)

    def tell(self, op, total, tail=bytes(4)):
        self.reply = (bytes([op, 0xAA, 0x55, 0]) + b"\xfa" * 4 + struct.pack("<IHH", total, self.option, self.security)
                      ).ljust(60, b"\0") + tail


class NoLock:
    held = False

    def __init__(self):
        NoLock.held = True

    def release(self):
        NoLock.held = False


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=os.environ.get("F98_TEST_DIR"))
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        sha = hashlib.sha256(STOCK).hexdigest()
        for patch in (mock.patch("os.open", base.safe_open), mock.patch.object(fl, "OFFICIAL_SHA", sha),
                      mock.patch.object(f98patch, "MODELS", (f98patch.V2._replace(sha256=sha),
                                                              f98patch.FIRST._replace(sha256=FIRST_SHA),
                                                              f98patch.FIRST_120._replace(sha256=FIRST_120_SHA))),
                      mock.patch.object(fl, "FIRST_SHA", FIRST_SHA),
                      mock.patch.object(fl, "FIRST_120_SHA", FIRST_120_SHA)):
            patch.start()
            self.addCleanup(patch.stop)
        self.modes = []  # as root in earnest, here only noted
        patch = mock.patch.object(fl.os, "chmod", lambda path, mode: self.modes.append((Path(path).name, mode)))
        patch.start()
        self.addCleanup(patch.stop)
        (self.root / "stock").write_bytes(STOCK)
        (self.root / "patched").write_bytes(PATCHED)
        self.n, self.marked = 0, False

    def board(self, *args, **kw):
        self.n += 1
        root = self.root / str(self.n)
        root.mkdir()
        return Board(root, *args, **kw)

    def flash(self, f, *argv, word=None, apart=lambda work: work(), out=None, **kw):
        argv = ["--official", str(self.root / "stock"), *argv]
        self.out = out or io.StringIO()

        def ask(question):
            return word or re.search(r"Type (.*) and Enter", question)[1]
        with contextlib.redirect_stdout(self.out):
            code = fl.main(argv, **{**dict(ask=ask, now=f.now, sleep=f.sleep, ioctl=f.ioctl, proc=str(f.root / "proc"),
                                           folder=str(f.root / "log"), awake=NoLock, apart=apart, mark=str(f.root / "var/lib/mark"),
                                           is_root=lambda: True), **f.roots, **kw})
        self.text = self.out.getvalue() if out is None else ""
        self.assertFalse(NoLock.held)
        self.assertFalse({2, 3} & set(f.commands))
        self.assertEqual((f.root / "var/lib/mark").exists(), code != 0 and fl.ERASE in f.sent or self.marked)
        return code

    def written(self, f, image):
        self.assertEqual(bytes(f.memory), image)
        self.assertEqual(f.state, "app")

    def patched(self):
        return str(self.root / "patched")


class LikeTheRealOne(Case):
    """The answers of the owner's F98 Pro V2 in the dry visit of 2026-12-31, first 16 bytes."""
    IDENTITY = bytes.fromhex("01aa5500fafafafa20050000ffff5a5a")
    CHECKSUM = bytes.fromhex("06aa5500fafafafa2dc30000ffff5a5a")

    def test_pretend_bootloader_answers_the_same(self):
        f = self.board("rom")
        f.memory_sum = lambda: 0xC32D
        f.take(dv.IDENTIFY)
        self.assertEqual(f.reply[:16], self.IDENTITY)
        f.take(dv.CHECKSUM)
        self.assertEqual(f.reply[:16], self.CHECKSUM)

    def test_the_tool_reads_them(self):
        f = self.board("rom")
        f.take = lambda report: setattr(f, "reply", (self.IDENTITY if report == dv.IDENTIFY else self.CHECKSUM).ljust(64, b"\0"))
        rom = fl.Rom(fl.official(STOCK), print, f.now, f.sleep, ioctl=f.ioctl, **f.roots)
        rom.open(dv.pick(**f.roots))
        self.addCleanup(rom.close)
        self.assertEqual(rom.identify(), (32, 5, 0, 0xFFFF, 0x5A5A))
        self.assertEqual(rom.sum(), 0xC32D)


class Good(Case):
    def test_official_and_patched(self):
        for args, image in (((), STOCK), ((self.patched(),), PATCHED)):
            f = self.board()
            self.assertEqual(self.flash(f, *args), 0, self.text)
            self.written(f, image)
            packets = [r for r in f.sent if r[1:4] != b"\xaa\x55\0" and r != dv.MAGIC]
            self.assertEqual(b"".join(packets), image)
            self.assertEqual(packets[-1][-4:], fl.END_MARK)
            self.assertEqual((f.commands.count(4), f.commands.count(5), f.commands.count(7)), (1, 1, 1))
            self.assertIn("DONE", next((f.root / "log").iterdir()).read_text())

    def test_answers_while_busy(self):
        for busy in ("error", "echo", "stale"):
            f = self.board(busy=busy)
            self.assertEqual(self.flash(f, self.patched()), 0)
            self.written(f, PATCHED)
            self.assertEqual(f.commands.count(4), 1)

    def test_pace_is_not_below_the_official_one(self):
        self.assertGreaterEqual(fl.PACE, .001)
        f, slept = self.board(), []
        real = f.sleep
        f.sleep = lambda s: (slept.append(s), real(s))
        self.assertEqual(self.flash(f), 0)
        self.assertEqual(slept.count(fl.PACE), fl.CHUNKS)

    def test_leave_is_repeated(self):
        f = self.board(stay=1)
        self.assertEqual(self.flash(f), 0)
        f = self.board(stay=9)
        self.assertEqual(self.flash(f), 1)
        self.assertIn("The memory is right", self.text)


class Rescue(Case):
    def test_waiting_with_its_own_id(self):
        f = self.board("waiting", b"\xff" * fl.SIZE)
        self.assertEqual(self.flash(f), 2)
        self.assertIn("--rescue", self.text)
        self.assertEqual(self.flash(f, "--rescue"), 0, self.text)
        self.written(f, STOCK)

    def test_in_the_bootloader_with_the_normal_id(self):
        for left in (0, 1, 17, 4096):
            f = self.board("rom", b"\xff" * fl.SIZE)
            f.left = left
            self.assertEqual(self.flash(f, "--rescue"), 0, self.text)
            self.written(f, STOCK)

    def test_firmware_that_hangs_but_hears_the_magic(self):
        f = self.board()
        self.assertEqual(self.flash(f, "--rescue"), 0, self.text)
        self.written(f, STOCK)

    def test_never_a_patched_image(self):
        f = self.board("rom", b"\xff" * fl.SIZE)
        self.assertEqual(self.flash(f, "--rescue", self.patched()), 2)
        self.assertEqual(f.sent, [])

    def test_without_a_name_under_the_normal_id(self):
        for number in ("03", "00"):
            f = self.board("rom", b"\xff" * fl.SIZE)
            f.unplug()
            f.plug(product="", version="0101")
            usb = f.root / "sys/bus/usb/devices/1-1"
            if number == "00":  # the bootloader's own single interface
                import shutil
                for folder in list(usb.glob("*:1.[012]")):
                    shutil.rmtree(folder)
                next(usb.glob("*:1.3/bInterfaceNumber")).write_text("00\n")
            self.assertEqual(self.flash(f), 2)
            self.assertEqual(self.flash(f, "--rescue", word=f"RESCUE {SUM:04X}"), 2)
            self.assertEqual(f.sent, [])
            self.assertEqual(self.flash(f, "--rescue"), 0, self.text)
            self.assertIn("NO NAME", self.text)
            self.written(f, STOCK)

    def test_driver_on_the_bootloader(self):
        f = self.board("waiting", b"\xff" * fl.SIZE)
        usb = f.root / "sys/bus/usb/devices/1-1"
        raw = usb / "1-1:1.0/0003:0C45:7140.0001/hidraw/hidraw99"
        raw.mkdir(parents=True)
        (raw / "dev").write_text("0:0\n")
        (raw.parent.parent / "report_descriptor").write_bytes(b"\5\1")
        f.bound = True
        self.assertEqual(self.flash(f, "--rescue"), 0, self.text)
        self.assertFalse(f.bound)

    def test_two_devices(self):
        f = self.board("waiting", b"\xff" * fl.SIZE)
        f.add("1-2")
        self.assertEqual(self.flash(f, "--rescue"), 2)
        self.assertEqual(f.sent, [])

    def test_no_answer_sends_neither_erase_nor_leave(self):
        f = self.board("rom", b"\xff" * fl.SIZE)
        f.faults["all"] = "lost"
        self.assertEqual(self.flash(f, "--rescue"), 1)
        self.assertFalse({fl.ERASE, fl.WRITE, dv.LEAVE} & set(f.sent))

    def test_bootloader_held_by_another_program(self):
        f = self.board("waiting", b"\xff" * fl.SIZE, claimed=True)
        self.assertEqual(self.flash(f, "--rescue"), 2)
        self.assertEqual(f.sent, [])


FAULTS = ("lost", "lost, error", "arrived, error", "doubled", "corrupted", "reset", "hang", "off before", "off after")


class EveryStep(Case):
    """One fault at every command, and at packets from the first to the last."""

    def steps(self):
        f = self.board()
        self.assertEqual(self.flash(f), 0)
        first = next(i for i, r in enumerate(f.sent) if r == fl.WRITE) + 1
        erase = f.sent.index(fl.ERASE)
        packets = [first, first + 1, first + 2047, first + 4094, first + 4095]
        return erase, first, [*range(first), *packets, *range(first + 4096, len(f.sent))]

    def test_one_fault(self):
        erase, first, steps = self.steps()
        for step in steps:
            for fault in FAULTS:
                with self.subTest(step=step, fault=fault):
                    f = self.board()
                    f.faults[step] = fault
                    code = self.flash(f, self.patched())
                    if step == first + 4095 and fault == "off after":  # power back with the whole image in place
                        self.assertIn(code, (0, 3))
                    elif step < erase:
                        self.assertIn(code, (0, 1), self.text)
                    elif step == erase and fault == "off before":  # old firmware starts again
                        self.assertEqual(code, 3)
                        self.assertEqual(bytes(f.memory), f.before)
                    elif step == steps[-1] and fault == "hang":  # "leave" was not heard
                        self.assertEqual((code, bytes(f.memory)), (1, PATCHED))
                        self.assertIn("The memory is right", self.text)
                    elif fault.startswith("off") and step > first + 4095:
                        self.assertIn(code, (0, 1, 3), self.text)
                    else:
                        self.assertEqual(code, 0, self.text)
                    if code == 0:
                        self.written(f, PATCHED)
                    elif code == 1:
                        self.assertIn(bytes(f.memory), (f.before, PATCHED))
                        if fault == "hang" and f.state == "rom":  # it heard no "leave", but its memory is right
                            self.assertIn("wait 10 seconds", self.text)
                        else:
                            self.assertEqual(f.state, "app")
                    self.assertNotEqual(f.state, "DEAD")

    def test_ctrl_c_and_closed_terminal(self):
        erase, _, steps = self.steps()
        for step in steps:
            for number in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM, signal.SIGTSTP, signal.SIGUSR1):
                if number == signal.SIGUSR1 and step < erase:
                    continue
                with self.subTest(step=step, number=number):
                    f, before = self.board(), signal.getsignal(number)
                    f.faults[step] = lambda n=number: os.kill(os.getpid(), n)
                    code = self.flash(f)
                    if step < erase:
                        self.assertEqual(code, 1)
                        self.assertNotIn(fl.ERASE, f.sent)
                        self.written(f, f.before)
                    else:
                        self.assertEqual(code, 0)
                        self.written(f, STOCK)
                    self.assertIs(signal.getsignal(number), before)

    def test_random_faults(self):
        rng = random.Random(1)
        for run in range(40):
            with self.subTest(run=run):
                f = self.board()
                for _ in range(rng.randrange(2, 7)):
                    f.faults[rng.randrange(12, 14000)] = rng.choice(FAULTS[:7])
                code = self.flash(f, self.patched())
                self.assertIn(code, (0, 3))
                if code == 0:
                    self.written(f, PATCHED)
                else:
                    f.sleep(5)  # it may just be coming back
                    self.assertEqual(f.state, "rom")


class Unfinished(Case):
    """The note on the disk: after an erase was started, only --rescue goes on and nothing starts the memory."""

    def test_killed_while_writing(self):
        class Killed(BaseException):
            pass

        def kill():
            raise Killed
        f = self.board()
        f.faults[3000] = kill
        with self.assertRaises(Killed), contextlib.redirect_stdout(io.StringIO()):
            self.flash(f, self.patched())
        self.assertIn("erase started", (f.root / "var/lib/mark").read_text())
        f.good.add(bytes(f.memory))  # even if the chip would accept what is there now
        self.marked, sent = True, len(f.sent)
        for args in ((), (self.patched(),)):
            self.assertEqual(self.flash(f, *args), 2)
            self.assertIn("--rescue", self.text)
        self.assertEqual(len(f.sent), sent)
        self.marked = False
        self.assertEqual(self.flash(f, "--rescue"), 0, self.text)
        self.written(f, STOCK)

    def test_rescue_that_stops_early_does_not_start_the_memory(self):
        f = self.board("rom", STOCK, kind=3)
        self.assertEqual(self.flash(f, "--rescue"), 1)
        self.assertNotIn(dv.LEAVE, f.sent)

    def test_note_is_on_the_disk_before_the_erase(self):
        f, seen = self.board(), []
        real = f.take
        f.take = lambda r: (seen.append((r, (f.root / "var/lib/mark").exists())), real(r))
        self.assertEqual(self.flash(f), 0)
        self.assertEqual([there for r, there in seen if r in (fl.ERASE, fl.WRITE, dv.LEAVE)], [True] * 3)
        self.assertFalse((f.root / "var/lib/mark").exists())

    def test_note_that_cannot_be_written(self):
        for rescue in ((), ("--rescue",)):
            f, real = self.board(), os.fsync
            calls = []

            def full(fd):
                calls.append(fd)
                if len(calls) > 1:  # the first is the log
                    raise OSError(errno.ENOSPC, "No space left on device")
                real(fd)
            with mock.patch("os.fsync", full):
                self.assertEqual(self.flash(f, *rescue), 1)
            self.assertNotIn(fl.ERASE, f.sent)
            self.assertEqual(dv.LEAVE in f.sent, not rescue)

    def test_kept_until_the_keyboard_is_back(self):
        f = self.board(stay=9)
        self.assertEqual(self.flash(f), 1)
        self.marked = True
        self.assertEqual(self.flash(f), 2)


class NeverMatches(Case):
    def test_wrong_sum_ends_empty_and_waiting(self):
        f = self.board(**{"wrong sum": 1})
        self.assertEqual(self.flash(f, self.patched()), 3)
        self.assertEqual((f.commands.count(4), f.commands.count(5)), (fl.ROUNDS + 1, fl.ROUNDS))
        self.assertNotIn(7, f.commands)
        self.assertEqual(bytes(f.memory), b"\xff" * fl.SIZE)
        self.assertIn("The memory is empty", self.text)
        self.assertIn("DO NOT PULL THE CABLE", self.text)

    def test_the_sum_is_asked_for_again(self):
        right = fl.word_sum(PATCHED)
        for sums in ([1], [right, 1]):  # the answer after writing was right, a later one is not
            f = self.board(**{"later sums": list(sums)})
            self.assertEqual(self.flash(f, self.patched()), 0)
            self.assertEqual(f.commands.count(4), 2)
            self.written(f, PATCHED)

    def test_erase_that_fails_is_never_written(self):
        f = self.board(**{"bad erase": True})
        with mock.patch.object(fl, "word_sum", lambda d, real=fl.word_sum: real(d) or 7):
            self.assertEqual(self.flash(f), 3)
        self.assertNotIn(5, f.commands)
        self.assertNotIn(7, f.commands)
        self.assertIn("unknown", self.text)

    def test_unplugged_for_good(self):
        f = self.board()
        f.faults[2000] = "off for good"
        self.assertEqual(self.flash(f), 3)
        self.assertIn("--rescue", self.text)

    def test_replugged_after_a_minute(self):
        f = self.board()
        f.faults[2000] = lambda: f.off(60)
        self.assertEqual(self.flash(f, self.patched()), 0)
        self.written(f, PATCHED)

    def test_code_option_changes_during_the_erase(self):
        f = self.board(**{"option after": 0xFFFA})
        self.assertEqual(self.flash(f, self.patched()), 0)
        self.written(f, STOCK)  # the official image, not the patched one
        f = self.board(**{"option after": 0xFFFA, "wrong sum": 1})
        self.assertEqual(self.flash(f, self.patched()), 3)
        self.assertEqual(f.commands.count(4), fl.ROUNDS)  # and it is not left empty
        self.assertNotIn(7, f.commands)


class Refused(Case):
    def untouched(self, f, code):
        self.assertNotIn(fl.ERASE, f.sent)
        self.assertEqual(bytes(f.memory), f.before)
        return code

    def test_identity(self):
        for quirk in (dict(kind=3), dict(option=0xFFFE), dict(option=0xFFFB), dict(option=0), dict(security=0xA5A5)):
            with self.subTest(quirk):
                f = self.board(**quirk)
                self.assertEqual(self.untouched(f, self.flash(f)), 1)
                self.assertEqual(f.state, "app")

    def test_magic_ignored(self):
        f = self.board(deaf=True)
        self.assertEqual(self.untouched(f, self.flash(f)), 1)

    def test_nothing_sent(self):
        def other_word(f): return dict(word="OFFICIAL")
        def not_root(f): return dict(is_root=lambda: False)

        def second(f): f.add("1-2")

        def battery(f):
            supply = f.root / "sys/class/power_supply/BAT0"
            supply.mkdir(parents=True)
            (supply / "type").write_text("Battery\n")
            (supply / "status").write_text("Discharging\n")

        def program(name, link=None):
            def make(f):
                app = f.root / "proc/77"
                (app / "fd").mkdir(parents=True)
                (app / "cmdline").write_text(name + "\0")
                if link is not None:
                    board = dv.pick(**f.roots)
                    (app / "fd/9").symlink_to(fl.usb_node(board, **f.roots).path if link == "usb" else board.nodes[link].path)
            return make

        def asleep(f):
            def refuse(): raise fl.Problem("no lock")
            return dict(awake=refuse)

        def full(f): return dict(folder=str(f.root / "missing"))
        for change in (other_word, not_root, second, battery, program("/usr/bin/x", 0), program("/usr/bin/x", 3),
                       program("/usr/bin/x", "usb"), program("C:\\windows\\system32\\winedevice.exe"),
                       program("/usr/bin/openrgb"), asleep, full):
            with self.subTest(change.__qualname__):
                f = self.board()
                self.assertEqual(self.flash(f, **(change(f) or {})), 2, self.text)
                self.assertEqual(f.sent, [])

    def test_locked_or_refused_open(self):
        f = self.board()
        path = dv.control_node(dv.pick(**f.roots)).path
        with open(path) as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertEqual(self.flash(f), 2)
        with mock.patch("os.open", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            with self.assertRaises(fl.Problem):
                dv.Port(dv.control_node(dv.pick(**f.roots)), f.ioctl)
        self.assertEqual(f.sent, [])

    def test_a_program_that_comes_late(self):
        f = self.board()

        def start():
            app = f.root / "proc/78"
            app.mkdir()
            (app / "cmdline").write_text("C:\\windows\\system32\\winedevice.exe\0")
        f.later(2, start)
        self.assertEqual(self.flash(f), 2)
        self.assertEqual(f.sent, [])
        self.assertEqual([m for _, m in self.modes[:4]], [0] * 4)  # locked, and given back
        self.assertEqual(len(self.modes), 8)
        self.assertTrue(all(m for _, m in self.modes[4:]))

    def test_plan_opens_nothing(self):
        f = self.board()
        with mock.patch("os.open", side_effect=AssertionError("opened something")):
            self.assertEqual(self.flash(f, self.patched(), "--plan"), 2)
        self.assertEqual((f.sent, list((f.root / "log").iterdir())), ([], []))


class Images(Case):
    def test_only_checked_images(self):
        stock = fl.official(STOCK)
        fl.patched(PATCHED, stock)
        with self.assertRaises(ValueError):
            fl.Image(STOCK, "x", None)
        for bad in (PATCHED[:-1], PATCHED + b"\0", b"", bytes(fl.SIZE), b"\xff" * fl.SIZE, STOCK[::-1]):
            with self.assertRaises(fl.Problem):
                fl.patched(bad, stock)
            with self.assertRaises(fl.Problem):
                fl.official(bad)
        with self.assertRaises(fl.Problem):  # no hook: the patcher's check
            fl.patched(STOCK, stock)

    def test_every_protected_byte_range(self):
        stock = fl.official(STOCK)
        spots = [p for _, a, b in f98patch.PROTECTED for p in (a, b - 1) if not 0x804 <= p < 0x808]
        spots += [0x803, 0x808, 0x193FF, 0x3FC00, 0x3FFFB, 0x3FFFC]
        for at in spots + [random.Random(at).randrange(0x808, 0x19400) for at in range(100)]:
            bad = bytearray(PATCHED)
            bad[at] ^= 1
            with self.subTest(hex(at)), self.assertRaises(fl.Problem):
                fl.patched(bytes(bad), stock)

    def test_a_packet_that_looks_like_a_command(self):
        for start in (b"\x02\xaa\x55\0", b"\x03\xaa\x55\0", b"\x07\xaa\x55\0", dv.MAGIC[:8]):
            bad = bytearray(PATCHED)
            bad[0x1A000:0x1A000 + len(start)] = start
            with self.assertRaises(fl.Problem):
                fl.patched(bytes(bad), fl.official(STOCK))

    def test_same_limits_as_the_patcher(self):
        self.assertEqual(fl.CHANGEABLE, ((f98patch.HOOK, f98patch.HOOK + 4), f98patch.FREE))

    @unittest.skipUnless((PRIVATE / "stock-59DF.bin").exists(), "needs the owner's private image")
    def test_real_images(self):
        mock.patch.stopall()
        data = (PRIVATE / "stock-59DF.bin").read_bytes()
        stock = fl.official(data)
        self.assertEqual(stock.sum, 0x59DF)
        for elf in (PRIVATE / "patch/build").glob("*.elf"):
            with self.subTest(elf.name):
                fl.patched(f98patch.patch(data, elf.read_bytes())[0], stock)


class Gate(Case):
    def test_send_lets_nothing_else_through(self):
        f = self.board()
        rom = fl.Rom(fl.official(STOCK), print, f.now, f.sleep, ioctl=f.ioctl, **f.roots)
        rom.open(dv.pick(**f.roots))
        self.addCleanup(rom.close)
        allowed = {dv.MAGIC, dv.IDENTIFY, dv.CHECKSUM, dv.LEAVE, fl.ERASE, fl.WRITE}
        tries = [bytes([op, 0xAA, 0x55, 0]).ljust(64, b"\0") for op in range(256)]
        tries += [r[:i] + bytes([r[i] ^ 1 << bit]) + r[i + 1:] for r in allowed for i in range(64) for bit in range(8)]
        tries += [b"", bytes(64), dv.LEAVE + b"\0", STOCK[:64]]
        with mock.patch.object(rom, "ioctl", side_effect=AssertionError("sent")):
            for mode in ("commands", "unknown", "data"):
                for report in tries:
                    if report in allowed and mode != "data" or report == STOCK[:64] and mode == "data":
                        continue
                    rom.mode, rom.index = mode, 0
                    with self.assertRaises(ValueError):
                        rom.send(report)
            rom.mode, rom.dirty, rom.verified, rom.blank = "commands", True, False, False
            for report in (dv.LEAVE, fl.WRITE, dv.MAGIC):
                with self.assertRaises(ValueError):
                    rom.send(report)
            rom.mode, rom.noted = "commands", False
            with self.assertRaises(ValueError):
                rom.send(fl.ERASE)
            rom.mode, rom.noted = "unknown", True
            with self.assertRaises(ValueError):
                rom.send(fl.ERASE)

    def test_source_has_one_place_that_writes(self):
        def users(tree):
            found = {}
            for fn in ast.walk(tree):
                if isinstance(fn, ast.FunctionDef):
                    for c in ast.walk(fn):
                        if isinstance(c, ast.Call) and ast.unparse(c.func).endswith(("ioctl", ".control")):
                            found.setdefault(fn.name, []).append(ast.unparse(c.args[1]))
            return found
        source = SOURCE.read_text()
        tree = ast.parse(source)
        self.assertEqual(users(tree), {"send": ["9", "dv.SET_FEATURE"]})  # the ports of dry_visit.py have their own test
        calls = {ast.unparse(c.func) for c in ast.walk(tree) if isinstance(c, ast.Call)}
        self.assertFalse(calls & {"os.write", "os.writev", "os.pwrite", "exec", "eval", "os.system"})
        self.assertEqual(set(re.findall(r"0([0-9a-f])aa55", source.lower())), {"4", "5"})
        self.assertEqual((fl.ERASE[:12].hex(), fl.WRITE[:12].hex()),
                         ("04aa55000000000000010000", "05aa55000000000000100000"))
        self.assertFalse(any(fl.ERASE[12:] + fl.WRITE[12:]))
        self.assertEqual((dv.USB_CONTROL, dv.USB_CLAIM), (0xC0185500, 0x8108551B))


class Broken(io.StringIO):
    def write(self, *_):
        raise OSError(errno.ENOSPC, "No space left on device")


class FirstVersion(Case):
    """The first F98 Pro and the V2 must never get each other's firmware."""
    def first(self, state="app", told=DEVICE + CONFIG, **kw):
        for name, data in (("first", FIRST), ("first-patched", FIRST_PATCHED), ("first-1.20", FIRST_120),
                           ("first-1.20-patched", FIRST_120_PATCHED)):
            (self.root / name).write_bytes(data)
        return self.board(state, memory=FIRST, told=told, **{"product": dv.FIRST, "version": "0107", **kw})

    def go(self, f, official, *argv, **kw):
        """flash() with another official image"""
        return self.flash(f, "--official", str(self.root / official), *argv, **kw)

    def refused(self, f, official, *argv):
        self.assertEqual(self.go(f, official, *argv), 2)
        self.assertEqual(f.sent, [])

    def test_official_and_patched(self):
        for argv, image in (((), FIRST), ((str(self.root / "first-patched"),), FIRST_PATCHED)):
            f = self.first()
            self.assertEqual(self.go(f, "first", *argv), 0)
            self.written(f, image)
            self.assertIn("ONLY ONE REAL ONE", self.text)
            self.assertIn("start, you will have to type: FIRST ", self.text)

    def test_comes_back_without_hidraw(self):
        f = self.first(told=b"other", version="0125")
        self.assertTrue(dv.control_node(dv.pick(**f.roots)).path.rpartition("/")[2].startswith("hidraw"))
        self.assertEqual(self.go(f, "first", str(self.root / "first-patched")), 0)
        self.written(f, FIRST_PATCHED)
        self.assertNotIn("not seen", self.text)
        self.assertIn("/bus/usb/", dv.control_node(dv.pick(**f.roots)).path)
        self.assertEqual(self.go(f, "first"), 0)  # and from there back to the official one
        self.written(f, FIRST)

    def test_firmware_120_and_back(self):
        f = self.first()
        self.assertEqual(self.go(f, "first-1.20"), 0)
        self.written(f, FIRST_120)
        self.assertIn("WRITTEN TO ONLY ONE REAL KEYBOARD", self.text)
        self.assertNotIn("NO WAY BACK", self.text)  # 1.07 is known
        self.assertIn(f"type: FIRST OFFICIAL {fl.word_sum(FIRST_120):04X}", self.text)
        self.assertEqual(dv.pick(**f.roots).version, "0120")
        self.assertIn("hidraw", dv.control_node(dv.pick(**f.roots)).path)
        self.assertNotIn("THIS KEYBOARD RUNS 1.20", self.text)
        self.assertEqual(self.go(f, "first"), 0)
        self.written(f, FIRST)
        self.assertIn("THIS KEYBOARD RUNS 1.20 AND WOULD GET 1.07", self.text)

    def test_firmware_120_over_an_unknown_one(self):
        f = self.first(told=b"other", version="0125")
        self.assertEqual(self.go(f, "first-1.20"), 0)
        self.written(f, FIRST_120)
        self.assertIn("FIRMWARE 0125 IS REPLACED BY 0120: THERE IS NO WAY BACK", self.text)

    def test_firmware_120_rescue(self):
        f = self.first("waiting")
        self.assertEqual(self.go(f, "first-1.20", "--rescue"), 0)
        self.written(f, FIRST_120)

    def test_firmware_120_patched(self):
        f = self.first()
        self.assertEqual(self.go(f, "first-1.20", str(self.root / "first-1.20-patched")), 0)
        self.written(f, FIRST_120_PATCHED)
        self.assertIn("F98 OS ON FIRMWARE 1.20: WRITTEN TO ONLY ONE REAL KEYBOARD SO FAR", self.text)
        self.assertIn("type: FIRST PATCHED ", self.text)
        self.assertEqual(dv.pick(**f.roots).version, "0120")

    def test_firmware_120_takes_no_other_patch(self):
        self.refused(self.first(), "first-1.20", str(self.root / "first-patched"))
        self.refused(self.first(), "first", str(self.root / "first-1.20-patched"))
        for tag in (f98patch.V2.tag, f98patch.FIRST.tag):  # the V2 has the same hook, so only the tag tells its code apart
            f = self.first()
            (self.root / "wrong").write_bytes(pretend_120_patch(FIRST_120, tag))
            self.refused(f, "first-1.20", str(self.root / "wrong"))
            self.assertIn("another keyboard version", self.text)

    def test_firmware_120_only_for_the_first(self):
        self.refused(self.board(), "first-1.20")

    def test_another_known_version_after_a_write_is_no_success(self):
        f = self.first()

        def old_one_starts():
            f.state, f.left = "app", 0
            f.plug()
        f.power_up = old_one_starts
        self.assertEqual(self.go(f, "first-1.20"), 1)
        self.assertIn("not seen coming back", self.text)

    def test_the_old_version_after_a_write_is_no_success(self):
        f = self.first(told=b"other", version="0125")

        def old_one_starts():
            f.state, f.left = "app", 0
            f.plug()
        f.power_up = old_one_starts
        self.assertEqual(self.go(f, "first"), 1)
        self.assertIn("not seen coming back", self.text)
        self.assertNotIn("DONE.", self.text)

    def test_no_driver_and_another_description(self):
        for told in (b"", DEVICE, (DEVICE + CONFIG)[:-1] + b"\2"):
            f = self.first()
            (f.root / "sys/bus/usb/devices/1-1/descriptors").write_bytes(told)
            self.refused(f, "first")

    def test_the_other_versions_image(self):
        self.refused(self.first(), "stock")
        self.refused(self.first(), "stock", self.patched())
        self.refused(self.first(), "first", self.patched())
        self.first()
        self.refused(self.board(), "first")
        self.refused(self.board(), "first", str(self.root / "first-patched"))
        self.refused(self.board(), "stock", str(self.root / "first-patched"))

    def test_unknown_description_or_version(self):
        other = bytearray(DEVICE + CONFIG)
        other[60] ^= 1
        for told in (bytes(other), b"", DEVICE):
            self.refused(self.first(told=told), "first")

    def test_other_firmware_versions(self):
        def other(official, **kw):
            old = bytes(official[:0x100]) + b"another firmware" + bytes(official[0x110:])
            f = self.first(told=b"other", **{"version": "0125", **kw})
            f.memory[:] = old
            f.good.add(old)
            return f
        v2 = {"product": dv.PRODUCT, "version": "0110"}
        for argv, image in (((), FIRST), ((str(self.root / "first-patched"),), FIRST_PATCHED)):
            for version in ("0125", "0108"):
                f = other(FIRST, version=version)
                self.assertEqual(self.go(f, "first", *argv), 0)
                self.written(f, image)
                self.assertIn(f"FIRMWARE {version} IS REPLACED BY 0107: THERE IS NO WAY BACK", self.text)
                self.assertIn("type: NO WAY BACK FIRST ", self.text)
        for argv, image in (((), STOCK), ((self.patched(),), PATCHED)):
            f = other(STOCK, **v2)
            self.assertEqual(self.go(f, "stock", *argv), 0)
            self.written(f, image)
            self.assertIn("type: NO WAY BACK ", self.text)
        self.refused(other(FIRST), "first", "--plan")
        self.refused(other(FIRST), "stock")
        self.refused(other(STOCK, **v2), "first")
        self.refused(other(FIRST, product="AULA-F98Pro V3"), "first")
        self.refused(other(STOCK, product="AULA-F98Pro V3"), "stock")
        f = other(FIRST)
        self.assertEqual(self.go(f, "first", word="FIRST OFFICIAL CAFE"), 2)
        self.assertEqual(f.sent, [])
        f = other(FIRST, kind=6)
        self.assertNotEqual(self.go(f, "first"), 0)
        self.assertNotIn(fl.ERASE, f.sent)
        self.assertIn("STOPPED before erasing. The keyboard is back.", self.text)  # with the version it had

    def test_the_v2_word_is_not_enough(self):
        f = self.first()
        self.assertEqual(self.go(f, "first", word=f"OFFICIAL {fl.word_sum(FIRST):04X}"), 2)
        self.assertEqual(f.sent, [])

    def test_rescue_with_the_wrong_image(self):
        f = self.first("waiting")
        mark = f.root / "var/lib/mark"
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("erase started\nversion: AULA-F98Pro\n")
        self.marked = True
        self.refused(f, "stock", "--rescue")
        self.marked = False
        self.assertEqual(self.go(f, "first", "--rescue"), 0)
        self.written(f, FIRST)


class Around(Case):
    def test_disk_fills_up_after_the_start(self):
        f, start = self.board(), fl.Say.start

        def fills_up(say, text):
            start(say, text)
            say.file.close()
            say.file = Broken()
        with mock.patch.object(fl.Say, "start", fills_up):
            self.assertEqual(self.flash(f), 0)
        self.written(f, STOCK)

    def test_disk_is_full_before_the_start(self):
        f = self.board()
        with mock.patch("os.fsync", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.assertEqual(self.flash(f), 2)
        self.assertEqual(f.sent, [])

    def test_stopped_terminal_cannot_hold_it_up(self):
        f, go = self.board(), threading.Event()
        self.addCleanup(go.set)

        class Stopped(io.StringIO):
            def write(self, text):
                if threading.current_thread() is not threading.main_thread():
                    go.wait()
                return len(text)
        self.assertEqual(self.flash(f, out=Stopped()), 0)
        self.written(f, STOCK)

    def test_in_its_own_session(self):
        f = self.board()
        here = os.getsid(0)

        def ctrl_c():
            if os.getsid(0) == here:
                os._exit(9)
            os.kill(os.getppid(), signal.SIGINT)  # the terminal reaches only the parent, which passes it on
            time.sleep(.1)
        f.faults[40] = ctrl_c
        old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP)}
        try:
            self.assertEqual(self.flash(f, apart=fl.detached), 0)
        finally:
            for s, handler in old.items():
                signal.signal(s, handler)

    def test_sleep_lock(self):
        mock.patch.stopall()  # subprocess opens /dev/null
        lock = fl.Awake(("sh", "-c", "echo held; exec cat"))
        self.assertIsNone(lock.child.poll())
        lock.release()
        self.assertEqual(lock.child.returncode, 0)
        for command in (("false",), ("/does/not/exist",)):
            with self.assertRaises(fl.Problem):
                fl.Awake(command)


if __name__ == "__main__":
    unittest.main()
