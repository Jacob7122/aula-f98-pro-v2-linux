"""Linux evdev key codes -> USB HID usages, and widgets that listen to the keyboard."""
import time

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QLabel

from .. import core

_ROWS = {1: [0x29], 2: range(0x1E, 0x28), 12: [0x2D, 0x2E, 0x2A, 0x2B], 16: [0x04 + ord(c) - 97 for c in "qwertyuiop"],
         26: [0x2F, 0x30, 0x28, 0xE0], 30: [0x04 + ord(c) - 97 for c in "asdfghjkl"], 39: [0x33, 0x34, 0x35, 0xE1, 0x31],
         44: [0x04 + ord(c) - 97 for c in "zxcvbnm"], 51: [0x36, 0x37, 0x38, 0xE5, 0x55, 0xE2, 0x2C, 0x39],
         59: range(0x3A, 0x44), 69: [0x53, 0x47], 71: [0x5F, 0x60, 0x61, 0x56, 0x5C, 0x5D, 0x5E, 0x57, 0x59, 0x5A, 0x5B,
                                                       0x62, 0x63], 86: [0x64, 0x44, 0x45],
         96: [0x58, 0xE4, 0x54, 0x46, 0xE6], 102: [0x4A, 0x52, 0x4B, 0x50, 0x4F, 0x4D, 0x51, 0x4E, 0x49, 0x4C],
         119: [0x48], 125: [0xE3, 0xE7, 0x65], 183: range(0x68, 0x74)}
EVDEV = {start + i: hid for start, hids in _ROWS.items() for i, hid in enumerate(hids)}
BUTTONS = {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.RightButton: 2, Qt.MouseButton.MiddleButton: 4}
MIN_DELAY, MAX_DELAY = 10, 65535        # what the keyboard can store


def hid_of(event):
    """HID usage of a Qt key event (X11 and Wayland number keys as evdev + 8), or None."""
    return EVDEV.get(event.nativeScanCode() - 8)


class Listener(QLabel):
    """Gets every key while `on`, Tab and shortcuts included."""

    def __init__(self, text):
        super().__init__(text)
        self.on = False
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def event(self, e):
        if self.on and e.type() == QEvent.Type.ShortcutOverride:
            e.accept()
            return True
        if self.on and e.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if not e.isAutoRepeat():
                self.key(hid_of(e), e.type() == QEvent.Type.KeyPress)
            e.accept()
            return True
        return super().event(e)

    def key(self, hid, press):
        raise NotImplementedError


class Recorder(Listener):
    """`fixed` = None keeps the real delays, else every event waits that many ms."""
    stopped = Signal()
    progress = Signal(int)

    def __init__(self):
        super().__init__("")
        self.events, self.held, self.last, self.fixed = [], [], 0.0, None
        self.keys = self.mouse = True

    def start(self):
        self.events, self.held, self.last, self.on = [], [], time.monotonic(), True
        self.setFocus()
        self.grabKeyboard()

    def stop(self):
        if not self.on:
            return
        self.on = False
        self.releaseKeyboard()
        if self.held:        # they were held until now
            self._wait()
        for kind, code in reversed(self.held):        # never leave a key pressed for ever
            self.events.append(core.Event(kind, code, False, MIN_DELAY))
        self.held = []
        self.stopped.emit()

    def _wait(self):
        now = time.monotonic()
        if self.events:
            ms = round((now - self.last) * 1000) if self.fixed is None else self.fixed
            self.events[-1].delay = min(MAX_DELAY, max(MIN_DELAY, ms))
        self.last = now

    def _add(self, kind, code, press):
        down = (kind, code) in self.held
        if press == down:           # released a key that went down before recording, or a second press
            return
        self._wait()
        self.held.append((kind, code)) if press else self.held.remove((kind, code))
        self.events.append(core.Event(kind, code, press, MIN_DELAY))
        self.progress.emit(len(self.events))

    def key(self, hid, press):
        if hid and self.keys:
            self._add("key", hid, press)

    def mousePressEvent(self, e):
        if self.on and self.mouse and e.button() in BUTTONS:
            self._add("mouse", BUTTONS[e.button()], True)

    def mouseReleaseEvent(self, e):
        if self.on and self.mouse and e.button() in BUTTONS:
            self._add("mouse", BUTTONS[e.button()], False)

    mouseDoubleClickEvent = mousePressEvent

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.stop()


class ComboCatcher(Listener):
    """Click, press a combination, done."""
    caught = Signal(int, int)    # modifier mask, HID usage
    IDLE = "Click here, then press the keys"

    def __init__(self):
        super().__init__(self.IDLE)
        self.mods, self.spent = 0, False     # spent: the caught key may still be held
        self.setProperty("role", "record")
        self.setAccessibleName("Press a key combination")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def event(self, e):
        if not self.on and self.spent and e.type() in (
                QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if e.isAutoRepeat():      # else a held Ctrl+S or Ctrl+Q runs the shortcut
                e.accept()
                return True
            self.spent = False
        return super().event(e)

    def listen(self):
        self.setFocus()
        self.on, self.mods = True, 0
        self.setText("Press the keys…")

    def mousePressEvent(self, _):
        self.listen()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.listen()
        else:
            super().keyPressEvent(e)

    def key(self, hid, press):
        if hid is None:
            return
        if 0xE0 <= hid <= 0xE7:
            if press:
                self.mods |= 1 << hid - 0xE0
            elif self.mods:
                self._end(0)
        elif press:
            self._end(hid)

    def _end(self, hid):
        self.on, self.spent = False, True
        self.setText(self.IDLE)
        self.caught.emit(self.mods, hid)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.on, self.spent = False, False
        self.setText(self.IDLE)
