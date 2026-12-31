"""USB link to a keyboard that runs F98 OS, the open firmware in firmware/. Not for the stock firmware: that is
device.py. The reports are described in firmware/link/PROTOCOL.md, the picture format in firmware/slots/f98a.h.

The two can not be mixed up. Nothing is sent before the USB ID and the report descriptor are those of F98 OS, and
nothing but the question who is there before the right answer to it. The stock driver looks for another USB ID.
"""
from __future__ import annotations

import errno
import fcntl
import os
import random
import select
import struct
import time
import zlib
from bisect import bisect_right
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import numpy as np

from . import device
from .device import UNPLUGGED, DeviceError

HID_ID, USAGE = "0003:0000FEED:0000F982", b"\x06\x60\xff\x09\x61"
SIZE, MAGIC, REPLY, MAJOR, BLOCK = 32, 0x98, 0x80, 1, 24
IDENTIFY, STATUS, TIME, GET, SET, LIST, BEGIN, WRITE, FINISH, ABORT, ERASE = range(1, 12)
(OK, BUSY, BAD_VALUE, FULL, FLASH, BAD_CLIP, GONE, STRANGER, UNKNOWN, MISSING, BAD_SUM, NO_SLOTS) = range(12)
MESSAGES = {
    BUSY: "The keyboard is busy with another picture. Try again in a moment.",
    BAD_VALUE: "The keyboard refused a value.",
    FULL: "There is not enough free space in one piece. Empty a slot first. The slot was not changed.",
    FLASH: "The keyboard's memory chip reported a fault. The slot was not changed.",
    BAD_CLIP: "The keyboard found the picture damaged or made for another screen. The slot was not changed.",
    GONE: "The keyboard gave up on the picture. The slot was not changed.",
    STRANGER: "The keyboard has restarted.",
    UNKNOWN: "This version of F98 OS does not know that command.",
    BAD_SUM: "The picture arrived damaged. The slot was not changed.",
    NO_SLOTS: "This keyboard has no memory for pictures set up.",
}
SETTINGS = ("effect", "brightness", "speed", "color", "direction", "sleep", "os", "slot", "theme", "screen", "clock",
            "pong")  # in the order of the firmware; pong can only be read
CONNECTIONS = ("USB", "2.4 GHz", "Bluetooth 1", "Bluetooth 2", "Bluetooth 3")
ANSWER_SECONDS, TRIES = .15, 12
RETRY_SECONDS = .06         # nothing heard during an upload: ask. Erasing keeps the keyboard quiet for about 0.05 s
SILENT_SECONDS, STALLED_SECONDS = 2.5, 12.0
REPLUGGED = "The slot still holds what it held before. Send the picture again."


def seal(report: bytes) -> bytes:
    """Pads to 30 bytes and adds the checksum."""
    report = report.ljust(SIZE - 2, b"\0")
    return report + struct.pack("<H", zlib.crc32(report) & 0xFFFF)


def intact(report: bytes | None) -> bool:
    return bool(report) and len(report) == SIZE and report[0] == MAGIC and seal(report[:-2]) == report


# ---------------------------------------------------------------- transport
def find(sysfs="/sys/class/hidraw", dev="/dev") -> tuple[str, str] | None:
    """-> (path, "major:minor"). Looks in sysfs only; nothing is opened."""
    for node in sorted(Path(sysfs).glob("hidraw*")):
        try:
            hid = node / "device"
            if (f"HID_ID={HID_ID}" in (hid / "uevent").read_text().upper().split()
                    and (hid / "report_descriptor").read_bytes()[:5] == USAGE):
                return f"{dev}/{node.name}", (node / "dev").read_text().strip()
        except OSError:
            continue
    return None


class Link:
    """Carries reports of 32 bytes. `receive` returns None if none comes in time."""
    trace = None  # function(what, bytes), for diagnosis

    def send(self, report: bytes): raise NotImplementedError
    def receive(self, timeout: float) -> bytes | None: raise NotImplementedError
    def close(self): pass
    def now(self) -> float: return time.monotonic()
    def sleep(self, seconds: float): time.sleep(seconds)


class HidrawLink(Link):
    def __init__(self, path: tuple[str, str] | None = None):
        if device.fake_wanted():
            raise DeviceError("none", "F98_FAKE is set, so the real keyboard is off limits.")
        path = path or find()
        if not path:
            raise DeviceError("none", "No keyboard with F98 OS found. Connect it with the USB cable. "
                                      "(A keyboard with the stock firmware needs the commands without \"os\".)")
        self.fd = device._open(*path)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.close()
            raise DeviceError("busy", "Another program is using the keyboard. Try again when it is done.") from None
        for _ in range(256):  # forget old reports
            if self.receive(0) is None:
                break

    def send(self, report):
        if os.write(self.fd, b"\0" + report) != SIZE + 1:  # the 0 is the report number
            raise OSError(errno.EIO, "the report was not sent completely")

    def receive(self, timeout):
        return os.read(self.fd, 64) if select.select([self.fd], [], [], max(0, timeout))[0] else None

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class DryLink(Link):
    """No keyboard: says yes to everything. For --dry-run and F98_FAKE."""
    def __init__(self, width=240, height=135):
        self.size, self.answers = (width, height), []
        self.values, self.clips = [0] * len(SETTINGS), [0] * 8
        self.time, self.session, self.total = bytes(7), 0, 0

    def receive(self, timeout):
        return self.answers.pop(0) if self.answers else None

    def send(self, report):
        op, tag, body, status, out = report[1], report[2], report[3:30], OK, b""
        if op == IDENTIFY:
            out = struct.pack("<6s4sBBHHBBB7s", b"F98 OS", body[4:8], MAJOR, 0, *self.size, 8, len(SETTINGS), BLOCK,
                              b"dry run")
        elif op == STATUS:
            out = bytes((0, OK, self.session, 0)) + self.time[:4] + b"\0" + self.time[4:] + bytes((any(self.time), 255))
        elif op == TIME:
            self.time = body[:7]
        elif op == GET:
            out = bytes((len(SETTINGS), body[0])) + b"".join(bytes((v, 9)) for v in self.values[body[0]:][:12])
        elif op == SET:
            self.values[body[0]] = body[1]
        elif op == LIST:
            out = bytes((8, body[0])) + (struct.pack("<I", 1 << 22) if not body[0] else
                                         b"".join(struct.pack("<I", n) for n in self.clips[body[0] - 1:][:6]))
        elif op == BEGIN:
            self.session, slot, size, _ = struct.unpack_from("<BBII", body)
            self.total = -(-size // BLOCK)
            self.clips[slot - 1] = size
            out = bytes((self.session,)) + bytes(3) + self.total.to_bytes(3, "little")
        elif op == WRITE:
            done = int.from_bytes(body[:3], "little") + 1
            if done < self.total:
                return
            status, out = OK, done.to_bytes(3, "little") * 2
        elif op == ERASE:
            self.session, self.clips[body[1] - 1] = body[0], 0
        self.answers.append(seal(bytes((MAGIC, op | REPLY, tag, status)) + out))


# ---------------------------------------------------------------- keyboard
class Identity(NamedTuple):
    version: str
    protocol: tuple[int, int]
    width: int
    height: int
    slots: int


class Status(NamedTuple):
    job: int                # 0 idle, 1 receiving a picture, 2 checking or erasing
    result: int             # of the last job
    session: int
    time: datetime | None   # None until a computer has set it
    battery: int | None     # percent
    charging: bool
    connection: str


class Keyboard:
    """Blocking, for one thread. After an error of the kind "none", close it and make a new one."""

    def __init__(self, link: Link | None = None):
        self.link = link or HidrawLink()
        self._tag = random.randrange(256)
        try:
            self.identity = self._identify()
        except BaseException:
            self.close()
            raise

    def close(self):
        self.link.close()

    def __enter__(self): return self
    def __exit__(self, *_): self.close()

    # ---- building blocks
    def _send(self, report: bytes):
        report = seal(report)
        if self.link.trace:
            self.link.trace("send", report)
        try:
            self.link.send(report)
        except OSError as e:
            raise self._broken(e) from e

    def _receive(self, timeout: float) -> bytes | None:
        """A report of this protocol, or None if the time is over or something else came."""
        try:
            report = self.link.receive(timeout)
        except OSError as e:
            raise self._broken(e) from e
        if report and self.link.trace:
            self.link.trace("reply", report)
        return report if intact(report) else None

    @staticmethod
    def _broken(e: OSError) -> DeviceError:
        if e.errno in UNPLUGGED or e.errno == errno.EIO:
            return DeviceError("none", "The keyboard was unplugged.")
        return DeviceError("io", f"Could not talk to the keyboard ({e.strerror or e}).")

    def _ask(self, op: int, body: bytes = b"", good=(OK,), tries=TRIES) -> tuple[int, bytes]:
        """-> (status, answer). A lost request or answer is repeated with the same number, so that the keyboard
        does the work only once."""
        self._tag = self._tag + 1 & 255
        for _ in range(tries):
            self._send(bytes((MAGIC, op, self._tag)) + body)
            end = self.link.now() + ANSWER_SECONDS
            while (left := end - self.link.now()) > 0:
                r = self._receive(left)
                if r and r[1] == op | REPLY and r[2] == self._tag:
                    if r[3] not in good:
                        raise DeviceError("protocol", MESSAGES.get(r[3], f"The keyboard reported fault {r[3]}."))
                    return r[3], r[4:30]
        raise DeviceError("protocol", "The keyboard does not answer.")

    def _identify(self) -> Identity:
        nonce = os.urandom(4)
        try:
            _, r = self._ask(IDENTIFY, b"F98?" + nonce, tries=6)
        except DeviceError as e:
            if e.kind != "protocol":
                raise
            raise DeviceError("protocol", "This keyboard did not identify itself as F98 OS, so nothing else was "
                                          "sent.") from e
        if r[:10] != b"F98 OS" + nonce:
            raise DeviceError("protocol", "This keyboard does not run F98 OS, so nothing else was sent.")
        major, minor, w, h, slots, _, block = struct.unpack_from("<BBHHBBB", r, 10)
        if major != MAJOR or block != BLOCK:
            raise DeviceError("protocol", f"This keyboard's F98 OS speaks version {major} of the link, this app version "
                                          f"{MAJOR}. Update the older one.")
        return Identity(r[19:26].rstrip(b"\0").decode("ascii", "replace"), (major, minor), w, h, slots)

    # ---- features
    def status(self) -> Status:
        _, r = self._ask(STATUS)
        try:
            when = datetime(r[4] | r[5] << 8, r[6], r[7], r[9], r[10], r[11]) if r[12] & 1 else None
        except ValueError:
            when = None
        return Status(r[0], r[1], r[2], when, r[13] if r[13] <= 100 else None, bool(r[12] & 2),
                      CONNECTIONS[r[14]] if r[14] < len(CONNECTIONS) else "unknown")

    def set_time(self, when: datetime):
        self._ask(TIME, struct.pack("<HBBBBB", when.year, when.month, when.day, when.hour, when.minute, when.second))

    def settings(self) -> dict[str, tuple[int, int]]:
        """-> {name: (value, how many values there are)}. Values count from 0."""
        out, total = {}, 1
        while len(out) < total:
            _, r = self._ask(GET, bytes((len(out),)))
            total = r[0]
            for i in range(min(12, total - len(out))):
                n = len(out)
                out[SETTINGS[n] if n < len(SETTINGS) else f"setting-{n}"] = r[2 + 2 * i], r[3 + 2 * i]
        return out

    def set_setting(self, name: str, value: int):
        if name not in SETTINGS[:-1]:
            raise ValueError(f"No setting {name!r}. There are: {', '.join(SETTINGS[:-1])}.")
        count = self.settings()[name][1]
        if not 0 <= value < count:
            raise ValueError(f"The value of {name} goes from 0 to {count - 1}.")
        self._ask(SET, bytes((SETTINGS.index(name), value)))

    def slots(self) -> list[int]:
        """The size of the picture in each slot in bytes, 0 if empty."""
        sizes = []
        while len(sizes) < self.identity.slots:
            _, r = self._ask(LIST, bytes((len(sizes) + 1,)))
            sizes += struct.unpack_from("<6I", r, 2)
        return sizes[:self.identity.slots]

    def capacity(self) -> int:
        """Bytes there are for all pictures together."""
        if not self.identity.slots:
            return 0
        return max(0, struct.unpack_from("<I", self._ask(LIST, b"\0")[1], 2)[0] - 8192)

    def check_slot(self, slot: int):
        if not self.identity.slots:
            raise DeviceError("protocol", MESSAGES[NO_SLOTS])
        if not 1 <= slot <= self.identity.slots:
            raise ValueError(f"Slots go from 1 to {self.identity.slots}.")

    def _new_session(self) -> int:
        last = self.status().session
        return random.choice([n for n in range(1, 256) if n != last])

    def _wait(self, session: int, seconds: float):
        """Until the job is over. Raises if it failed."""
        end = self.link.now() + seconds
        while True:
            s = self.status()
            if s.session != session:
                raise DeviceError("protocol", "Something else is sending to the keyboard. Look at the slots before you "
                                              "go on.")
            if not s.job:
                if s.result != OK:
                    raise DeviceError("protocol", MESSAGES.get(s.result, f"The keyboard reported fault {s.result}."))
                return
            if self.link.now() > end:
                raise DeviceError("protocol", "The keyboard does not finish. Replug it and look at the slots.")
            self.link.sleep(.05)

    def erase(self, slot: int):
        self.check_slot(slot)
        session = self._new_session()
        self._ask(ERASE, bytes((session, slot)))
        self._wait(session, 15)

    def upload(self, slot: int, clip: bytes, progress=None):
        """Sends a slot file. `progress(done, total)` in bytes. Can be stopped at any time, by an exception from
        `progress` too: the slot keeps its old picture until the new one is complete and checked."""
        self.check_slot(slot)
        w, h = check_clip(clip)
        if (w, h) != self.identity[2:4]:
            raise ValueError(f"The picture was made for {w}x{h} pixels, the screen has "
                             f"{self.identity.width}x{self.identity.height}.")
        session, start, limit = self._begin(slot, clip)
        try:
            self._blocks(session, start, limit, clip, progress)
        except DeviceError as e:
            if e.kind == "none":
                raise DeviceError("none", f"{e} {REPLUGGED}") from e
            self._abort(session)
            raise
        except BaseException:
            self._abort(session)
            raise
        try:
            self._ask(FINISH, bytes((session,)))
            self._wait(session, 30 + len(clip) / 20000)
        except DeviceError as e:
            if e.kind == "none" or str(e) == MESSAGES[STRANGER]:
                raise DeviceError(e.kind, f"{e} That was at the very end, so the slot holds either the old or the new "
                                          "picture.") from e
            raise

    def _begin(self, slot, clip) -> tuple[int, int, int]:
        """-> (session, first block to send, end of the blocks that may be sent). Goes on with an upload of the same
        clip that broke off a moment ago, and ends any other."""
        session, end = self._new_session(), self.link.now() + 15
        while True:
            status, r = self._ask(BEGIN, struct.pack("<BBII", session, slot, len(clip), zlib.crc32(clip)),
                                  (OK, BUSY))
            if status == OK:
                return r[0], int.from_bytes(r[1:4], "little"), int.from_bytes(r[4:7], "little")
            if self.link.now() > end:
                raise DeviceError("busy", MESSAGES[BUSY])
            if r[0]:
                self._ask(ABORT, r[:1], (OK, BUSY, GONE))
            self.link.sleep(.05)

    def _abort(self, session):
        try:
            self._ask(ABORT, bytes((session,)), (OK, BUSY, GONE, STRANGER), tries=3)
        except DeviceError:
            pass  # it gives up by itself after 30 s

    def _blocks(self, session, acked, limit, clip, progress):
        """`acked` blocks have arrived in order; those from there to `sent` are on their way."""
        total, sent, rewound = -(-len(clip) // BLOCK), acked, -1
        heard = moved = self.link.now()
        if progress:
            progress(min(acked * BLOCK, len(clip)), len(clip))
        while acked < total:
            may_send = sent < min(limit, total)
            r = self._receive(0 if may_send else RETRY_SECONDS)
            now = self.link.now()
            if r and r[1] == WRITE | REPLY and r[2] == session:
                heard = now
                if r[3] != OK:
                    raise DeviceError("protocol", MESSAGES.get(r[3], f"The keyboard reported fault {r[3]}."))
                got, limit = int.from_bytes(r[4:7], "little"), max(limit, int.from_bytes(r[7:10], "little"))
                if got > acked:
                    acked, moved, sent = got, now, max(sent, got)
                    if progress:
                        progress(min(acked * BLOCK, len(clip)), len(clip))
                if r[10] and got == acked and rewound != got:  # a block is missing, and all after it were ignored
                    sent = rewound = got
            elif may_send:
                self._block(session, sent, clip)
                sent += 1
            elif now - heard > SILENT_SECONDS:
                raise DeviceError("protocol", f"The keyboard stopped answering. {REPLUGGED}")
            elif now - moved > STALLED_SECONDS:
                raise DeviceError("protocol", f"The keyboard stopped taking data. {REPLUGGED}")
            elif not r:
                # Busy, or something was lost. This block brings an answer in both cases.
                self._block(session, acked, clip)
                sent, rewound = acked + 1, -1

    def _block(self, session, n, clip):
        self._send(bytes((MAGIC, WRITE, session)) + n.to_bytes(3, "little")
                   + clip[n * BLOCK:(n + 1) * BLOCK].ljust(BLOCK, b"\0"))


def connect() -> Keyboard:
    """The keyboard, or a pretend one if F98_FAKE=1. Raises DeviceError."""
    return Keyboard(DryLink() if device.fake_wanted() else None)


# ---------------------------------------------------------------- slot files
# Written from the description of the format in f98a.h: the app is MIT, the converter in firmware/slots is GPL.
STRIP_ROWS, HEADER, MAX_DELAY = 2, 64, 65535
LEAST_GAP = 8     # shorter unchanged runs are sent: each gap costs the screen another command
SMALL = {(g * 32 + ((g >> 1) + r) * 2048 + (g >> 1) + b) & 65535: g + 8 << 4 | r + 2 << 2 | b + 2
         for g in range(-8, 8) for r in range(-2, 2) for b in range(-2, 2)}


def check_clip(clip: bytes) -> tuple[int, int]:
    """-> (width, height). Raises ValueError if this is no whole slot file."""
    if (len(clip) < HEADER + 16 or clip[:5] != b"F98A\1" or struct.unpack_from("<I", clip, 16)[0] != len(clip)
            or struct.unpack_from("<I", clip, 60)[0] != zlib.crc32(clip[:60])
            or struct.unpack_from("<I", clip, 20)[0] != zlib.crc32(clip[HEADER:])):
        raise ValueError("This is not a slot file for F98 OS, or it is damaged.")
    return struct.unpack_from("<HH", clip, 8)


def _run_lengths(good: np.ndarray) -> np.ndarray:
    """For each place in each row, how many true values follow without a break, itself included."""
    places = np.arange(good.shape[1])
    stops = np.where(good, good.shape[1], places)
    return np.minimum.accumulate(stops[:, ::-1], axis=1)[:, ::-1] - places


def _strip(px, raw, small, nibble, gaps, small_runs, nibble_runs, flats) -> bytes:
    """Codes for one strip, always taking what is cheapest right here. `flats` are the starts of flat pieces."""
    out, waiting, seen, i, n = bytearray(), 0, {}, 0, len(px)

    def flush(end):
        start = end - waiting
        for a in range(start, end, 64):
            b = min(end, a + 64)
            out.append(b - a - 1)
            out.extend(raw[2 * a:2 * b])

    while i < n:
        gap = gaps[i]
        if gap:
            flush(i)
            waiting = 0
            if i + gap == n:
                return bytes(out)
            i += gap
            while gap:
                part = min(gap, 287)
                out.extend((0xE0 | part - 1,) if part < 32 else (0xFF, part - 32))
                gap -= part
            continue
        run, back, key = 0, 0, (px[i], px[i + 1]) if i + 1 < n else None
        for at in (i - 1, seen.get(key, -1)):
            if at >= 0 and i - at <= 256:
                k = 0
                while i + k < n and k < 288 and px[at + k] == px[i + k] and not (gaps[at + k] or gaps[i + k]):
                    k += 1
                if k > run:
                    run, back = k, i - at
        seen[key] = i
        # A long flat piece ahead is cheaper as a copy, so other codes stop there.
        k = bisect_right(flats, i)
        most = min([i + 64, *flats[k:k + 1]]) - i
        four, eight = min(nibble_runs[i], most), min(small_runs[i], most)
        # bytes for each pixel; plain pixels take 2 and need no new code
        price, kind = min(((3 if run > 32 else 2) / run if run > 1 else 9, 3),
                          ((1 + (four + 1) // 2) / four if four else 9, 2), ((1 + eight) / eight if eight else 9, 1))
        if price >= 1.5:
            waiting += 1
            i += 1
            continue
        flush(i)
        waiting = 0
        if kind == 3:
            out.extend((0xC0 | run - 2, back - 1) if run < 33 else (0xDF, back - 1, run - 33))
            for k in range(i + 1, i + run - 1):
                seen[px[k], px[k + 1]] = k
            i += run
        elif kind == 2:
            codes = nibble[i:i + four] + ([0] if four % 2 else [])
            out.append(0x80 | four - 1)
            out.extend(a | b << 4 for a, b in zip(codes[::2], codes[1::2]))
            i += four
        else:
            out.append(0x40 | eight - 1)
            out.extend(small[i:i + eight])
            i += eight
    flush(n)
    return bytes(out)


def encode_clip(frames: np.ndarray, delays: list[int], progress=None) -> bytes:
    """A slot file from N x height x width RGB565 numbers and the milliseconds each frame is shown."""
    frames = np.asarray(frames, np.uint16)
    if frames.ndim != 3 or not len(frames) or len(frames) != len(delays) or len(frames) > 65000:
        raise ValueError("Frames and delays do not fit together.")
    delays = [min(MAX_DELAY, max(1, round(d))) for d in delays]
    count, h, w = frames.shape
    # A frame at the end that leads back to the first one, so that a round need not draw everything again.
    order = [*range(count), 0] if count > 1 else [0]
    rows = -(-h // STRIP_ROWS)
    lengths = [min(STRIP_ROWS, h - k * STRIP_ROWS) * w for k in range(rows)]

    def look(n):
        """Strips of frame n: pixels, gaps that are left out, difference to the pixel before."""
        cur = np.zeros((rows, STRIP_ROWS * w), np.uint16)
        cur.reshape(-1)[:h * w] = frames[order[n]].ravel()
        same = np.zeros(cur.shape, bool)
        if n:
            same.reshape(-1)[:h * w] = (frames[order[n]] == frames[order[n - 1]]).ravel()
        same[-1, lengths[-1]:] = n > 0  # the last strip may be shorter
        ahead = _run_lengths(same)
        places, starts = np.arange(cur.shape[1]), same & ~np.pad(same, ((0, 0), (1, 0)))[:, :-1]
        worth = starts & ((ahead >= LEAST_GAP) | (places + ahead == cur.shape[1]))
        left_out = np.maximum.accumulate(np.where(worth, places + ahead, 0), axis=1) > places
        known = np.where(left_out, 0, cur).astype(np.uint16)
        steps = cur.copy()
        steps[:, 1:] -= known[:, :-1]
        return cur, np.where(left_out, ahead, 0), steps, left_out

    tally = np.zeros(65536, np.int64)
    for n in range(count):
        _, _, steps, left_out = look(n)
        tally += np.bincount(steps[~left_out], minlength=65536)
    common = np.argsort(-tally, kind="stable")[:16]
    of_nibble, of_small = np.full(65536, -1, np.int16), np.full(65536, -1, np.int16)
    of_nibble[common] = np.arange(16)
    of_small[list(SMALL)] = list(SMALL.values())

    blocks = []
    for n in range(len(order)):
        cur, gaps, steps, left_out = look(n)
        small, nibble = of_small[steps], of_nibble[steps]
        small_runs, nibble_runs = (_run_lengths((a >= 0) & ~left_out).tolist() for a in (small, nibble))
        even = _run_lengths((steps == 0) & ~left_out)
        starts = (even >= 8) & np.pad(even == 0, ((0, 0), (1, 0)))[:, :-1]
        block = bytearray()
        for k, size in enumerate(lengths):
            codes = _strip(cur[k, :size].tolist(), cur[k, :size].astype("<u2").tobytes(), small[k, :size].tolist(),
                           nibble[k, :size].tolist(), np.minimum(gaps[k, :size], size - np.arange(size)).tolist(),
                           [min(v, size - i) for i, v in enumerate(small_runs[k][:size])],
                           [min(v, size - i) for i, v in enumerate(nibble_runs[k][:size])],
                           np.flatnonzero(starts[k, :size]).tolist())
            block += struct.pack("<H", len(codes)) + codes
        blocks.append(bytes(block))
        if progress:
            progress(n + 1, len(order))
    loop_to = 0
    if count > 1:
        if len(blocks[-1]) < len(blocks[0]):
            loop_to = 1
            delays.append(delays[0])
        else:
            blocks.pop()

    at, index = HEADER + 8 * (len(blocks) + 1), b""
    for block, ms in zip(blocks, delays):
        index += struct.pack("<IHH", at, ms, 0)
        at += len(block)
    body = index + struct.pack("<IHH", at, 0, 0) + b"".join(blocks)
    head = struct.pack("<4sBBHHHHHII16HI", b"F98A", 1, STRIP_ROWS, 0, w, h, len(blocks), loop_to, at, zlib.crc32(body),
                       *common.tolist(), 0)
    return head + struct.pack("<I", zlib.crc32(head)) + body


def make_clip(path, width: int, height: int, max_frames=300, progress=None, **edit) -> bytes:
    """A slot file from a picture, GIF or video. `edit` as in media.Edit."""
    from .media import Edit, ScreenSpec, encode_rgb565, load, render
    if Path(path).suffix.lower() == ".f98a":
        return Path(path).read_bytes()
    spec = ScreenSpec(width, height, max_frames, 1, MAX_DELAY, False)
    picture = render(load(path, spec), Edit(**edit), spec)
    frames = np.frombuffer(encode_rgb565(picture.frames, False), "<u2").reshape(len(picture), height, width)
    return encode_clip(frames, picture.delays, progress)
