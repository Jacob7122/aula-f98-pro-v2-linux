"""USB driver for the AULA F98 Pro V2, through Linux hidraw. The protocol is described in docs/PROTOCOL.md.

Two limits hold whatever the rest of the app does. Every packet passes `Link`, which knows the few commands in
COMMANDS and nothing else, and screen pages are refused beyond the size where the keyboard would overwrite its
own graphics.
"""
from __future__ import annotations

import array
import errno
import fcntl
import os
import select
import struct
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from . import core
from .core import PAGE, Binding, Lighting, Macro, Profile, RGB, Settings

SCREEN_DELAY_MS = 2          # ms per unit of a frame delay. Likely: measured on an F108 Pro, and the V2 firmware agrees.
STORED_COLOR_ORDER = "RGB"
FN_LAYER_PROVEN = True       # zero means built-in, so writing it is safe: docs/STOCK-PROTOCOL.md 7 (emulated)
PAGE_SECONDS = 0.145         # measured average per screen page, for estimates
LIVE_FPS = 16
LIVE_BAD_FRAMES = 40         # one frame in 600 fails, and a write cut short elsewhere blocks frames for 2 s (32 of them)
SETTLE_SECONDS = 2.2         # after a failed step it waits 2.0 s for the missing data and refuses everything else
VID_PID, PRODUCT = "0003:00000C45:0000800A", "AULA-F98Pro V2"
FIRST = "AULA-F98Pro"         # the first F98 Pro: the same commands, but its Fn layer is not proven
MODELS = {PRODUCT: "F98 Pro V2", FIRST: "F98 Pro (first version)"}
CONFIG_USAGE, SCREEN_USAGE = b"\x06\x13\xff\x09\x01", b"\x06\x68\xff\x09\x61"

# Firmware 1.07 of the first F98 Pro gives the settings interface no IN endpoint. Linux then binds no HID driver to it,
# so there is no hidraw file, and the same feature reports go through the USB device file. Interface, HID, endpoint:
NO_INPUT = bytes.fromhex("090403000103000000" "092111010001221e00" "07050603400001")

BEGIN, APPLY, FINISH, ERASE_MACROS = 0x18, 0x02, 0xF0, 0x19
LIGHT, COLORS, LIVE, BASE, FN = 0x13, 0x23, 0x20, 0x11, 0x27
MACROS, SETTINGS, CLOCK, SCREEN = 0x15, 0x17, 0x28, 0x72
# command: (value of byte 2, fewest and most data packets that follow). There is no way to send anything else.
COMMANDS = {BEGIN: (0, 0, 0), APPLY: (0, 0, 0), FINISH: (0, 0, 0), ERASE_MACROS: (0, 0, 0),
            LIGHT: (0, 1, 1), COLORS: (0, 9, 9), LIVE: (0, 8, 8), BASE: (0, 9, 9), FN: (0, 9, 9),
            MACROS: (0, 7, core.MACRO_BYTES // 64), SETTINGS: (1, 1, 1), CLOCK: (0, 1, 1), SCREEN: (1, 16, core.MAX_PAGES)}

REPLUG = "Unplug the keyboard cable, plug it back in once, then send the picture again."
FN_BLOCKED = ("Changing Fn shortcuts is turned off, because it has not been tested on this keyboard and could erase the "
              "built-in ones for good.")
NO_SCREEN = "The keyboard's screen connection was not found. Unplug the keyboard cable, plug it back in, then try again."
UNPLUGGED = (errno.ENODEV, errno.ENXIO, errno.EBADF, errno.ESHUTDOWN)


BOOTLOADER = bytes.fromhex("AA42895AFF7162CC")   # the keyboard obeys this at the start of any packet, even inside data


class DeviceError(Exception):
    """`kind`: none (not there), noperm, busy, protocol (unexpected answer), io. The message is for the user."""
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


class Paths(NamedTuple):
    config: str
    screen: str
    config_dev: str  # "major:minor", to make sure the file that is opened is the one that was found
    screen_dev: str
    product: str = PRODUCT


def find(sysfs="/sys/class/hidraw", dev="/dev") -> Paths | None:
    """Looks in sysfs only; nothing is opened. A V2 goes before a first F98 Pro, whose screen interface may be missing ("")."""
    found, names = {}, {}
    for node in sorted(Path(sysfs).glob("hidraw*")):
        try:
            hid = (node / "device").resolve(strict=True)
            usb = hid.parent.parent
            if (f"HID_ID={VID_PID}" not in (hid / "uevent").read_text().upper().split()
                    or (name := (usb / "product").read_text().rstrip("\n")) not in MODELS):
                continue
            usage = (hid / "report_descriptor").read_bytes()[:5]
            if usage in (CONFIG_USAGE, SCREEN_USAGE):
                names[usb] = name
                found.setdefault(usb, {})[usage] = f"{dev}/{node.name}", (node / "dev").read_text().strip()
        except OSError:
            continue
    for usb, nodes in found.items():
        try:
            if CONFIG_USAGE not in nodes and names[usb] == FIRST and NO_INPUT in (usb / "descriptors").read_bytes():
                bus, number = (int((usb / name).read_text()) for name in ("busnum", "devnum"))
                nodes[CONFIG_USAGE] = f"{dev}/bus/usb/{bus:03}/{number:03}", (usb / "dev").read_text().strip()
        except (OSError, ValueError):
            continue
    for product in MODELS:
        for usb, nodes in found.items():
            if names[usb] == product and CONFIG_USAGE in nodes and (SCREEN_USAGE in nodes or product == FIRST):
                (config, config_dev), (screen, screen_dev) = nodes[CONFIG_USAGE], nodes.get(SCREEN_USAGE, ("", ""))
                return Paths(config, screen, config_dev, screen_dev, product)
    return None


SEEN = "Keyboards on USB: "
ISSUES = "https://github.com/Jacob7122/aula-f98-pro-v2-linux/issues"


def keyboards(sysfs="/sys/bus/usb/devices") -> list[str]:
    """Name and USB ID of everything on the USB that says it is a keyboard, for messages. Nothing is opened."""
    seen = []
    for usb in sorted(Path(sysfs).glob("*")):
        try:
            if not any((i / "bInterfaceClass").read_text().strip() == "03" and (i / "bInterfaceProtocol").read_text().strip() == "01"
                       for i in usb.glob(f"{usb.name}:*")):
                continue
            usb_id = f"{(usb / 'idVendor').read_text().strip()}:{(usb / 'idProduct').read_text().strip()}"
            name = (usb / "product").read_text() if (usb / "product").exists() else ""
        except OSError:
            continue
        seen.append(f"{''.join(c for c in name if c.isprintable()).strip()[:40] or 'no name'} ({usb_id})")
    return seen


def why_missing(sysfs="/sys/bus/usb/devices") -> DeviceError:
    """Why find() found nothing, as far as the USB names tell. Nothing is opened."""
    others, boot, right = [], False, ""
    for usb in sorted(Path(sysfs).glob("*")):
        try:
            usb_id = (usb / "idVendor").read_text().strip(), (usb / "idProduct").read_text().strip()
            if usb_id == ("0c45", "7140"):
                boot = True
            if usb_id != ("0c45", "800a"):
                continue
            name = (usb / "product").read_text().rstrip("\n") if (usb / "product").exists() else ""
        except OSError:
            continue
        if name in MODELS:
            right = name
        else:
            others.append("".join(c for c in name if c.isprintable())[:40] or "no name")
    if right:
        return DeviceError("partial", f"The {right} is plugged in, but Linux has not set up its settings interfaces. "
                           "Unplug it, wait a few seconds and plug it in again, without a USB hub.")
    if others:
        return DeviceError("model", f'Found a keyboard that calls itself "{others[0]}". This app only supports the '
                           f'"{PRODUCT}" and the first "{FIRST}" so far, so it leaves this one alone. Please report the name at {ISSUES}')
    if boot:
        return DeviceError("boot", "A keyboard is waiting in its update mode (0c45:7140), probably after a firmware "
                           "update that broke off. See firmware/INSTALL.md, \"If something goes wrong\".")
    seen = keyboards(sysfs)
    return DeviceError("none", "No F98 Pro found. Connect it with a USB cable that also carries data and set its switch to wired "
                       "mode. The 2.4 GHz receiver and Bluetooth do not work with this app. " + SEEN
                       + (", ".join(seen[:6]) + f". If one of these is your F98 Pro, please report this line at {ISSUES}"
                          if seen else "none. So the computer does not see it at all: try another cable or USB port."))


# ---------------------------------------------------------------- transport
class Link:
    """Checks every packet, then hands it to the subclass. Packets here have 64 bytes, pages 4096."""
    trace = None  # function(what, bytes), for diagnosis
    _packets = _pages = 0  # data still expected by the last command

    def restart(self):
        self._packets = self._pages = 0

    def send(self, packet: bytes):
        if len(packet) != 64:
            raise ValueError("A packet must have 64 bytes.")
        if packet.startswith(BOOTLOADER):
            raise ValueError("Refusing to send data that would start the keyboard's bootloader.")
        if self._packets:
            self._packets -= 1
        else:
            arg, low, high = COMMANDS.get(packet[1], (None, 0, 0))
            count = packet[8] | packet[9] << 8
            if (packet[0] != 4 or arg != packet[2] or not low <= count <= high or self._pages
                    or any(packet[3:8]) or any(packet[10:])):
                raise ValueError(f"Refusing to send the unknown command {packet[:10].hex(' ')}")
            self._packets, self._pages = (0, count) if packet[1] == SCREEN else (count, 0)
        self._note("send", b"\0" + packet)
        self._set(b"\0" + packet)

    def send_page(self, page: bytes):
        if len(page) != PAGE or not self._pages:
            raise ValueError("Refusing to send a screen page that was not announced.")
        self._pages -= 1
        self._note("page", b"\0" + page)
        # The leading 0 is the report number. Without it Linux drops the first byte of a page that starts with 0.
        if self._write(b"\0" + page) != PAGE + 1:
            raise OSError(errno.EIO, "the page was not written completely")

    def reply(self) -> bytes:
        data = self._get()
        self._note("reply", data)
        return data

    def page_reply(self, timeout: float) -> bytes | None:
        data = self._input(timeout)
        self._note("input", data or b"")
        return data

    def _note(self, what, data):
        if self.trace:
            try:
                self.trace(what, data)
            except Exception:  # a closed pipe or terminal must not break off a transfer
                self.trace = None

    @contextmanager
    def exclusive(self):
        """Keeps other programs out for one transaction."""
        yield

    def present(self) -> bool: return True
    def identity(self): return id(self)
    def open_screen(self): pass
    def close_screen(self): pass
    def close(self): pass
    def now(self) -> float: return time.monotonic()
    def sleep(self, seconds: float): time.sleep(seconds)


def _open(path, dev):
    try:
        fd = os.open(path, os.O_RDWR | os.O_CLOEXEC | os.O_NONBLOCK)
    except PermissionError as e:
        raise DeviceError("noperm", f"No permission to open {path}. Install the udev rule, "
                          "then replug the keyboard.") from e
    except OSError as e:
        raise DeviceError("none", "The keyboard was unplugged.") from e
    number = os.fstat(fd).st_rdev
    if f"{os.major(number)}:{os.minor(number)}" != dev:
        os.close(fd)
        raise DeviceError("none", "The keyboard was replugged. Try again.")
    return fd


class HidrawLink(Link):
    SFEATURE, GFEATURE = 0xC0414806, 0xC0414807  # HIDIOC[SG]FEATURE(65)
    CTRL = "@BBHHHIP"  # struct usbdevfs_ctrltransfer
    CONTROL = 3 << 30 | struct.calcsize(CTRL) << 16 | ord("U") << 8
    CLAIM, RELEASE = 0x8004550F, 0x80045510  # USBDEVFS_CLAIMINTERFACE, USBDEVFS_RELEASEINTERFACE
    INTERFACE = 3

    def __init__(self, paths: Paths | None = None):
        if fake_wanted():
            raise DeviceError("none", "F98_FAKE is set, so the real keyboard is off limits.")
        self.paths = paths or find()
        if not self.paths:
            raise why_missing()
        self.product = self.paths.product
        self.screen = None
        self.usb = "/bus/usb/" in self.paths.config
        self.fd = _open(self.paths.config, self.paths.config_dev)
        self._inode = os.fstat(self.fd).st_ino

    def identity(self):
        return self.paths.config_dev, self._inode

    def present(self):
        try:  # a replugged keyboard gets a new file, possibly under the old name
            return self.fd is not None and os.stat(self.paths.config).st_ino == self._inode
        except OSError:
            return False

    @contextmanager
    def exclusive(self):
        if self.fd is None:
            raise DeviceError("none", "The keyboard is disconnected.")
        end = time.monotonic() + 2
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    raise DeviceError("busy", "Another program is using the keyboard. "
                                      "Try again when it is done.") from None
                time.sleep(.02)
        try:
            if not self.usb:
                yield
                return
            number = struct.pack("I", self.INTERFACE)
            try:
                fcntl.ioctl(self.fd, self.CLAIM, number)
            except OSError as e:
                if e.errno != errno.EBUSY:
                    raise
                raise DeviceError("busy", "Another program is using the keyboard. Try again when it is done.") from None
            try:
                yield
            finally:
                try:
                    fcntl.ioctl(self.fd, self.RELEASE, number)
                except OSError:  # unplugged; must not hide the first error
                    pass
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def _control(self, kind, request, data):
        """One HID class request for feature report 0 of the settings interface. -> bytes moved"""
        where, _ = data.buffer_info()
        return fcntl.ioctl(self.fd, self.CONTROL, bytearray(struct.pack(
            self.CTRL, kind, request, 0x0300, self.INTERFACE, 64, 5000, where)))

    def _set(self, report):
        if self.usb:
            if self._control(0x21, 9, array.array("B", report[1:])) != 64:
                raise OSError(errno.EIO, "the packet was not sent completely")
            return
        if fcntl.ioctl(self.fd, self.SFEATURE, bytearray(report)) != len(report):
            raise OSError(errno.EIO, "the packet was not sent completely")

    def _get(self):
        if self.usb:
            data = array.array("B", bytes(64))
            if self._control(0xA1, 1, data) != 64:
                raise OSError(errno.EIO, "the reply was too short")
            return data.tobytes()
        buf = bytearray(65)
        if fcntl.ioctl(self.fd, self.GFEATURE, buf) != 65:
            raise OSError(errno.EIO, "the reply was too short")
        return bytes(buf[1:])

    def open_screen(self):
        if not self.paths.screen:
            raise DeviceError("io", NO_SCREEN)
        self.screen = _open(self.paths.screen, self.paths.screen_dev)
        for _ in range(64):  # forget old reports
            if self._input(0) is None:
                break

    def close_screen(self):
        if self.screen is not None:
            os.close(self.screen)
            self.screen = None

    def _write(self, report):
        return os.write(self.screen, report)  # never an ioctl here: that crashes the keyboard

    def _input(self, timeout):
        return os.read(self.screen, 64) if select.select([self.screen], [], [], timeout)[0] else None

    def close(self):
        self.close_screen()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


# ---------------------------------------------------------------- keyboard
class Keyboard:
    """Blocking and thread-safe. After an unplug, `present()` is False: close this one and make a new one."""
    _stuck = set()  # keyboards left waiting for screen pages; replugging gives them a new identity

    def __init__(self, link: Link | None = None):
        self.link = link or HidrawLink()
        self.lock = threading.RLock()
        self._bad_frames, self._next_frame, self._settled = 0, 0.0, 0.0
        self.product = getattr(self.link, "product", PRODUCT)
        self.name = MODELS[self.product]

    @property
    def fn_open(self) -> bool:
        return FN_LAYER_PROVEN and self.product == PRODUCT

    def present(self) -> bool:
        return self.link.present()

    def close(self):
        """Waits for a transfer that is still running."""
        with self.lock:
            self.link.close()

    # ---- building blocks
    @contextmanager
    def _transaction(self):
        with self.lock:
            try:
                with self.link.exclusive():
                    if self.link.identity() in self._stuck:
                        raise DeviceError("protocol", "The keyboard is still waiting for an unfinished picture. "
                                          + REPLUG)
                    # Without this pause, the next command could complete and store a half-sent table.
                    self.link.sleep(max(0, self._settled - self.link.now()))
                    self.link.restart()
                    try:
                        yield
                    except (DeviceError, OSError):
                        self._settled = self.link.now() + SETTLE_SECONDS
                        raise
            except OSError as e:
                if e.errno in UNPLUGGED or not self.present():
                    raise DeviceError("none", "The keyboard was unplugged.") from e
                raise DeviceError("io", f"Could not talk to the keyboard ({e.strerror or e}).") from e

    def _read(self, good, timeout):
        """Polls until good(reply). A reply marked FF is a refusal and does not change by reading again."""
        end, last = self.link.now() + timeout, None
        while True:
            try:
                last = self.link.reply()
                if good(last):
                    return last
                if last[0] == 4 and last[3] == 0xFF:
                    break
            except OSError as e:
                if e.errno not in (errno.EAGAIN, errno.EBUSY):
                    raise
            if self.link.now() >= end:
                break
            self.link.sleep(.01)
        got = last[:8].hex(" ") if last else "none"
        raise DeviceError("protocol", "The keyboard did not confirm a step, so the rest was not sent. Wait a few "
                          f"seconds and try again. If it keeps happening, replug the keyboard. (Reply: {got})")

    def _command(self, op, count=0, write=.035, read=.035, timeout=1.0) -> bytes:
        packet = bytearray(64)
        packet[:10] = bytes((4, op, COMMANDS[op][0], 0, 0, 0, 0, 0, count & 255, count >> 8))
        self.link.send(bytes(packet))
        self.link.sleep(write)
        ack = self._read(lambda r: r[0] == 4 and r[1] == op and r[3] == 1, timeout)
        self.link.sleep(read)
        return ack

    def _data(self, data, write=.035, read=.035, timeout=1.0, echo=False):
        """`echo`: insist that the keyboard repeats the last packet, as it is known to do for this command."""
        for i in range(0, len(data), 64):
            self.link.send(data[i:i + 64])
            self.link.sleep(write)
        self._read(lambda r: not echo or r == data[-64:], timeout)
        self.link.sleep(read)

    def _store(self, op, data, begin=BEGIN, finish=True, echo=False, pause=0, checksum=True, **delays):
        """One stored write. The keyboard answers the commit with the sum of the data it received. If that is wrong
        the whole transaction is sent once more; a missing answer is never followed by a second try."""
        if any(data.startswith(BOOTLOADER, i) for i in range(0, len(data), 64)):    # before anything is begun
            raise ValueError("Refusing to send data that would start the keyboard's bootloader.")
        for attempt in range(2):
            try:
                with self._transaction():
                    if attempt:
                        self.link.sleep(SETTLE_SECONDS)
                    self._command(begin, **delays)
                    self._command(op, len(data) // 64, **delays)
                    self.link.sleep(pause)
                    self._data(data, echo=echo, **delays)
                    self.link.sleep(pause)
                    ack = self._command(APPLY, **delays)
                    if finish:
                        self._command(FINISH, **delays)
            except DeviceError as e:
                if attempt:
                    raise DeviceError(e.kind, f"{e} The first try arrived damaged, so what the keyboard has stored is "
                                              "probably wrong until you send the change again.") from e
                raise
            if not checksum or ack[4] | ack[5] << 8 == sum(data) & 0xFFFF:
                return
        raise DeviceError("protocol", "The keyboard received the data damaged twice, so what it stored is probably "
                          "wrong. Replug it and send the change again.")

    # ---- features
    def ping(self):
        """Checks that the keyboard answers. Changes nothing."""
        with self._transaction():
            self._command(BEGIN)        # no FINISH: that rewrites a flash page

    def set_lighting(self, lighting: Lighting):
        self._store(LIGHT, core.encode_lighting(lighting), echo=True, write=.05, read=.04)

    def set_colors(self, colors: dict[int, RGB], brightness=5):
        mode, table = core.encode_custom_mode(brightness), core.encode_colors(colors, STORED_COLOR_ORDER)
        with self.lock:
            self._store(LIGHT, mode, echo=True, write=.05, read=.04)
            self._store(COLORS, table)

    def live_frame(self, colors: dict[int, RGB]) -> bool:
        """Shows one frame, waiting as needed to stay under LIVE_FPS. -> False if the keyboard dropped it."""
        data, fast = core.encode_live(colors), {"write": .003, "read": 0, "timeout": .1}
        with self.lock:
            now = self.link.now()
            self.link.sleep(max(0, self._next_frame - now))
            self._next_frame = max(now, self._next_frame) + 1 / LIVE_FPS
            with self._transaction():
                started = False
                try:
                    self._command(LIVE, 8, **{**fast, "read": .0025})     # it needs a moment to get ready
                    started = True
                    self._data(data, **fast)
                    self._command(APPLY, **fast)
                    self._bad_frames = 0
                    return True
                except DeviceError:
                    # If the frame was refused at the start, the keyboard may be holding a stored table that another
                    # program left half sent, and a commit would store it. So wait until it gives up on that.
                    if started:
                        self._end_live_frame()
                    self._bad_frames += 1
                    if self._bad_frames >= LIVE_BAD_FRAMES:
                        self._bad_frames = 0
                        raise
                    return False

    def _end_live_frame(self):
        """A second commit ends a frame that lost a packet; otherwise the keyboard refuses frames for 2 s.
        Only for live frames: after a stored write it could store incomplete data."""
        self.link.restart()
        self.link.send(bytes((4, APPLY)) + bytes(62))
        self.link.sleep(.003)
        try:
            self.link.reply()
        except OSError as e:
            if e.errno not in (errno.EAGAIN, errno.EBUSY):
                raise

    def set_layer(self, layer: str, bindings: dict[int, Binding]):
        """Replaces the whole layer, "base" or "fn". Keys that are not named become default."""
        if layer not in ("base", "fn"):
            raise ValueError(f"Unknown layer {layer!r}")
        if layer == "fn" and not self.fn_open:
            raise DeviceError("protocol", FN_BLOCKED)
        self._store(BASE if layer == "base" else FN, core.encode_layer(bindings, explicit=layer == "base"))

    def set_macros(self, macros: list[Macro]):
        """Replaces all macros."""
        self._store(MACROS, core.encode_macros(macros), begin=ERASE_MACROS, finish=False, pause=.03)

    def set_settings(self, settings: Settings):
        self._store(SETTINGS, core.encode_settings(settings))     # FINISH makes the Win lock survive a restart

    def set_clock(self, when: datetime):
        self._store(CLOCK, core.encode_clock(when), finish=False, echo=True, checksum=False, write=.036, read=.036)

    def apply_profile(self, profile: Profile, parts=("macros", "base", "fn", "settings", "lighting"), done=None):
        """Sends the parts in a safe order: macros go before the keys that use them. `done(part)` runs after each.
        Where the Fn layer is not open, an empty Fn layer is skipped and any other is refused before anything is sent."""
        profile.check()
        if "fn" in parts and not self.fn_open:
            if any(b != core.DEFAULT for b in profile.fn.values()):
                raise DeviceError("protocol", FN_BLOCKED)
            parts = [part for part in parts if part != "fn"]
        if {"base", "fn"} & set(parts) and profile.missing_macros():
            names = ", ".join(core.KEY[i].label for i in profile.missing_macros())
            raise ValueError(f"These keys play a macro that does not exist: {names}")
        send = {"macros": lambda: self.set_macros(profile.macros),
                "base": lambda: self.set_layer("base", profile.base),
                "fn": lambda: self.set_layer("fn", profile.fn),
                "settings": lambda: self.set_settings(profile.settings),
                "lighting": lambda: (self.set_colors(profile.per_key, profile.lighting.brightness)
                                     if profile.per_key_on else self.set_lighting(profile.lighting))}
        with self.lock:
            for part in send:
                if part in parts:
                    send[part]()
                    if done:
                        done(part)

    def upload_screen(self, frames: list[bytes], delays: list[int], progress=None):
        """Cannot be cancelled: a keyboard that misses pages stops responding until it is replugged."""
        data = core.encode_screen(frames, delays)
        with self._transaction():
            self.link.open_screen()
            try:
                self._command(BEGIN)
                self.link.sleep(.2)
                pages = core.check_screen(data)
                try:
                    self._send_screen(data, pages, progress)
                except BaseException as e:
                    self._stuck.add(self.link.identity())
                    if not isinstance(e, (OSError, DeviceError)):
                        raise
                    kind = e.kind if isinstance(e, DeviceError) else "io" if self.present() else "none"
                    raise DeviceError(kind, "The picture was not sent completely. " + REPLUG) from e
            finally:
                self.link.close_screen()

    def _send_screen(self, data, pages, progress):
        self._command(SCREEN, pages)
        self.link.sleep(.05)
        for n in range(pages):
            self.link.send_page(data[n * PAGE:(n + 1) * PAGE])
            self.link.page_reply(1.0)  # takes about 0.15 s; if none comes, the full second is pause enough
            if progress:
                try:
                    progress(n + 1, pages)
                except Exception:  # a display problem must not break off the upload
                    progress = None
        self.link.sleep(.1)
        self._command(APPLY)


def upload_seconds(frames: int) -> float:
    return core.screen_pages(frames) * PAGE_SECONDS


# ---------------------------------------------------------------- simulation
def fake_wanted() -> bool:
    return os.environ.get("F98_FAKE", "0") not in ("", "0")


class FakeLink(Link):
    """Behaves like the keyboard's side of the cable, on a clock of its own unless `realtime`.

    `memory` maps a command to the last data committed with it. To provoke faults, set:
    bad_acks {n: reply byte 3, or None for no answer} counting commands from 0, bad_sums (commits that report a wrong
    checksum), lost (numbers of data packets that vanish, from 0), slow (polls answered with "busy"), unplug_after
    (writes, pages included), short_page and silent_pages (page numbers from 0).

    Like the real one, it takes whatever comes next for missing data, then refuses everything but a commit, and gives
    up on the unfinished command 2 s after its last packet. Only for a screen upload it waits forever.
    """
    def __init__(self, realtime=False):
        self.realtime, self.clock = realtime, 0.0
        self.memory: dict[int, bytes] = {}
        self.commands: list[int] = []
        self.packets: list[bytes] = []
        self.bad_acks, self.bad_sums, self.slow = {}, 0, 0
        self.short_page, self.silent_pages, self.lost, self._sent = None, set(), set(), 0
        self.replug()

    def replug(self):
        self.plugged, self.closed, self.unplug_after = True, False, None
        self._id = object()
        self._answer, self._waiting, self._busy = bytes(64), None, 0
        self._session = self._op = None
        self._page, self._want, self._got, self._patience = 0, 0, bytearray(), 0.0

    def identity(self): return self._id
    def present(self): return self.plugged and not self.closed
    def close(self): self.closed = True
    def now(self): return time.monotonic() if self.realtime else self.clock

    def sleep(self, seconds):
        self.clock += seconds
        if self.realtime:
            time.sleep(seconds)

    def _check(self):
        if not self.present():
            raise OSError(errno.ENODEV, "No such device")

    def _count_write(self):
        if self.unplug_after is not None:
            self.unplug_after -= 1
            self.plugged = self.unplug_after >= 0
        self._check()

    def _set(self, report):
        self._count_write()
        packet, self._busy = report[1:], self.slow
        self.packets.append(packet)
        if self._op != SCREEN and self.now() > self._patience:
            self._op = None
        if self._op and len(self._got) < self._want:  # data packets are repeated back
            self._sent, self._patience = self._sent + 1, self.now() + 2
            if self._sent - 1 not in self.lost:
                self._got += packet
                self._answer = packet
            return
        number, op = len(self.commands), packet[1]
        self.commands.append(op)
        refused = self.bad_acks.get(number) == 0xFF
        ok, total = (False, 0) if refused else self._run(op, packet[8] | packet[9] << 8)
        status = self.bad_acks.get(number, 1 if ok else 0xFF)
        self._answer = None if status is None else (
            bytes((4, op, packet[2], status, total & 255, total >> 8 & 255)) + bytes(2) + packet[8:])

    def _run(self, op, count):
        """-> (accepted, checksum)"""
        if self._op and op != APPLY:
            return False, 0
        if op in (BEGIN, ERASE_MACROS):
            self._session, self._op = op, None
            if op == ERASE_MACROS:
                self.memory.pop(MACROS, None)
        elif op == FINISH:
            ok, self._session = self._session == BEGIN and not self._op, None
            return ok, 0
        elif op == APPLY:
            if not self._op or len(self._got) != self._want:
                return False, 0
            done, self._op = self._op, None
            self.memory[done] = bytes(self._got)
            if done in (LIVE, CLOCK, SCREEN):
                return True, 0
            self.bad_sums, wrong = max(0, self.bad_sums - 1), self.bad_sums > 0
            return True, sum(self._got) + wrong
        else:
            if op != LIVE and self._session != (ERASE_MACROS if op == MACROS else BEGIN):
                return False, 0
            self._op, self._want, self._got = op, count * (PAGE if op == SCREEN else 64), bytearray()
            self._page, self._patience = 0, self.now() + 2
        return True, 0

    def _get(self):
        self._check()
        if self._busy or self._answer is None:
            self._busy = max(0, self._busy - 1)
            raise OSError(errno.EAGAIN, "Resource temporarily unavailable")
        return self._answer

    def _write(self, report):
        self._count_write()
        n, self._page = self._page, self._page + 1
        if n == self.short_page:
            return len(report) - 1
        self._got += report[1:]
        self._waiting = None if n in self.silent_pages else b"\x01\x5a\x02" + bytes(61)
        return len(report)

    def _input(self, timeout):
        self._check()
        answer, self._waiting = self._waiting, None
        self.sleep(PAGE_SECONDS if answer else timeout)
        return answer


class FakeKeyboard(Keyboard):
    """The real driver code talking to a simulated keyboard. See FakeLink for state and faults."""
    def __init__(self, realtime=False):
        super().__init__(FakeLink(realtime))


def connect() -> Keyboard:
    """The keyboard, or the simulated one if F98_FAKE=1. Raises DeviceError."""
    return FakeKeyboard(realtime=True) if fake_wanted() else Keyboard()
