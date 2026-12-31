#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the firmware of an AULA F98 Pro V2 from Linux (steps 3 and later of firmware/FLASHING-PLAN.md).

    python3 f98flash.py --official stock.bin --plan             show everything, open nothing
    sudo python3 f98flash.py --official stock.bin               write the official image
    sudo python3 f98flash.py --official stock.bin new.bin       write an image made by patch/f98patch.py
    sudo python3 f98flash.py --official stock.bin --rescue      keyboard waits in its bootloader

Do the dry visit (dry_visit.py) first. Only the owner of the keyboard starts this program.
It knows six commands of the bootloader: magic, 1 identity, 4 erase, 5 write, 6 checksum, 7 leave. The two that
touch the code option (2 and 3) do not exist here, and Rom.send() lets nothing else through.

Exit code: 0 = written and back, 1 = stopped, see the text, 2 = nothing was sent,
           3 = the keyboard waits in its bootloader: leave the cable in and use --rescue.
"""
import argparse
import array
import contextlib
import errno
import fcntl
import hashlib
import os
import queue
import signal
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dry_visit as dv  # noqa: E402
from dry_visit import BOOT_ID, CHECKSUM, IDENTIFY, LEAVE, MAGIC, STOCK_ID, Identity, Lost, Problem  # noqa: E402

SIZE, CHUNKS, PAGES = 0x40000, 4096, 256
OFFICIAL_SHA = "533a76eaede3c340ffab2b9b2c264ceac514514ae78fd0e48b0aff1c0461195e"
FIRST_SHA = "ba499454f6eb0ac720f846f17bc45120dfc036264bb80c2f1c13934fec8577f3"  # first F98 Pro, firmware 1.07
END_MARK = bytes.fromhex("5555aaaa")
CHANGEABLE = ((0x804, 0x808), (0x19400, 0x3C000))  # one call in the main loop, and flash that was empty
FIRST_CHANGEABLE = ((0x742, 0x746), (0x19400, 0x3C000))

ERASE = struct.pack("<4sII", bytes.fromhex("04aa5500"), 0, PAGES).ljust(64, b"\0")
WRITE = struct.pack("<4sII", bytes.fromhex("05aa5500"), 0, CHUNKS).ljust(64, b"\0")

# USB without the HID driver, for the bootloader's own ID, which gets no hidraw device on Linux.
CTRL = "@BBHHHIP"  # struct usbdevfs_ctrltransfer
USB_CONTROL = 3 << 30 | struct.calcsize(CTRL) << 16 | ord("U") << 8
# Takes interface 0 from any driver except usbfs, which would be another program like this one.
CLAIM = struct.pack("=II256s", 0, 2, b"usbfs")  # struct usbdevfs_disconnect_claim
USB_CLAIM = 2 << 30 | len(CLAIM) << 16 | ord("U") << 8 | 27

ROUNDS = 5
MARK = "/var/lib/f98flash/erase-started"  # the same file from every folder and under sudo
# Seconds
STEADY = 3       # the bootloader must stay on the USB this long before anything is erased
ERASE_TIME = 60
WRITE_TIME = 240
PACE = .002      # after each packet. The official updater waits 1 ms for this chip
SLOW = .01       # after a first failure
RETURN_TIME = 120  # for a keyboard that left the USB while its memory is unfinished
MAX_REFUSED = 8  # reports in a row

TALKERS = ("openrgb", "aulad", "aula-rgb", "ckb-next", "vial", "winedevice", "qemu-system", "virtualbox")

LEAVE_CABLE = """\
DO NOT PULL THE CABLE, do not switch the computer off, do not let it sleep.
The keyboard waits in its bootloader, which cannot be erased. Run this program again with --rescue."""


class Failed(Problem):
    """This round did not work; the next one may."""


# ---------------------------------------------------------------- images
def word_sum(data):
    return sum(struct.unpack(f"<{len(data) // 2}H", data)) & 0xFFFF


class Image:
    """Only official() and patched() make one, after checking it."""

    def __init__(self, data, name, key, product=dv.PRODUCT):
        if key is not Image._key:
            raise ValueError("images come from official() or patched()")
        # If the bootloader fell out of step, a packet could be taken for a command. So none may look like one.
        for i in range(0, SIZE, 64):
            if data[i + 1:i + 4] == b"\xaa\x55\0" or data[i:i + 8] == MAGIC[:8]:
                raise Problem(f"The packet at {i:05x} looks like a command of the bootloader.")
        self.data, self.name, self.sum, self.product = data, name, word_sum(data), product
        self.sha = hashlib.sha256(data).hexdigest()

    _key = object()

    def chunk(self, i):
        return self.data[i * 64:i * 64 + 64]


def load(path):
    try:
        with open(path, "rb") as f:
            data = f.read(SIZE + 1)
    except OSError as e:
        raise Problem(f"Could not read {path} ({e.strerror}).") from None
    if len(data) != SIZE:
        raise Problem(f"{path} does not have exactly 256 KB.")
    return data


def official(data):
    sha = hashlib.sha256(data).hexdigest()
    if sha == FIRST_SHA:
        return Image(data, "the official AULA firmware of the first F98 Pro", Image._key, dv.FIRST)
    if sha != OFFICIAL_SHA:
        raise Problem("This is not the official image of the F98 Pro V2 (sha256 533a76ea...) or the first F98 Pro (ba499454...).")
    return Image(data, "the official AULA firmware", Image._key)


def patched(data, stock):
    """Our own rule first, then all checks of the patcher. Both must agree."""
    if len(data) != SIZE or data[-4:] != END_MARK:
        raise Problem("The image has not 256 KB or no end mark.")
    a, b = bytearray(stock.data), bytearray(data)
    for first, last in FIRST_CHANGEABLE if stock.product == dv.FIRST else CHANGEABLE:
        a[first:last] = b[first:last] = bytes(last - first)
    if a != b:
        at = next(i for i in range(SIZE) if a[i] != b[i])
        raise Problem(f"The image differs from the official one at {at:05x}, where nothing may change.")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "patch"))
    try:
        import f98patch
        f98patch.check(stock.data, data, f98patch.FREE)
    except ImportError:
        raise Problem("firmware/patch/f98patch.py is missing, so a patched image cannot be checked.") from None
    except f98patch.Refused as e:
        raise Problem(f"The patcher's own check refuses the image: {e}.") from None
    finally:
        sys.path.pop(0)
    return Image(data, "a PATCHED firmware" + (" for the first F98 Pro" if stock.product == dv.FIRST else ""), Image._key, stock.product)


def same_version(board, stock, sys_root="/sys", **_):
    """The image must belong to the keyboard. Its name says which it is; the first F98 Pro must also describe
    itself on the USB exactly as the official image does. This only reads what Linux already knows."""
    if not board.product:
        return  # in the bootloader nothing tells the versions apart; main() warns and looks at the mark
    if board.product != stock.product:
        raise Problem(f'This keyboard is "{board.product}", but the image is for "{stock.product}". '
                      "The wrong one can break it for good.")
    if stock.product == dv.FIRST and (board.product, board.version) != dv.NEWER:  # that one describes itself in its own way
        try:
            told = Path(sys_root, "bus/usb/devices", board.port, "descriptors").read_bytes()
        except OSError:
            told = b""
        if len(told) < 18 + 60 or told[18:] not in stock.data or told[:18][8:14] not in stock.data:
            raise Problem("This keyboard describes itself differently on the USB than the known firmware of the first "
                          "F98 Pro, so it may be another version. Please report it.")


# ---------------------------------------------------------------- the bootloader
def usb_node(board, sys_root="/sys", dev_root="/dev"):
    usb = Path(sys_root, "bus/usb/devices", board.port)
    try:
        path = f"{dev_root}/bus/usb/{int(dv.read(usb / 'busnum')):03}/{int(dv.read(usb / 'devnum')):03}"
    except ValueError:
        raise Problem("The keyboard has just left the USB.") from None
    return dv.Node(path, dv.read(usb / "dev"), "00", b"")


def feature_node(board):
    """The hidraw device to use. A bootloader that gives no name may have its only interface at another number."""
    if board.product:
        return dv.control_node(board)
    fit = [n for n in board.nodes if n.descriptor == dv.DESCRIPTOR]
    return fit[0] if len(fit) == 1 else None


class UsbPort:
    """Interface 0 without the HID driver. It is taken from the driver if there is one."""

    def __init__(self, node, ioctl=fcntl.ioctl):
        self.ioctl = ioctl
        try:
            self.fd = os.open(node.path, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        except OSError as e:
            raise Problem(f"Could not open {node.path} ({e.strerror}).") from None
        try:
            number = os.fstat(self.fd).st_rdev
            if f"{os.major(number)}:{os.minor(number)}" != node.dev:
                raise Problem("The keyboard was replugged.")
            ioctl(self.fd, USB_CLAIM, bytearray(CLAIM))
        except OSError as e:
            self.close()
            raise Problem(f"Another program holds the bootloader ({e.strerror}).") from None
        except BaseException:
            self.close()
            raise

    def control(self, kind, request, data):
        """One HID class request for feature report 0. Returns the number of bytes moved."""
        where, _ = data.buffer_info()
        return self.ioctl(self.fd, USB_CONTROL, bytearray(struct.pack(CTRL, kind, request, 0x0300, 0, 64, 5000, where)))

    def get(self):
        data = array.array("B", bytes(64))
        size = self.control(0xA1, 1, data)  # first, as it fills data
        return data.tobytes()[:size]

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class Rom:
    """The bootloader, and what is known about the memory behind it.

    mode      "commands" = proven to listen, "data" = expects packets, "unknown" = could be either
    dirty     the memory may be unfinished, so it must not be started
    noted     it is on the disk that an erase is about to start
    verified  this image was written completely and the bootloader's sum was right, twice
    """

    def __init__(self, image, say, now, sleep, dirty=False, ioctl=fcntl.ioctl, **roots):
        self.image, self.say, self.now, self.sleep, self.ioctl, self.roots = image, say, now, sleep, ioctl, roots
        self.mode, self.dirty, self.noted, self.blank, self.verified = "unknown", dirty, False, False, False
        self.port, self.index, self.last, self.pace, self.identity = None, 0, None, PACE, None

    def open(self, board):
        self.close()
        self.mode, self.last = "unknown", None
        node = feature_node(board)
        self.port = dv.Port(node, self.ioctl) if node else UsbPort(usb_node(board, **self.roots), self.ioctl)

    def close(self):
        if self.port:
            self.port.close()
            self.port = None

    def send(self, report):
        """The only function in this file that writes to a device, and the only list of what may be written."""
        if self.mode == "data":
            allowed = self.index < CHUNKS and report == self.image.chunk(self.index)
        elif report in (IDENTIFY, CHECKSUM):  # as a packet they are harmless filling: no end mark
            allowed = True
        elif report == MAGIC:
            allowed = self.mode == "unknown"
        elif report == LEAVE:
            allowed = self.verified or not self.dirty
        elif report == ERASE:
            allowed = self.mode == "commands" and self.noted
        elif report == WRITE:
            allowed = self.mode == "commands" and self.blank
        else:
            allowed = False
        if not allowed or len(report) != 64:
            raise ValueError("refusing to send this now")
        if report == ERASE:
            self.dirty, self.blank, self.verified = True, False, False
        elif report == WRITE:
            self.blank, self.verified = False, False
        elif self.mode == "data":
            self.index += 1
        try:
            if isinstance(self.port, UsbPort):
                full = self.port.control(0x21, 9, array.array("B", report)) == 64
            else:
                full = self.ioctl(self.port.fd, dv.SET_FEATURE, bytearray(b"\0" + report)) == 65
        except OSError as e:
            if e.errno in dv.GONE:
                raise Lost("The keyboard left the USB.") from None
            raise
        if not full:
            raise OSError(errno.EIO, "report not sent completely")

    def reply(self, report, seconds):
        """Waits for the answer to a command. Never sends anything again."""
        end = self.now() + seconds
        while True:
            try:
                data = self.port.get()
                if len(data) == 64 and data[:8] == report[:4] + b"\xfa" * 4:
                    self.last = report[0]
                    return data
            except OSError as e:
                if e.errno in dv.GONE:
                    raise Lost("The keyboard left the USB.") from None
            if self.now() >= end:
                raise Failed(f"No answer to command {report[0]} within {seconds} seconds.")
            self.sleep(.05)

    def command(self, report, seconds=8):
        if self.last == report[0]:  # an old answer must not pass for a new one
            self.command(IDENTIFY if report[0] != 1 else CHECKSUM)
        try:
            self.send(report)
        except OSError as e:  # it may have arrived all the same; the answer will tell
            self.say(f"  (command {report[0]}: the computer reports {e.strerror or e})")
        self.sleep(.02)
        return self.reply(report, seconds)

    def identify(self, seconds=8):
        d = self.command(IDENTIFY, seconds)
        self.identity = Identity(d[8], d[9], d[11], d[12] | d[13] << 8, d[14] | d[15] << 8)
        if self.identity[:2] != (32, 5):
            raise Problem(f"Another chip than expected (family {d[8]}, type {d[9]}).")
        return self.identity

    def sum(self):
        d = self.command(CHECKSUM, 15)
        return d[8] | d[9] << 8

    def listening(self, seconds=2):
        """Proves that the bootloader takes commands: two different ones are answered."""
        try:
            self.identify(seconds)
            self.sum()
        except Failed:
            return False
        self.mode = "commands"
        return True

    def resync(self):
        """A bootloader that still expects packets is filled up with identity questions until it answers one."""
        self.mode = "unknown"
        if self.listening() or self.listening():
            return
        self.say("  The bootloader seems to wait for packets. Filling up.")
        refused = 0
        for n in range(1, CHUNKS + 129):
            try:
                self.send(IDENTIFY)
                refused = 0
            except OSError:
                refused += 1
                if refused >= MAX_REFUSED:
                    raise Failed("The bootloader refuses every report.") from None
            self.sleep(SLOW)
            if n % 64 == 0 and self.listening(.3):
                return
        raise Failed("The bootloader does not answer.")

    def erase(self):
        d = self.command(ERASE, ERASE_TIME)
        if d[8] | d[9] << 8 or self.sum():
            raise Failed("The memory is not empty after erasing.")
        self.blank = True

    def write(self):
        self.command(WRITE, 15)
        self.mode, self.index = "data", 0
        end = self.now() + WRITE_TIME
        while self.index < CHUNKS:
            try:
                self.send(self.image.chunk(self.index))
            except OSError as e:
                raise Failed(f"Packet {self.index} was refused ({e.strerror or e}).") from None
            self.sleep(self.pace)
            if self.index % 512 == 0:
                self.say(f"  written {self.index * 100 // CHUNKS} %")
            if self.now() > end:
                raise Failed("Writing takes too long.")
        self.mode = "unknown"
        end = self.now() + 15
        while True:  # the answer to the start of writing can still stand there, whole or in part
            done = self.reply(WRITE, 15)
            total = done[8] | done[9] << 8
            if total == self.image.sum:
                break
            if self.now() > end:
                raise Failed(f"Wrong sum after writing: {total:04X}, not {self.image.sum:04X}.")
            self.sleep(.05)
        for _ in range(2):
            self.identify()
            total = self.sum()
            if total != self.image.sum:
                raise Failed(f"Wrong sum: {total:04X}, not {self.image.sum:04X}.")
        self.mode, self.verified = "commands", True


# ---------------------------------------------------------------- one flash
class Mark:
    """A file that says: an erase was started, and since then no good firmware was seen running."""

    def __init__(self, path=MARK):
        self.path = Path(path)

    def is_set(self):
        return os.path.lexists(self.path)

    def product(self):
        """The keyboard version whose flash broke off, or "" if the file does not say."""
        try:
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return next((x[9:] for x in lines if x.startswith("version: ")), "")

    def _sync(self, folder):
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def set(self, text):
        self.path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
                f.flush()
                os.fsync(f.fileno())
            self._sync(self.path.parent)
            self._sync(self.path.parent.parent)
        except BaseException:
            self.clear()
            raise

    def clear(self):
        with contextlib.suppress(OSError):
            self.path.unlink()
            self._sync(self.path.parent)


class Flash:
    def __init__(self, board, image, stock, say, rescue=False, now=time.monotonic, sleep=time.sleep,
                 ioctl=fcntl.ioctl, obstacles=lambda: (), mark=None, **roots):
        self.obstacles, self.shut, self.mark = obstacles, None, mark or Mark()
        self.board, self.stock, self.say, self.rescue = board, stock, say, rescue
        self.now, self.sleep, self.roots = now, sleep, roots
        self.rom = Rom(image, say, now, sleep, dirty=rescue or self.mark.is_set(), ioctl=ioctl, **roots)
        there = self.here(BOOT_ID)
        self.cold = bool(there and there.number == board.number)  # it already has the ID of the bootloader
        self.interrupted = self.entered = False

    def here(self, usb_id):
        found = [b for b in dv.boards(usb_id, **self.roots) if b.port == self.board.port]
        return found[0] if found else None

    def _signal(self, *_):
        self.interrupted = True

    def _pause(self, seconds):
        end = self.now() + seconds
        while not self.interrupted and self.now() < end:
            self.sleep(.1)

    def _stop_if_interrupted(self):
        if self.interrupted:
            raise Problem("Interrupted.")

    def run(self):
        """The exit code. Raises Problem only if nothing was sent."""
        catch = sorted(signal.valid_signals() - {signal.SIGKILL, signal.SIGSTOP, signal.SIGCHLD, signal.SIGSEGV,
                                                 signal.SIGBUS, signal.SIGFPE, signal.SIGILL, signal.SIGABRT})
        old = {}
        for s in catch:
            before = signal.getsignal(s)
            if before is not None:
                old[s] = before
        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP):
            signal.signal(s, self._signal)
        try:
            self.rom.open(self.board)
            self.shut = Shut(self.board)
            self.say(f"Hands off all keyboards. Starting in {dv.HANDS_OFF} seconds.")
            self._pause(dv.HANDS_OFF)
            self._stop_if_interrupted()
            if any(self.obstacles()):
                raise Problem("Something got in the way meanwhile. Look with --plan.")
            now_there = self.here(BOOT_ID if self.cold else STOCK_ID)
            if not now_there or now_there.number != self.board.number:
                raise Problem("The keyboard on the USB has changed. Start again.")
            self.entered = True
            try:
                self._enter()
                self._stop_if_interrupted()
                self._note()
            except Exception as e:
                self.say(f"PROBLEM: {e}" if isinstance(e, Problem) else f"PROBLEM: unexpected error {e!r}")
                return self._home_unerased()
            for s in old:  # from here on nothing may stop it
                signal.signal(s, signal.SIG_IGN)
            return self._flash()
        finally:
            self.rom.close()
            if self.shut:
                self.shut.release()
            for s, handler in old.items():
                signal.signal(s, handler)

    # ---- before the erase
    def _note(self):
        if not self.mark.is_set():
            try:
                self.mark.set(f"{datetime.now():%Y-%m-%d %H:%M:%S} erase started, for {self.rom.image.name}, "
                              f"sha256 {self.rom.image.sha}. Only f98flash.py --rescue may go on.\nversion: {self.stock.product}")
            except OSError as e:
                raise Problem(f"Could not write {self.mark.path} ({e.strerror}), so nothing is erased.") from None
        self.rom.noted = True

    def _question(self):
        try:
            return self.rom.identify(4)
        except Failed:
            return None

    def _enter(self):
        rom = self.rom
        if self.rescue:
            self.say("Asking the bootloader who it is.")
            if not self._question() and not self.cold:  # normal ID: maybe firmware that hangs
                self._magic()
                self._question()
            rom.resync()
        else:
            self._magic()
            try:
                self._steady()
            except Lost:
                self._reopen(20)
                self._steady()
        i, total = rom.identity, rom.sum()
        self.say(f"Chip family {i.family}, type {i.type}, revision {i.revision}. Code option {i.option:04X}, "
                 f"security {i.security:04X}. Sum of the memory {total:04X}.")
        if not self.rescue:
            if i.option != 0xFFFF:
                raise Problem("The code option is not FFFF.")
            if i.security not in (0x5A5A, 0xFFFF):
                raise Problem("Unknown security level.")
            if total == 0:
                raise Problem("The memory reads as empty although the keyboard was working.")

    def _steady(self):
        """The kernel resets a port about a second after its input stops answering. Better seen now than later."""
        self.rom.identify()
        self._pause(STEADY)
        self._stop_if_interrupted()
        if not self.rom.listening():
            raise Problem("The bootloader does not answer reliably.")

    def _magic(self):
        self.say("Jumping into the bootloader. The keyboard goes dead now.")
        try:
            self.rom.send(MAGIC)
            self._pause(dv.SETTLE)
            self._stop_if_interrupted()
            self.rom.identify(4)
        except Lost:
            # A port reset by the kernel would bring the bootloader back under its own ID. That is as good.
            self.say(f"  It left the USB. Waiting for {BOOT_ID} at the same place.")
            self._reopen(20)
        except (OSError, Failed):
            pass

    def _reopen(self, seconds):
        """Waits for the bootloader at the same place on the USB."""
        self.rom.close()
        end = self.now() + seconds
        why = "The keyboard did not come back."
        while self.now() < end:
            self.sleep(.5)
            board = self.here(BOOT_ID)
            if not board:
                board = self.here(STOCK_ID)
                if board and board.number != self.board.number:
                    raise Problem("The keyboard restarted into its firmware by itself.")
            if board:
                try:
                    self.rom.open(board)
                    return
                except Problem as e:  # just appeared: permissions may come a moment later
                    why = str(e)
        raise Problem(why)

    def _home_unerased(self):
        """Nothing was erased by this run."""
        if self.rescue:
            self.say("\nThis run erased nothing. The keyboard was already in trouble, so it is not restarted.\n"
                     "Leave the cable in and run --rescue once more. If it fails again, see section 5 of FLASHING-PLAN.md.")
            return 1
        self.say("Nothing was erased. Sending the keyboard back to its firmware.")
        try:
            if not self.rom.port:
                self._reopen(5)
        except Problem:
            pass
        back = self._leave()
        self.say("\nSTOPPED before erasing. " + ("The keyboard is back." if back else dv.RECOVERY))
        return 1

    # ---- from the erase on
    def _flash(self):
        rom, closed = self.rom, False
        self.say("From here on Ctrl+C and closing the window have no effect.")
        for number in range(1, ROUNDS + 1):
            self.say(f"Round {number} of {ROUNDS}: erasing, then writing {rom.image.name}.")
            try:
                if not rom.port:
                    self._reopen(RETURN_TIME)
                if rom.mode != "commands":
                    rom.resync()
                rom.erase()
                i = rom.identify()
                if i.option & 5 != 5 and not closed:
                    closed = True
                    rom.image = self.stock
                    self.say(f"  WARNING: the code option reads {i.option:04X}, the ways into the bootloader at "
                             "power-up may be closed. So the official firmware is written instead.")
                rom.write()
                break
            except Lost as e:
                self.say(f"  PROBLEM: {e}")
                rom.close()
            except Exception as e:
                self.say(f"  PROBLEM: {e}" if isinstance(e, Problem) else f"  PROBLEM: unexpected error {e!r}")
                rom.mode = "unknown"
                stock = self.here(STOCK_ID)
                if stock and stock.number != self.board.number:
                    self.say("\nIt runs firmware again, perhaps damaged. DO NOT PULL THE CABLE. Run --rescue now.")
                    return 3
            rom.pace = SLOW
        else:
            return self._give_up(closed)
        self.say(f"Written and checked: sum {rom.image.sum:04X}. Restarting the keyboard.")
        if self._leave():
            self.mark.clear()
            self.say("\nDONE. The keyboard is back on the USB. Now check that everything works (FLASHING-PLAN.md, step 3).")
            return 0
        self.say("\nThe memory is right, but the keyboard was not seen coming back. If it does not type:\n"
                 "1. Leave the cable in and run --rescue.\n"
                 "2. Only then: switch on wired, pull the cable, wait 10 seconds, plug it in again.")
        return 1

    def _give_up(self, closed):
        """Five rounds failed. An empty memory waits in the bootloader after power loss; a wrong one may start and hang."""
        rom = self.rom
        if not closed:
            self.say("Giving up. Erasing once more, so that no damaged firmware can start.")
            try:
                if not rom.port:
                    self._reopen(10)
                rom.resync()
                rom.erase()
                self.say("\nNOT WRITTEN. The memory is empty.\n" + LEAVE_CABLE +
                         f"\nShould the power fail now, it most likely comes back as {BOOT_ID}.")
                return 3
            except Exception as e:
                self.say(f"  PROBLEM: {e}")
        self.say("\nNOT WRITTEN, and what is in the memory is unknown.\n" + LEAVE_CABLE +
                 "\nWithout power now, it may be impossible to reach without opening the case.")
        return 3

    def _leave(self):
        """Command 7, then waits for the keyboard. True if it came back with its normal ID."""
        def leave():
            try:
                self.rom.send(LEAVE)
            except (OSError, Lost):
                pass  # the restart can cut it off
        if self.rom.port:
            leave()
        self.rom.close()
        start, seen, again = self.now(), None, False
        while self.now() < start + dv.BACK:
            self.sleep(.25)
            passed = self.now() - start
            stock, boot = self.here(STOCK_ID), self.here(BOOT_ID)
            if stock and stock.number != self.board.number and dv.is_ours(stock) and stock.product == self.stock.product \
                    and dv.control_node(stock):
                seen = seen if seen is not None else self.now()
                if self.now() - seen >= 2 and passed >= dv.QUIET:
                    return True
                continue
            seen = None
            waiting = boot or (stock if stock and stock.number == self.board.number else None)
            if not again and passed >= dv.LEAVE_AGAIN and waiting:
                again = True
                try:
                    self.rom.open(waiting)
                    leave()
                except Problem:
                    pass
                self.rom.close()
        return False


# ---------------------------------------------------------------- before the start
class Say:
    """Prints and logs from a thread of its own, once run() was called: a stopped terminal or a full disk cannot hold up a flash."""

    def __init__(self, folder):
        self.path = Path(folder).resolve() / datetime.now().strftime("f98flash-%Y%m%d-%H%M%S-%f.txt")
        self.file = open(self.path, "x", encoding="utf-8")
        self.out, self.queue = sys.stdout, queue.Queue()

    def start(self, text):
        """The first lines must reach the disk."""
        self.file.write(text + "\n")
        self.file.flush()
        os.fsync(self.file.fileno())

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:
            stamp, text = self.queue.get()
            for write in (lambda: print(f"{stamp} {text}", file=self.file, flush=True),
                          lambda: print(text, file=self.out, flush=True)):
                try:
                    write()
                except (OSError, ValueError):
                    pass
            self.queue.task_done()

    def __call__(self, text):
        self.queue.put((f"{datetime.now():%H:%M:%S}", text))

    def finish(self, seconds=3):
        end = time.monotonic() + seconds
        while self.queue.unfinished_tasks and time.monotonic() < end:
            time.sleep(.01)


class Awake:
    """Holds systemd's lock against sleep, shutdown and the lid."""

    def __init__(self, command=("systemd-inhibit", "--what=sleep:shutdown:idle:handle-lid-switch", "--who=f98flash",
                                "--why=Writing keyboard firmware", "--mode=block", "sh", "-c", "echo held; exec cat")):
        try:
            self.child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            raise Problem(f"Could not keep the computer awake: {command[0]} ({e.strerror}).") from None
        if self.child.stdout.readline() != b"held\n":
            self.release()
            raise Problem("Could not keep the computer awake (systemd-inhibit was refused).")

    def release(self):
        self.child.stdin.close()
        self.child.stdout.close()
        self.child.wait()


def find(rescue, newer=False, **roots):
    if not rescue:
        if dv.boards(BOOT_ID, **roots):
            raise Problem(f"A device waits in its bootloader ({BOOT_ID}). If it is your F98 Pro, use --rescue.")
        return dv.pick(newer, **roots)
    waiting, normal = dv.boards(BOOT_ID, **roots), dv.boards(STOCK_ID, **roots)  # both give no name if in the ROM
    if len(waiting) + len(normal) != 1:
        raise Problem(f"{len(waiting)} devices with the ID {BOOT_ID} and {len(normal)} with {STOCK_ID} found. "
                      "There must be exactly one, the F98 Pro. Unplug the others, NOT the one that waits.")
    if waiting:
        return waiting[0]._replace(product="")
    return normal[0] if not normal[0].product else dv.pick(**roots)


def in_the_way(board, proc="/proc", **roots):
    """Programs that have the keyboard open, and programs known to talk to keyboards."""
    ours, pid = set(), str(os.getpid())  # sudo and the shell that started us
    while pid not in ours | {"", "0"}:
        ours.add(pid)
        pid = (dv.read(Path(proc, pid, "stat")).rpartition(")")[2].split() + ["", ""])[1]
    found = [f for f in dv.other_programs(board._replace(nodes=board.nodes + [usb_node(board, **roots)]), proc)
             if "has the keyboard open" in f or f.rpartition(" ")[2][:-1] not in ours]
    for entry in Path(proc).glob("[0-9]*"):
        name = dv.read(entry / "cmdline").split("\0")[0].replace("\\", "/").rpartition("/")[2].lower()
        if name.startswith(TALKERS) and entry.name not in ours \
                and not any(f.endswith(f"(process {entry.name})") for f in found):
            found.append(f"{name} (process {entry.name})")
    return found


class Shut:
    """Takes the permissions off the keyboard's device files, so that nothing but root opens them from now on.
    Wine, for one, opens every HID device whenever a Windows program starts. Replugging makes new files."""

    def __init__(self, board):
        self.files = []
        for node in board.nodes:
            with contextlib.suppress(OSError):
                state = os.stat(node.path)
                self.files.append((node.path, state.st_ino, state.st_mode & 0o777))
                os.chmod(node.path, 0)

    def release(self):
        for path, number, mode in self.files:
            with contextlib.suppress(OSError):
                if os.stat(path).st_ino == number:
                    os.chmod(path, mode)


def on_battery(sys_root="/sys"):
    for supply in Path(sys_root, "class/power_supply").glob("*"):
        if (dv.read(supply / "type"), dv.read(supply / "status")) == ("Battery", "Discharging") \
                and dv.read(supply / "scope") != "Device":
            return True
    return False


def detached(work):
    """Runs work() in a session of its own, so neither the terminal nor sudo can take it down with them."""
    child = os.fork()
    if child == 0:
        code = 1
        try:
            os.setsid()
            code = work()
        finally:
            os._exit(code)
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP):
        signal.signal(s, lambda number, _: os.kill(child, number))
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])


def show_plan(board, image, stock, word, rescue, others, battery):
    node = feature_node(board)
    print(f'Keyboard: "{board.product or "a device without a name"}", USB place {board.port}, '
          + (f"through {node.path}" if node else f"through the USB directly"))
    print(f"Image:    {image.name}, sum {image.sum:04X}, sha256 {image.sha}")
    print(f"""
What will happen
  {"The bootloader is asked who it is" if rescue else "The keyboard jumps into its bootloader and is asked who it is"}. If anything is unexpected, it stops there.
  Then ALL 256 KB are erased, {CHUNKS} packets are written, the last one with the "valid" mark, the sum is checked,
  and the keyboard restarts. If something fails it starts over from the erase, up to {ROUNDS} times.
  It takes about a minute, with failures up to a quarter of an hour. The keyboard is DEAD meanwhile.
  Your lighting, key changes and macros are lost, perhaps also the pairing with the 2.4 GHz receiver.
  A wrong or unlucky flash can make the keyboard unusable until its case is opened, or for good.

Before you go on
  - The dry visit (dry_visit.py) went well on this keyboard. Advice: write the official image first, so that only one thing is new.
  - Switch on WIRED, battery charged, cable straight into the computer, no hub.
  - A second keyboard is connected and works, so that you can type --rescue if needed.
  - No Windows machine, no OpenRGB, no F98 Control is running.
  - Once it runs, touch NO key on ANY keyboard, above all not Caps, Num or Scroll Lock, and do not pull the cable.

What is sent, each as a feature report of 64 bytes (nothing else can be sent)
  magic     {MAGIC[:12].hex(" ")} ...   {"only if the bootloader does not answer" if rescue else "once"}
  identity  {IDENTIFY[:12].hex(" ")} ...
  checksum  {CHECKSUM[:12].hex(" ")} ...
  erase     {ERASE[:12].hex(" ")} ...   pages 0 to 255
  write     {WRITE[:12].hex(" ")} ...   then the {CHUNKS} packets of the image
  leave     {LEAVE[:12].hex(" ")} ...   only with a right sum, or if nothing was erased""")
    if others:
        print("\nIN THE WAY, close it first:\n  " + "\n  ".join(others))
        if any("winedevice" in o for o in others):
            print("  (winedevice belongs to Wine, Proton or Lutris: close all Windows programs, also in the tray)")
    if battery:
        print("\nIN THE WAY: this computer runs on its battery. Plug it in.")
    print(f"\nTo start, you will have to type: {word}")


def main(argv=None, ask=input, now=time.monotonic, sleep=time.sleep, ioctl=fcntl.ioctl, proc="/proc", folder=".",
         awake=Awake, apart=detached, is_root=lambda: os.geteuid() == 0, mark=MARK, **roots):
    parser = argparse.ArgumentParser(description="Write the firmware of an AULA F98 Pro V2 or first F98 Pro.")
    parser.add_argument("--official", required=True, metavar="FILE", help="your copy of the official image, always needed")
    parser.add_argument("image", nargs="?", help="an image made by f98patch.py; without it the official one is written")
    parser.add_argument("--rescue", action="store_true", help="the keyboard waits in its bootloader; official image only")
    parser.add_argument("--from-125", action="store_true",
                        help="put the official 1.07 on a first F98 Pro that has 1.25; there is no way back")
    parser.add_argument("--plan", action="store_true", help="show everything, open and send nothing")
    args = parser.parse_args(argv)
    lock, say = None, None
    try:
        if args.rescue and args.image:
            raise Problem("--rescue writes only the official image.")
        stock = official(load(args.official))
        if args.from_125 and (args.image or args.rescue or stock.product != dv.FIRST):
            raise Problem("--from-125 writes only the official image of the first F98 Pro.")
        image = patched(load(args.image), stock) if args.image else stock
        word = f"RESCUE {image.sum:04X}" if args.rescue else \
            f"PATCHED {image.sha[:8].upper()}" if args.image else f"OFFICIAL {image.sum:04X}"
        mark = Mark(mark)
        if mark.is_set() and not args.rescue:
            raise Problem(f"An earlier flash was not finished ({mark.path}), so the memory may hold damaged firmware.\n"
                          "Leave the cable in and use --rescue. Do not start dry_visit.py either: it would start that "
                          "firmware.")
        board = find(args.rescue, args.from_125, **roots)
        if args.from_125 and (board.product, board.version) != dv.NEWER:
            raise Problem("This keyboard does not have firmware 1.25, so it does not need this step.")
        same_version(board, stock, **roots)
        first = stock.product == dv.FIRST
        noted = mark.product()
        if args.rescue and noted and noted != stock.product:
            raise Problem(f'The flash that broke off was for "{noted}", but this image is for "{stock.product}". Use the other one.')
        if first:
            word = "FIRST " + word
        if args.from_125:
            word = "NO WAY BACK " + word
        if not board.product:
            word += " NO NAME"
        sys_root = roots.get("sys_root", "/sys")

        def obstacles():
            return in_the_way(board, proc, **roots), on_battery(sys_root)
        others, battery = obstacles()
        show_plan(board, image, stock, word, args.rescue, others, battery)
        if first:
            print("\nFIRST F98 PRO: NOBODY HAS DONE THIS ON A REAL ONE YET. It was tested in an emulator only.\n"
                  "It can break the keyboard for good. Go on only if you accept that.")
        if args.from_125:
            print("\nFROM 1.25 TO 1.07: THERE IS NO WAY BACK. Nobody has a copy of 1.25, and yours cannot be read out.\n"
                  "A keyboard sold with 1.25 may have other parts inside. Then 1.07 can leave the keys, the knob, the screen\n"
                  "or the wireless dead, or the whole keyboard, for good.")
        if args.plan:
            print("\nOnly the plan was shown. Nothing was opened or sent.")
            return 2
        if not is_root():
            raise Problem("Start it with sudo. Only root sees every program that has the keyboard open, and only root "
                          f"may surely open {BOOT_ID}, should the keyboard change to it halfway.")
        if others or battery:
            raise Problem("Something is in the way, see above.")
        try:
            say = Say(folder)
            say.start(f"{datetime.now():%Y-%m-%d %H:%M:%S} f98flash: {word}, sha256 {image.sha}, USB place {board.port}, "
                      f"number {board.number}, rescue {args.rescue}")
        except OSError as e:
            raise Problem(f"Could not write the log here ({e.strerror}).") from None
        try:
            typed = ask("\n" + ("" if board.product else "It does not say what it is. Any keyboard with this kind of chip "
                                "looks the same.\nGo on only if it is this one and no other: " + stock.product + ".\n")
                        + ("" if args.rescue else "Best typed on the F98 itself: that shows it works now.\n")
                        + f"Type {word} and Enter to start, anything else to stop. > ")
        except (EOFError, KeyboardInterrupt):
            typed = ""
        if " ".join(typed.split()).upper() != word:
            raise Problem("Stopped.")
        lock = awake()
        flash = Flash(board, image, stock, say, args.rescue, now, sleep, ioctl, obstacles, mark, **roots)

        def work():
            say.run()  # here and not earlier: threads do not survive a fork
            try:
                return flash.run()
            except Problem as e:
                say(f"{e} Nothing was sent.")
                return 2
            finally:
                say.finish()
        code = apart(work)
        if code not in (0, 1, 2, 3):  # killed from outside
            print(f"\nThe program was killed ({code}).\n{LEAVE_CABLE}")
            code = 3
        print(f"\nLog: {say.path}")
        return code
    except Problem as e:
        print(f"\n{e} Nothing was sent.")
        return 2
    finally:
        if lock:
            lock.release()
        if say and not say.file.closed and not say.queue.unfinished_tasks:
            with contextlib.suppress(OSError):
                say.file.close()


if __name__ == "__main__":
    sys.exit(main())
