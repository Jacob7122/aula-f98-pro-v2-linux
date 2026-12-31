#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Dry visit to the bootloader of an AULA F98 Pro V2 or first F98 Pro (step 2 of firmware/FLASHING-PLAN.md).

Asks the chip who it is and returns to the normal firmware. It cannot erase or write: the four reports
below are the only ones that Port.send() lets through.

    python3 dry_visit.py --plan    show everything, open nothing, send nothing
    python3 dry_visit.py           the visit; asks for a typed word first

Exit code: 0 = go on with the plan, 1 = stop, 2 = nothing was sent.
"""
import argparse
import array
import contextlib
import errno
import fcntl
import os
import signal
import struct
import sys
import time
from collections import namedtuple
from datetime import datetime
from pathlib import Path

# 64 bytes each. In front of them goes the report number, always 0 (the interface has no numbered reports).
MAGIC = bytes.fromhex("aa42895aff7162cc").ljust(64, b"\0")  # stock firmware: jump into the ROM bootloader
IDENTIFY = bytes.fromhex("01aa5500").ljust(64, b"\0")
CHECKSUM = bytes.fromhex("06aa5500").ljust(64, b"\0")
LEAVE = bytes.fromhex("07aa5500").ljust(64, b"\0")

SET_FEATURE, GET_FEATURE = 0xC0414806, 0xC0414807  # HIDIOCSFEATURE(65), HIDIOCGFEATURE(65)
STOCK_ID, BOOT_ID, VERSION, PRODUCT = "0c45:800a", "0c45:7140", "0101", "AULA-F98Pro V2"
# The first F98 Pro, with the firmware found in AULA's software for it. It does not fit every board.
FIRST_VERSION, FIRST = "0107", "AULA-F98Pro"
FIRST_120 = "0120"  # AULA's 1.20 for the first F98 Pro; it reads the knob on other pins than 1.07
# and the sums of the official images
KNOWN = {(PRODUCT, VERSION): 0x59DF, (FIRST, FIRST_VERSION): 0xCAFE, (FIRST, FIRST_120): 0x4ACA}
INTERFACE = "03"
# Vendor page FF13, 64 byte input, output and feature report, no report numbers. Read from the keyboard.
DESCRIPTOR = bytes.fromhex("0613ff0901a101150026ff007508954009028102090391020a00ffb102c0")
# Firmware 1.07 of the first F98 Pro gives this interface no IN endpoint. Linux then binds no HID driver to it, so there is
# no hidraw device, and it is reached through the USB device file. Its description: interface, HID (30 bytes), endpoint.
NO_INPUT = bytes.fromhex("090403000103000000" "092111010001221e00" "07050603400001")
GONE = (errno.ENODEV, errno.ENXIO, errno.ESHUTDOWN)
WORD = "VISIT"

# USB without the HID driver
CTRL = "@BBHHHIP"  # struct usbdevfs_ctrltransfer
USB_CONTROL = 3 << 30 | struct.calcsize(CTRL) << 16 | ord("U") << 8
CLAIM = "=II256s"  # struct usbdevfs_disconnect_claim; flag 2 with "usbfs": from any driver, not from a program like this
USB_CLAIM = 2 << 30 | struct.calcsize(CLAIM) << 16 | ord("U") << 8 | 27

# Seconds
HANDS_OFF = 3    # so that no key is held down when the keyboard goes silent
SETTLE = 1       # after the magic: a question that arrives during the jump can upset it
ANSWER = 5       # for each answer
QUIET = 3        # after "leave": nothing may be sent while the chip restarts
LEAVE_AGAIN = 10
BACK = 30        # for the keyboard to return

EXPLAIN = f"""\
What will happen
  The keyboard jumps into the bootloader in its chip, answers two questions (who are you, what is the sum
  of your memory) and restarts. Nothing is erased or written.
  The keyboard is DEAD for some seconds: no typing, maybe no lights. This tool goes on by itself and needs
  no key. It takes about 10 seconds, at worst about a minute and a half.

Before you go on
  - The switch on the keyboard is on WIRED, the cable goes straight into the computer.
  - A second keyboard or the mouse with an on-screen keyboard is ready.
  - No other program is sending anything to the keyboard; F98 Control is closed.
  - During the visit press NO key on ANY keyboard. Above all not Caps, Num or Scroll Lock: the computer
    would send the new state of the lamps to the bootloader.
  - Do not pull the cable before the tool has finished."""

RECOVERY = f"""\
If the keyboard does not type
  This tool erased nothing, so the normal firmware should still be there.
  1. Switch on WIRED, pull the cable, wait 10 seconds, plug it in again.
     (With the switch on wireless the battery keeps the chip on, and pulling the cable does nothing.)
  2. Still dead: try once more with a longer wait, another cable and another USB port.
  3. Still dead: look at the USB list (command: lsusb).
     {BOOT_ID}: it waits in the bootloader. AULA's official updater looks for this ID (seen in its code, not
     tried). It erases and rewrites the keyboard, so first read "If the keyboard looks dead" in FLASHING-PLAN.md.
     {STOCK_ID}: either it still waits in the bootloader or the firmware hangs. The same updater is the next step.
     Neither: only the BOOT pads inside the case are left. Ask for help before opening it."""


class Problem(Exception):
    """A reason to stop."""


class Lost(Problem):
    """The keyboard left the USB."""


Node = namedtuple("Node", "path dev interface descriptor")
Board = namedtuple("Board", "port number version product nodes")  # port: the place on the USB, like "1-1"
Identity = namedtuple("Identity", "family type revision option security")


# ---------------------------------------------------------------- finding it: reads sysfs, opens no device
def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def boards(usb_id, sys_root="/sys", dev_root="/dev"):
    found = []
    for usb in sorted(Path(sys_root, "bus/usb/devices").glob("*")):
        if f"{read(usb / 'idVendor')}:{read(usb / 'idProduct')}" != usb_id:
            continue
        nodes = []
        for raw in sorted(usb.glob("*:*/*/hidraw/hidraw*")):
            hid = raw.parent.parent
            try:
                descriptor = (hid / "report_descriptor").read_bytes()
            except OSError:
                continue
            nodes.append(Node(f"{dev_root}/{raw.name}", read(raw / "dev"), read(hid.parent / "bInterfaceNumber"),
                              descriptor))
        board = Board(usb.name, read(usb / "devnum"), read(usb / "bcdDevice"), read(usb / "product"), nodes)
        if board.product == FIRST and not any(n.interface == INTERFACE for n in nodes):
            with contextlib.suppress(OSError, ValueError):
                if NO_INPUT in (usb / "descriptors").read_bytes():
                    path = f"{dev_root}/bus/usb/{int(read(usb / 'busnum')):03}/{int(board.number):03}"
                    nodes.append(Node(path, read(usb / "dev"), INTERFACE, DESCRIPTOR))
        found.append(board)
    return found


def is_ours(board):
    """One of the versions whose official image we have"""
    return (board.product, board.version) in KNOWN


def expected(board, before):
    """After a restart: a version we know, or the one that was there before"""
    return is_ours(board) or (board.product, board.version) == (before.product, before.version)


def control_node(board):
    fit = [n for n in board.nodes if n.interface == INTERFACE and n.descriptor == DESCRIPTOR]
    return fit[0] if len(fit) == 1 else None


def pick(**roots):
    """The one keyboard, or a Problem. The name must be right; any firmware version is let in."""
    if boards(BOOT_ID, **roots):
        raise Problem(f"A device is already waiting in a bootloader ({BOOT_ID}). This tool only starts from a "
                      "working keyboard.")
    found = boards(STOCK_ID, **roots)
    if not found:
        raise Problem(f"No keyboard with the ID {STOCK_ID} found. Connect it with the cable, switch on wired.")
    if len(found) > 1:
        raise Problem(f"{len(found)} keyboards with the ID {STOCK_ID} found. Unplug all but the F98 Pro.")
    board = found[0]
    if board.product not in (PRODUCT, FIRST):
        raise Problem(f'This is "{board.product}", version {board.version or "?"}, not "{PRODUCT}" or "{FIRST}". '
                      "Many models share the ID.")
    if not control_node(board):
        raise Problem(f"Interface {INTERFACE} does not look as expected (64 byte feature report, no number).")
    return board


def other_programs(board, proc="/proc"):
    """Programs that are F98 Control or that have the keyboard open."""
    paths, found = {n.path for n in board.nodes}, []
    for entry in Path(proc).glob("[0-9]*"):
        if entry.name == str(os.getpid()):
            continue
        command = read(entry / "cmdline").replace("\0", " ").strip()
        what = "F98 Control" if "f98-control" in command.lower() or "f98control" in command.lower() else ""
        try:
            if any(os.readlink(fd) in paths for fd in (entry / "fd").iterdir()):
                what = (what or command[:60] or "a program") + ", has the keyboard open"
        except OSError:
            pass
        if what:
            found.append(f"{what} (process {entry.name})")
    return found


# ---------------------------------------------------------------- talking to it
class Port:
    """The control interface. send() is the only function in this file that writes to a device."""

    def __init__(self, node, ioctl=fcntl.ioctl):
        self.ioctl = ioctl
        try:
            self.fd = os.open(node.path, os.O_RDWR | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW)
        except PermissionError:
            raise Problem(f"No permission to open {node.path}. Install the udev rule of F98 Control, then replug.") from None
        except OSError as e:
            raise Problem(f"Could not open {node.path} ({e.strerror}).") from None
        try:
            number = os.fstat(self.fd).st_rdev
            if f"{os.major(number)}:{os.minor(number)}" != node.dev:
                raise Problem("The keyboard was replugged. Start again.")
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # F98 Control respects this lock
        except BlockingIOError:
            self.close()
            raise Problem("F98 Control is talking to the keyboard right now. Close it first.") from None
        except BaseException:
            self.close()
            raise

    def send(self, report):
        if report not in (MAGIC, IDENTIFY, CHECKSUM, LEAVE):
            raise ValueError("refusing to send anything but the four reports of the dry visit")
        if self.ioctl(self.fd, SET_FEATURE, bytearray(b"\0" + report)) != 65:
            raise OSError(errno.EIO, "report not sent completely")

    def get(self):
        buffer = bytearray(65)
        size = self.ioctl(self.fd, GET_FEATURE, buffer)
        return bytes(buffer[1:size])

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class UsbPort:
    """An interface without the HID driver. It is taken from the driver if there is one."""

    def __init__(self, node, ioctl=fcntl.ioctl):
        self.ioctl, self.interface = ioctl, int(node.interface)
        try:
            self.fd = os.open(node.path, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        except OSError as e:
            raise Problem(f"Could not open {node.path} ({e.strerror}).") from None
        try:
            number = os.fstat(self.fd).st_rdev
            if f"{os.major(number)}:{os.minor(number)}" != node.dev:
                raise Problem("The keyboard was replugged.")
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # F98 Control respects this lock
            ioctl(self.fd, USB_CLAIM, bytearray(struct.pack(CLAIM, self.interface, 2, b"usbfs")))
        except OSError as e:
            self.close()
            raise Problem(f"Another program holds the keyboard ({e.strerror}).") from None
        except BaseException:
            self.close()
            raise

    def control(self, kind, request, data):
        """One HID class request for feature report 0. Returns the number of bytes moved."""
        where, _ = data.buffer_info()
        return self.ioctl(self.fd, USB_CONTROL, bytearray(struct.pack(
            CTRL, kind, request, 0x0300, self.interface, 64, 5000, where)))

    def send(self, report):
        if report not in (MAGIC, IDENTIFY, CHECKSUM, LEAVE):
            raise ValueError("refusing to send anything but the four reports of the dry visit")
        if self.control(0x21, 9, array.array("B", report)) != 64:
            raise OSError(errno.EIO, "report not sent completely")

    def get(self):
        data = array.array("B", bytes(64))
        size = self.control(0xA1, 1, data)  # first, as it fills data
        return data.tobytes()[:size]

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def connect(node, ioctl=fcntl.ioctl):
    return (UsbPort if "/bus/usb/" in node.path else Port)(node, ioctl)


class Visit:
    """One visit. After the magic, nothing here raises before "leave" was tried."""

    def __init__(self, board, say, port_type=connect, now=time.monotonic, sleep=time.sleep, **roots):
        self.board, self.say, self.port_type, self.now, self.sleep, self.roots = board, say, port_type, now, sleep, roots
        self.interrupted = self.entered = self.back = False
        self.identity = self.sum = self.port = None
        self.problems = []

    # ---- signals only set a mark, so they can never hit between two steps
    def _signal(self, *_):
        self.interrupted = True

    def run(self):
        """True if the magic was sent."""
        names = [getattr(signal, n) for n in ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT", "SIGTSTP")]
        old = {s: signal.signal(s, self._signal) for s in names}
        try:
            self.port = self.port_type(control_node(self.board))
            self.say(f"Take your hands off all keyboards. Starting in {HANDS_OFF} seconds.")
            self._pause(HANDS_OFF)
            if self.interrupted:
                raise Problem("Interrupted.")
            if [(b.port, b.number) for b in boards(STOCK_ID, **self.roots)] != [(self.board.port, self.board.number)]:
                raise Problem("The keyboards on the USB have changed. Start again.")
            self.entered = True
            try:
                self._ask()
            except Problem as e:
                self._problem(str(e))
            except Exception as e:  # whatever it is, the keyboard must be sent home
                self._problem(f"Unexpected error: {e!r}")
            try:
                self._go_home()
            except Exception as e:
                self._problem(f"Unexpected error while leaving: {e!r}")
        finally:
            if self.port:
                self.port.close()
            for s, handler in old.items():
                signal.signal(s, handler)
        return self.entered

    def _problem(self, text):
        self.problems.append(text)
        self.say("  PROBLEM: " + text)

    def _pause(self, seconds):
        """Ends early after Ctrl+C."""
        end = self.now() + seconds
        while not self.interrupted and self.now() < end:
            self.sleep(.1)

    def _send(self, name, report):
        """An error is no proof that the report did not arrive, so only a missing keyboard counts."""
        self.say(f"  send  {name}: {report[:8].hex(' ')} + 56 x 00")
        try:
            self.port.send(report)
        except OSError as e:
            if e.errno in GONE:
                raise Lost("The keyboard left the USB.") from None
            self.say(f"        (the computer reports: {e.strerror or e}; it may have arrived all the same)")

    def _answer(self, name, report):
        self._send(name, report)
        end, last = self.now() + ANSWER, "nothing"
        while True:
            self.sleep(.02)
            try:
                data = self.port.get()
                last = data[:16].hex(" ") or "nothing"
                # An answer repeats the command, then FA FA FA FA.
                if len(data) == 64 and data[:8] == report[:4] + b"\xfa" * 4:
                    self.say(f"  reply {name}: {last}")
                    return data
            except OSError as e:
                if e.errno in GONE:
                    raise Lost("The keyboard left the USB.") from None
                last = e.strerror or str(e)
            if self.interrupted:
                raise Problem("Interrupted.")
            if self.now() >= end:
                raise Problem(f"No valid answer to {name} within {ANSWER} seconds (last: {last}).")
            self.sleep(.05)

    def _ask(self):
        self._send("magic", MAGIC)
        self._pause(SETTLE)
        if self.interrupted:
            raise Problem("Interrupted.")
        d = self._answer("identity", IDENTIFY)
        self.identity = Identity(d[8], d[9], d[11], d[12] | d[13] << 8, d[14] | d[15] << 8)
        if self.identity[:2] != (32, 5):
            raise Problem("Another chip than expected, so it is asked nothing more.")
        d = self._answer("checksum", CHECKSUM)
        self.sum = d[8] | d[9] << 8

    def _go_home(self):
        """Sends "leave" and waits for the keyboard. Ctrl+C has no effect here."""
        lost = False
        try:
            self._send("leave", LEAVE)
        except Lost:
            lost = True
            self.say("        (the keyboard is not on the USB, so this did not arrive)")
        self.say(f"Waiting for the keyboard, up to {BACK} seconds. Please press nothing.")
        start = self.now()
        again, seen = False, None
        while self.now() < start + BACK:
            self.sleep(.25)
            passed = self.now() - start
            stock = [b for b in boards(STOCK_ID, **self.roots) if b.port == self.board.port]
            boot = [b for b in boards(BOOT_ID, **self.roots) if b.port == self.board.port]
            if stock and stock[0].number != self.board.number and expected(stock[0], self.board) and control_node(stock[0]):
                seen = seen if seen is not None else self.now()
                if self.now() - seen >= 2 and passed >= QUIET:
                    self.back = True
                    return
                continue
            seen = None
            if again or passed < QUIET:
                continue
            if boot and boot[0].nodes:  # it came back as a bootloader: same place on the USB, so it is ours
                again = True
                self.say(f"  It now shows up as {BOOT_ID}. Asking it to leave once more.")
                self.port.close()
                try:
                    self.port = self.port_type(boot[0].nodes[0])
                    self._send("leave", LEAVE)
                except Problem as e:
                    self.say(f"        ({e})")
            elif stock and stock[0].number == self.board.number and not lost and passed >= LEAVE_AGAIN:
                again = True
                try:
                    self._send("leave", LEAVE)
                except Lost:
                    pass
        if [b for b in boards(BOOT_ID, **self.roots) if b.port == self.board.port]:
            self._problem(f"The keyboard still waits in its bootloader ({BOOT_ID}).")
        elif any(b.port == self.board.port for b in boards(STOCK_ID, **self.roots)):
            self._problem("No restart of the keyboard was seen. It may be running or not: try whether it types.")
        else:
            self._problem("The keyboard did not come back.")


# ---------------------------------------------------------------- result
def judge(visit):
    """Lines to print, and whether to go on with the plan."""
    lines, stop = [], []

    def line(name, text, good, reason=""):
        lines.append(f"  {name:<15}{text:<14}{'as expected' if good else 'NOT AS EXPECTED'}")
        if not good:
            stop.append(reason)

    i = visit.identity
    known = KNOWN.get((visit.board.product, visit.board.version))
    if i:
        line("Chip", f"family {i.family}, type {i.type}", i[:2] == (32, 5), "the chip is another type")
        lines.append(f"  {'Chip revision':<15}{i.revision}")
        line("Code option", f"{i.option:04X}", i.option == 0xFFFF, "the code option is not FFFF")
        line("Security level", f"{i.security:04X}", i.security in (0x5A5A, 0xFFFF), "unknown security level")
    else:
        lines.append("  Chip           no answer")
        stop.append("the chip did not say who it is")
    if visit.sum is None:
        lines.append("  Checksum       not read")
        stop.append("the checksum was not read")
    elif visit.sum == 0:
        lines.append("  Checksum       0000          NOT AS EXPECTED: this is the sum of an empty memory")
        stop.append("the memory reads as empty")
    else:
        lines.append(f"  Checksum       {visit.sum:04X}          " + (
            "the same as the official image" if visit.sum == known else
            "nothing to compare it with, this firmware is not known" if known is None else
            f"differs from {known:04X}, which is normal: settings are stored in the same memory"))
    lines.append(f"  Keyboard       {'back on the USB' if visit.back else 'NOT SEEN COMING BACK'}")
    if not visit.back:
        stop.append("the keyboard was not seen coming back")
    if visit.interrupted:
        stop.append("the visit was interrupted")
    if visit.problems and not stop:
        stop.append("there was a problem, see above")
    return lines, stop


class Log:
    """Prints and writes to a file. During the visit neither may fail, so a closed terminal does not matter."""

    def __init__(self, folder="."):
        self.path = Path(folder).resolve() / datetime.now().strftime("dry-visit-%Y%m%d-%H%M%S.txt")
        self.file = open(self.path, "x", encoding="utf-8")

    def __call__(self, text):
        for write in (lambda: print(text, flush=True),
                      lambda: print(f"{datetime.now():%H:%M:%S} {text}", file=self.file, flush=True)):
            try:
                write()
            except (OSError, ValueError):
                pass

    def close(self):
        try:
            self.file.close()
        except OSError:
            pass


def show_plan(board, others):
    node = control_node(board)
    print(f'Keyboard: "{board.product}", {STOCK_ID}, version {board.version}, USB place {board.port}')
    print(f"Device:   {node.path}, interface {node.interface}")
    if not os.access(node.path, os.R_OK | os.W_OK):
        print("          NO PERMISSION to open it. Install the udev rule of F98 Control, then replug.")
    print("\n" + EXPLAIN + "\n\nWhat is sent, each as a feature report: number 0, then 64 bytes")
    for name, report, note in (
            ("magic", MAGIC, f"jump into the bootloader; then {SETTLE} second of silence"),
            ("identity", IDENTIFY, f"up to {ANSWER} seconds for the answer"),
            ("checksum", CHECKSUM, f"only if the chip is the right one; up to {ANSWER} seconds"),
            ("leave", LEAVE, f"always, also after errors; once more if nothing happens; up to {BACK} seconds")):
        print(f"  {name:<9} {report[:8].hex(' ')} + 56 x 00   {note}")
    print("\n" + RECOVERY)
    for other in others:
        print(f"\nWARNING: close this first: {other}")


def main(argv=None, ask=input, port_type=connect, now=time.monotonic, sleep=time.sleep, proc="/proc", folder=".", **roots):
    parser = argparse.ArgumentParser(description="Dry visit to the bootloader of an AULA F98 Pro V2. Writes nothing to it.")
    parser.add_argument("--plan", action="store_true", help="show everything, open and send nothing")
    args = parser.parse_args(argv)
    try:
        board = pick(**roots)
        others = other_programs(board, proc)
        show_plan(board, others)
        if args.plan:
            print("\nOnly the plan was shown. Nothing was opened or sent.")
            return 2
        try:
            typed = ask(f"\nType {WORD} and Enter to start, anything else to stop.\n"
                        "Best typed on the F98 itself: that shows it works now. > ")
        except (EOFError, KeyboardInterrupt):
            typed = ""
        if typed.strip().upper() != WORD:
            raise Problem("Stopped.")
        try:
            log = Log(folder)
        except OSError as e:
            raise Problem(f"Could not create the log file here ({e.strerror}).") from None
    except Problem as e:
        print(f"\n{e} Nothing was sent.")
        return 2

    log(f'Dry visit, "{board.product}", {STOCK_ID}, version {board.version}')
    for other in others:
        log(f"Was running: {other}")
    visit = Visit(board, log, port_type, now, sleep, **roots)
    try:
        visit.run()
    except Problem as e:
        log(f"{e} Nothing was sent.")
        log.close()
        return 2
    lines, stop = judge(visit)
    log("\nResult\n" + "\n".join(lines))
    if stop:
        log("\nVERDICT: STOP. Do not go on with the plan: " + "; ".join(stop) + ".")
    else:
        log("\nVERDICT: GO ON with step 3, if the keyboard types, and its knob and screen work, as before.\n"
            "Only you can check that. If they do not: STOP.")
    log("\n" + RECOVERY)
    log(f"\nLog: {log.path}")
    log.close()
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main())
