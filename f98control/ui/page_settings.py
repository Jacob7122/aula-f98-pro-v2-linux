"""Settings of the keyboard and of this app, and what to send when something does not work."""
import os, platform, shutil, sys
from pathlib import Path

import numpy, PIL, PySide6
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QPlainTextEdit, QVBoxLayout,
                               QWidget)

from .. import __version__, core, device
from ..store import write_atomic
from . import common, theme
from .common import Page, button, label, panel, quiet, row, scrolled

RULE_NAME = "70-aula-f98pro-v2.rules"
RULE = """\
# AULA F98 Pro V2 and first F98 Pro on the USB cable: lets the logged-in user configure them without root.
# Only the screen (02) and settings (03) interfaces are opened, not the two that carry typing.
# The number in the file name must stay below 73, or uaccess has no effect.
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0c45", ATTRS{idProduct}=="800a", ATTRS{product}=="AULA-F98Pro V2|AULA-F98Pro", ENV{F98_CONTROL}="1"
SUBSYSTEM=="hidraw", ENV{F98_CONTROL}=="1", ATTRS{bInterfaceNumber}=="02|03", TAG+="uaccess"
# With firmware 1.07, which F98 OS is built on, the first F98 Pro has no hidraw file for its settings: Linux binds no driver
# to that interface (03). They are only reachable through the file of the whole USB device, which also reaches the
# interfaces that carry typing. So this is only for that name and version.
ACTION!="remove", SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="0c45", ATTR{idProduct}=="800a", ATTR{product}=="AULA-F98Pro", ATTR{bcdDevice}=="0107", TAG+="uaccess"
"""
FN_KEYS = [("Fn + Win", "Lock or unlock the Windows key"), ("Fn + left Alt", "Brightness"),
           ("Fn + Esc for 3 seconds", "Factory reset")]


def rule_text():
    """The packaged rule if it is there, else the same text from above."""
    root = Path(__file__).resolve().parents[2]
    for p in (root / "packaging" / RULE_NAME, root / RULE_NAME):
        try:
            return p.read_text()
        except OSError:
            pass
    return RULE


def desktop_quote(s):
    """One argument of Exec= in a .desktop file: quoted, then escaped once more as a string value."""
    return '"' + "".join("\\\\" + c.replace("\\", "\\\\") if c in '"\\`$' else "%%" if c == "%" else c for c in str(s)) + '"'


def autostart_text():
    exe = os.environ.get("APPIMAGE") or shutil.which("f98-control")
    root = Path(core.__file__).resolve().parent.parent
    cmd = f"env F98_TRAY=1 {desktop_quote(exe)}" if exe else \
        f"env F98_TRAY=1 {desktop_quote(f'PYTHONPATH={root}')} {desktop_quote(sys.executable)} -m f98control"
    return ("[Desktop Entry]\nType=Application\nName=F98 Control\nComment=Start in the tray\nIcon=f98-control\n"
            f"Exec={cmd}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n")


def scrub(text):
    """No home folder and no user name."""
    home = Path.home()
    text = str(text).replace(str(home), "~")
    return text.replace(home.name, "user") if len(home.name) > 2 else text


def diagnostics(session):
    try:
        d = platform.freedesktop_os_release()
        system = d.get("PRETTY_NAME") or d.get("NAME", "Linux")
    except OSError:
        system = "Linux"
    lines = [f"F98 Control {__version__}", f"System: {system}, kernel {platform.release()}, {platform.machine()}",
             f"Session: {os.environ.get('XDG_SESSION_TYPE', 'unknown')}, "
             f"{os.environ.get('XDG_CURRENT_DESKTOP', 'unknown desktop')}, Qt platform {QGuiApplication.platformName()}",
             f"Python {platform.python_version()}, PySide {PySide6.__version__}, NumPy {numpy.__version__}, "
             f"Pillow {PIL.__version__}",
             f"ffmpeg: {'found' if shutil.which('ffmpeg') and shutil.which('ffprobe') else 'not found'}"]
    if device.fake_wanted():
        lines.append("Keyboard: simulated")
    else:
        paths = device.find()       # looks in sysfs and opens nothing
        if paths:
            ok = all(os.access(p, os.R_OK | os.W_OK) for p in paths[:2] if p)
            lines.append(f"Keyboard: {paths.product} (0c45:800a) found, {'allowed' if ok else 'no permission'} to open")
        else:
            lines.append(f"Keyboard: not found. {device.why_missing()}")
    lines.append(f"Permission rule: {'installed' if Path('/etc/udev/rules.d', RULE_NAME).exists() else 'not installed'}")
    lines.append(f"State: {session.status}" + (f", {session.detail}" if session.detail else ""))
    lines.append(f"Sent before: {', '.join(sorted(session.known)) or 'nothing'}")
    lines.append(f"Waiting to be sent: {', '.join(session.changes()) or 'nothing'}")
    lines.append(f"Last problem: {session.last_error or 'none'}")
    if session.store.problems:
        lines.append(f"Damaged files set aside: {len(session.store.problems)}")
    return scrub("\n".join(lines))


def text_box(text, height):
    w = QPlainTextEdit(text)
    w.setReadOnly(True)
    w.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    w.setStyleSheet("font-family: monospace; font-size: 12px;")
    w.setFixedHeight(height)
    return w


def copier(text_of):
    b = button("Copy")

    def copy():
        QGuiApplication.clipboard().setText(text_of())
        b.setText("Copied")
    b.clicked.connect(lambda _: copy())
    return b


class PermissionDialog(QDialog):
    """How to let this user open the keyboard."""

    def __init__(self, parent, root):
        super().__init__(parent)
        self.setWindowTitle("Allow access to the keyboard")
        self.setMinimumSize(660, 600)
        rule, path = rule_text(), Path(root) / RULE_NAME
        try:
            write_atomic(path, rule.encode())
        except OSError:
            path = None
        where = "'" + str(path or RULE_NAME).replace("'", "'\\''") + "'"
        self.commands = (f"sudo install -Dm644 {where} /etc/udev/rules.d/{RULE_NAME}\n"
                         "sudo udevadm control --reload\n"
                         "sudo udevadm trigger --action=add --subsystem-match=hidraw\n")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(label("Linux does not let normal programs open the keyboard's settings until a small rule is installed. "
                          "You need to do this once.", wrap=True))
        v.addWidget(label("1. Run these commands in a terminal", "head"))
        v.addWidget(text_box(self.commands, 78))
        v.addLayout(row(copier(lambda: self.commands)))
        v.addWidget(label("2. Unplug the keyboard and plug it in again", "head"))
        v.addWidget(label("This app then connects by itself.", "dim"))
        v.addWidget(label("The rule", "head"))
        v.addWidget(text_box(rule, 176))
        v.addWidget(label("It covers only the settings and the screen of this keyboard model, not your typing.", "dim", wrap=True))
        line = row(copier(lambda: rule))
        line.addWidget(button("Close", self.reject))
        v.addLayout(line)


class SettingsPage(Page):
    title = "Settings"

    def __init__(self, session, window):
        super().__init__(session)
        self.window_ = window
        kb, k = panel("Keyboard")
        self.sleep, self.response, self.fn = QComboBox(), QComboBox(), QComboBox()
        for v, n in sorted(core.SLEEP.items(), key=lambda x: x[0] or 99):
            self.sleep.addItem(n, v)
        for v, n in core.RESPONSE.items():
            self.response.addItem(n, v)
        self.fn.addItem("Hold it", False)
        self.fn.addItem("Press to switch on and off", True)
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(16)
        for w, n, t, part, about in (
                (self.sleep, "sleep", "Sleep after", "sleep", ""),
                (self.response, "response", "Key response", "response",
                 "Lower is faster. Choose a higher value if keys type twice."),
                (self.fn, "fn_toggle", "Fn key", "fn_toggle", "")):
            w.setAccessibleName(t)
            w.activated.connect(lambda _, w=w, n=n: self._set(n, w.currentData()))
            cell = QVBoxLayout()
            cell.setSpacing(3)
            for x in (w, about and label(about, "note", wrap=True), part in common.UNCONFIRMED and common.unconfirmed(part)):
                if x:
                    cell.addWidget(x)
            form.addRow(t, cell)
        k.addLayout(form)
        k.addWidget(label("Block while playing", "head"))
        self.locks = {"win_lock": QCheckBox("Windows key"), "alt_f4_lock": QCheckBox("Alt + F4"),
                      "alt_tab_lock": QCheckBox("Alt + Tab")}
        for n, w in self.locks.items():
            w.toggled.connect(lambda v, n=n: self._set(n, v))
            k.addWidget(w)
        k.addWidget(common.unconfirmed("locks"))
        k.addWidget(label("These are sent with Apply. The keyboard cannot report its settings, so this shows what this app "
                          "sent last, or its own defaults.", "note", wrap=True))

        fn, f = panel("Shortcuts on the keyboard")
        for keys, what in FN_KEYS:
            line = row(label(keys), label(what, "dim"))
            line.itemAt(0).widget().setMinimumWidth(158)
            f.addLayout(line)
        f.addWidget(label("From shop and support pages for the F98 Pro. Your revision may differ.", "note", wrap=True))

        app, a = panel("This app")
        self.auto = QCheckBox("Start at login, in the tray")
        self.tray = QCheckBox("Keep running in the tray when I close the window")
        self.move = QCheckBox("Moving previews")
        self.auto.toggled.connect(self._autostart)
        self.tray.toggled.connect(lambda v: self._own("close_to_tray", v))
        self.move.toggled.connect(lambda v: self._own("animate", v))
        self.tray_note = label("This desktop has no system tray.", "dim")
        for w in (self.auto, self.tray, self.move, self.tray_note):
            a.addWidget(w)

        again, g = panel("Send again or start over")
        g.addWidget(label("Use this after the keyboard was changed with its Fn keys, on another computer, or reset.", "dim",
                          wrap=True))
        self.again = button("Send everything…", self.send_all)
        self.fresh = button("Back to defaults…", self.defaults)
        g.addLayout(row(self.again, self.fresh))

        about, i = panel("About")
        i.addWidget(label(f"F98 Control {__version__}", "big"))
        i.addWidget(label("Unofficial and open source, MIT licence. Not made or approved by AULA.", "dim", wrap=True))
        self.diag = button("Diagnostics…", self.diagnose, tip="Text about this computer and keyboard for a bug report")
        self.perm = button("Permission…", window.show_permission, tip="How to let this app open the keyboard")
        i.addLayout(row(self.diag, self.perm))

        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        for cards in ((kb, fn), (app, again, about)):
            v = QVBoxLayout()
            v.setSpacing(12)
            for c in cards:
                v.addWidget(c)
            v.addStretch(1)
            h.addLayout(v, 1)
        self.column().addWidget(scrolled(w))

    def _set(self, name, value):
        self.s.edit("settings", lambda p: setattr(p.settings, name, value))

    def _own(self, name, value):
        self.s.settings[name] = value
        self.s.save_settings()

    def _autostart(self, on):
        path = self.window_.autostart_file
        try:
            write_atomic(path, autostart_text().encode()) if on else path.unlink(missing_ok=True)
        except OSError as e:
            self.s.message.emit(f"Could not change the login setting: {e.strerror}", True)
        self.refresh()

    def send_all(self):
        if common.ask(self, "Send everything", "Send lighting, keys, macros and keyboard settings again, as they are set in "
                      "this app?", "Send"):
            self.s.touch_all()
            self.window_.apply("Everything was sent.")

    def defaults(self):
        if common.ask(self, "Back to defaults", "Set lighting, keys and keyboard settings in this app back to defaults? Your "
                      "macros stay. Nothing is sent until you press Apply, and Undo brings everything back.", "Continue"):
            p = core.Profile()
            p.macros = self.s.p.macros
            self.s.load(p)
            self.s.message.emit("Set to defaults. Press Apply to send them.", False)

    def diagnose(self):
        d = QDialog(self)
        d.setWindowTitle("Diagnostics")
        d.setMinimumWidth(600)
        text = diagnostics(self.s)
        v = QVBoxLayout(d)
        v.setContentsMargins(18, 16, 18, 16)
        v.addWidget(label("You can paste this into a bug report. It holds no names, files or serial numbers.", wrap=True))
        v.addWidget(text_box(text, 250))
        line = row(copier(lambda: text))
        line.addWidget(button("Close", d.reject))
        v.addLayout(line)
        d.exec()

    def refresh(self):
        s = self.s.p.settings
        for w, v in ((self.sleep, s.sleep), (self.response, s.response), (self.fn, s.fn_toggle)):
            quiet(w, w.setCurrentIndex, w.findData(v))
        for n, w in self.locks.items():
            quiet(w, w.setChecked, getattr(s, n))
        quiet(self.auto, self.auto.setChecked, self.window_.autostart_file.exists())
        quiet(self.tray, self.tray.setChecked, self.s.settings["close_to_tray"])
        quiet(self.move, self.move.setChecked, self.s.settings["animate"])
        self.tray.setEnabled(self.window_.has_tray)
        self.tray_note.setVisible(not self.window_.has_tray)
        self.again.setEnabled(self.s.can_write)
