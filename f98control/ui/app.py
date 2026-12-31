"""Main window, tray and start-up."""
import fcntl, hashlib, os, shutil, signal, subprocess, sys, time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QProgressBar, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import device
from ..store import data_dir
from . import common, theme
from .common import button, icon_button, label, restyle
from .page_keys import KeysPage
from .page_light import LightPage
from .page_live import LivePage
from .page_macros import MacrosPage
from .page_profiles import ProfilesPage
from .page_screen import ScreenPage
from .page_settings import PermissionDialog, SettingsPage
from .session import NAMES, UNSAVED, Session
from .worker import Worker

APP = "F98 Control"
BANNERS = {
    "searching": "Looking for the keyboard…",
    "none": "No keyboard found. Connect the F98 Pro with its USB cable and set it to wired mode. You can still edit "
            "everything here.",
    "noperm": "The keyboard is connected, but this app may not open it yet.",
    "busy": "Another program is using the keyboard. Close it, and this app connects by itself.",
    "unplugged": "The keyboard was unplugged. Your changes are kept. Plug it in again to go on.",
}
EXPLAINED = "model", "partial", "boot"   # the message of the driver says it all
WELCOME = ("The keyboard cannot report its settings, so this app starts from defaults and remembers what it sends. "
           "Lighting, keys, macros and settings change only when you press Apply. Live effects, games, the clock and "
           "pictures go to the keyboard straight away.")


class Window(QMainWindow):
    def __init__(self, session, demo=False, autostart_file=None):
        super().__init__()
        self.s, self.demo = session, demo
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.autostart_file = autostart_file or config / "autostart/f98-control.desktop"
        self.has_tray, self.told = QSystemTrayIcon.isSystemTrayAvailable(), 0
        self.quitting, self.leaving, self.tray, self.awake, self.pages = False, None, None, None, {}
        self.setWindowTitle(APP + (" (simulated keyboard)" if demo else ""))
        self.setMinimumSize(1000, 680)
        self.resize(1180, 800)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setAccessibleName("Pages")
        self.nav.setIconSize(QSize(20, 20))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.heads = QStackedWidget()           # each page's own buttons, beside its title
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(158)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 12, 0, 12)
        self.dot = label("●")
        self.state = label("", "dim", wrap=True)
        sv.addWidget(self.nav, 1)
        inner = QHBoxLayout()
        inner.setContentsMargins(14, 0, 8, 0)
        inner.setSpacing(7)
        inner.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        inner.addWidget(self.state, 1)
        sv.addLayout(inner)

        self.head = label("", "title")
        self.banner = QFrame()
        self.banner.setProperty("role", "banner")
        bh = QHBoxLayout(self.banner)
        bh.setContentsMargins(14, 7, 10, 7)
        self.banner_text = label("", wrap=True)
        self.banner_button = button("Allow access…", self.show_permission)
        self.banner_ok = button("Got it", self._welcomed)
        for w, n in ((self.banner_text, 1), (self.banner_button, 0), (self.banner_ok, 0)):
            bh.addWidget(w, n)

        foot = QFrame()
        foot.setObjectName("foot")
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(16, 9, 16, 9)
        self.undo = icon_button("undo", "Undo (Ctrl+Z)", session.undo, flat=True)
        self.redo = icon_button("redo", "Redo (Ctrl+Shift+Z)", session.redo, flat=True)
        self.toast = label("", "dim", wrap=True)
        self.sending = QProgressBar()
        self.sending.setTextVisible(False)
        self.sending.setFixedWidth(150)
        self.sending.setAccessibleName("Sending to the screen")
        self.sending.hide()
        self.revert = button("Revert", self._revert, tip="Go back to what was sent last")
        self.apply_b = button("Apply", self.apply, "main", tip="Send the changes to the keyboard (Ctrl+S)")
        self.apply_b.setMinimumWidth(84)
        for w, n in ((self.undo, 0), (self.redo, 0), (self.toast, 1), (self.sending, 0), (self.revert, 0), (self.apply_b, 0)):
            fh.addWidget(w, n)
        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(self._idle)

        main = QVBoxLayout()
        main.setContentsMargins(18, 12, 18, 12)
        main.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(self.head)
        top.addStretch(1)
        self.heads.setSizePolicy(self.heads.sizePolicy().horizontalPolicy(), self.heads.sizePolicy().verticalPolicy().Fixed)
        self.heads.setFixedHeight(38)
        top.addWidget(self.heads)
        main.addLayout(top)
        main.addWidget(self.banner)
        main.addWidget(self.stack, 1)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addLayout(main, 1)
        right.addWidget(foot)
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(side)
        h.addLayout(right, 1)
        self.setCentralWidget(root)

        for cls in (LightPage, KeysPage, MacrosPage, ScreenPage, LivePage):
            self._add(cls.title, cls(session, self))
        self._add_games()
        for cls in (ProfilesPage, SettingsPage):
            self._add(cls.title, cls(session, self))
        self.live = self.pages["Live"]
        self.nav.currentRowChanged.connect(self._go)

        QShortcut(QKeySequence.StandardKey.Save, self, self.apply_b.click)
        QShortcut(QKeySequence.StandardKey.Undo, self, session.undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, session.redo)
        QShortcut(QKeySequence.StandardKey.Quit, self, self.quit)
        for i in range(self.nav.count()):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, lambda i=i: self.nav.setCurrentRow(i))
        session.changed.connect(self.refresh)
        session.status_changed.connect(self.refresh)
        session.message.connect(self._toast)
        session.uploaded.connect(self._uploaded)
        session.worker.progress.connect(self._progress)
        session.worker.live_changed.connect(lambda *_: self.refresh())
        session.status_changed.connect(self._written)
        if self.has_tray:
            self._make_tray()
        self.nav.setCurrentRow(0)
        self.tell()

    # ---- pages
    def _add(self, title, page):
        self.pages[title] = page
        self.nav.addItem(QListWidgetItem(theme.glyph(title), title))
        self.stack.addWidget(page)
        self.heads.addWidget(getattr(page, "tools", None) or QWidget())

    def _add_games(self):
        """Made elsewhere; without it the app goes on without the entry. It borrows the lights from Live by itself."""
        try:
            from ..games import GamesPage
            page = GamesPage(self.s, self)
        except Exception as e:
            self.s.last_error = f"games: {type(e).__name__}"
            return
        self._add("Games", page)

    @property
    def page(self):
        return self.stack.currentWidget()

    def go(self, title):
        self.nav.setCurrentRow(list(self.pages).index(title))

    def _go(self, i):
        title = list(self.pages)[i]
        self.stack.setCurrentIndex(i)
        self.heads.setCurrentIndex(i)
        self.heads.setFixedWidth(max(1, self.heads.currentWidget().sizeHint().width()))
        self.head.setText(title)
        self.refresh()

    def refresh(self):
        s = self.s
        if hasattr(self.page, "refresh"):
            self.page.refresh()
        changes = s.changes()
        self.undo.setEnabled(s.can_undo)
        self.redo.setEnabled(s.can_redo)
        self.revert.setEnabled(bool(changes))
        self.apply_b.setEnabled(bool(changes) and s.can_write)
        text = "" if s.status == "ready" else s.detail if s.status in EXPLAINED or device.SEEN in s.detail else (
            BANNERS.get(s.status) or f"The keyboard does not answer. {s.detail}")
        welcome = not text and s.settings["welcome"]
        self.banner_text.setText(WELCOME if welcome else text)
        self.banner_ok.setVisible(welcome)
        self.banner_button.setVisible(s.status == "noperm")
        self.banner.setVisible(bool(text or welcome))
        ready = s.status == "ready"
        self.state.setText(("Simulated keyboard" if self.demo else f"{s.name.removeprefix('AULA ')} connected") + (
            f"\nLive: {self.live.name.text()}" if self.live.lit else "") if ready else
            "Looking…" if s.status == "searching" else "Not connected")
        restyle(self.dot, role="good" if ready else "warn")
        self.sending.setVisible(s.uploading and self.page is not self.pages["Screen"])
        if s.busy or not self.toast_timer.isActive():
            self._idle()
        if self.tray:
            self.tray.setIcon(theme.icon(ready))
            self.tray_clock.setEnabled(ready and not s.uploading)

    def _idle(self):
        parts = [NAMES[n] for n in self.s.changes()]
        text = self.s.busy or ("Not sent yet: " + ", ".join(parts) if parts else "")
        self._say(text, "warn" if text else "dim")

    def _say(self, text, role):
        self.toast.setText(text)
        restyle(self.toast, role=role)

    def _toast(self, text, bad):
        self._say(text, "bad" if bad else "good")
        self.toast_timer.start(12000 if bad else 4000)
        if bad and self.tray and not self.isVisible():      # e.g. a profile chosen in the tray menu
            self.tray.showMessage(APP, text, QSystemTrayIcon.MessageIcon.Warning)

    def troubles(self):
        """Files that could not be read since the last call, in words."""
        store, n = self.s.store, self.told
        self.told = len(store.problems)
        if self.told - n < 2:
            return "".join(store.problems[n:])
        return f"These files could not be read: {', '.join(store.bad[n:])}. They are still in {store.root}."

    def tell(self):
        text = self.troubles()
        if text:
            self._toast(text, True)

    def _welcomed(self):
        self.s.settings["welcome"] = False
        self.s.save_settings()
        self.refresh()

    def show_permission(self):
        PermissionDialog(self, self.s.store.root).exec()

    def apply(self, text="Sent to the keyboard."):
        if not self.s.can_write:
            return
        new = self.s.to_confirm()
        if new:
            names = [NAMES[n] for n in new]
            what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            if not common.ask(self, "Replace what is on the keyboard",
                              f"This replaces the {what} on the keyboard now. The app cannot read or back up what is there."
                              "\n\nYou are asked this only once for each part.", "Replace"):
                return
            self.s.confirmed(new)
        self.s.apply(text)

    def may_replace(self, macros, unsent=""):
        """Ask before the staged settings go, and always before saved macros do."""
        n, all_ = self.s.lost(macros), len(self.s.p.macros)
        text = "Changes that were not sent yet will be replaced. " if unsent else ""
        if n:
            text += (f"This removes or changes {n} of your {all_} saved macro{'s' * (all_ != 1)}. A copy stays in "
                     "macros.json.bak. ")
        if not text:
            return True
        if not self.isVisible():
            self.show_up()
        return common.ask(self, "Replace macros" if n else unsent, text + "Undo brings them back.", "Continue")

    def _revert(self):
        if self.may_replace(self.s.sent.macros):
            self.s.revert()

    def live_changed(self):
        self.refresh()
        if self.tray:
            common.quiet(self.tray_live, self.tray_live.setChecked, self.live.on)

    # ---- an upload must not be cut off
    def _progress(self, done, total):
        self.sending.setRange(0, total)
        self.sending.setValue(done)
        if self.awake is None and self.s.uploading and not self.demo and shutil.which("systemd-inhibit"):
            try:
                self.awake = subprocess.Popen(
                    ["systemd-inhibit", "--what=sleep:idle:shutdown", f"--who={APP}", "--why=Sending a picture to the keyboard",
                     "sleep", "900"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.awake = False

    def _uploaded(self, _):
        if self.awake:
            self.awake.terminate()
            self.awake.wait()
        self.awake = None

    # ---- tray
    def _make_tray(self):
        self.tray = QSystemTrayIcon(theme.icon(False), self)
        self.tray.setToolTip(APP)
        m = self.tray_menu = QMenu()
        m.addAction("Show", self.show_up)
        self.tray_live = m.addAction("Live effect")
        self.tray_live.setCheckable(True)
        self.tray_live.toggled.connect(lambda on: self.live.start() if on else self.live.stop())
        self.tray_profiles = m.addMenu("Profiles")
        self.tray_clock = m.addAction("Set the clock", lambda: self.s.sync_clock())
        m.addSeparator()
        m.addAction("Quit", self.quit)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda why: why == QSystemTrayIcon.ActivationReason.Trigger and
                                    (self.hide() if self.isVisible() and self.isActiveWindow() else self.show_up()))
        self.profiles_changed()
        self.tray.show()

    def profiles_changed(self):
        if self.nav.currentRow() >= 0:
            self.tell()
        if not self.tray:
            return
        self.tray_profiles.clear()
        names = self.s.store.profiles()
        for n in names:
            self.tray_profiles.addAction(n.replace("&", "&&"), lambda n=n: self._tray_profile(n))
        self.tray_profiles.setEnabled(bool(names))

    def _tray_profile(self, name):
        if self.s.changes() or not self.s.can_write or self.s.to_confirm(("base", "macros", "settings")):
            self.show_up()                      # a question may follow
            self.go("Profiles")
        self.pages["Profiles"].use(name)

    def show_up(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    # ---- closing
    def closeEvent(self, e):
        if self.quitting:
            return e.accept()
        e.ignore()
        self.has_tray = QSystemTrayIcon.isSystemTrayAvailable()     # it may have come or gone since the start
        if self.has_tray and not self.tray:
            self._make_tray()
            self.live_changed()
        if self.has_tray and self.s.settings["close_to_tray"]:
            self.hide()
            if self.s.settings["tray_hint"]:
                self.tray.showMessage(APP, "Still running here. Use Quit to close it.")
                self.s.settings["tray_hint"] = False
                self.s.save_settings()
        else:
            self.quit()

    def quit(self):
        self.leave(True)

    def leave(self, ask):
        """First let a running write end, so that the keyboard gets all of it and the app notes what it got."""
        s = self.s
        if s.busy:
            self.leaving = ask if self.leaving is None else self.leaving and ask
            if ask:
                self.show_up()
            return self._toast(("A picture is being sent." if s.uploading else "Changes are being sent.")
                               + " The app closes when that is done.", True)
        self.leaving = None
        if ask and s.changes():
            self.show_up()
            if not common.ask(self, "Quit", "Some changes were not sent to the keyboard. Quit and lose them?", "Quit"):
                return
        s.flush()
        if ask and s.unsaved:
            self.show_up()
            what = " and ".join(UNSAVED[x] for x in s.unsaved)
            if not common.ask(self, "Quit", f"This computer could not save {what}. Is the disk full? Quit and lose that?",
                              "Quit"):
                return
        self.quitting = True
        QApplication.quit()

    def _written(self):
        if self.leaving is not None and not self.s.busy:
            QTimer.singleShot(0, lambda: self.leaving is not None and self.leave(self.leaving))

    def shut_down(self):
        self.s.worker.stop()
        QCoreApplication.sendPostedEvents()     # what the last jobs have to say, such as what was sent
        self.s.flush()
        self._uploaded(False)


def make(opener=device.connect, root=None, demo=False, autostart_file=None):
    return Window(Session(Worker(opener), root), demo, autostart_file)


def only_copy(word):
    """-> the server that later copies talk to, or None if a copy runs already (it is sent the word)."""
    root, lock = data_dir(), None
    try:
        root.mkdir(parents=True, exist_ok=True)
        lock = open(root / "app.lock", "w")
    except OSError:
        pass
    name = "f98-control-" + hashlib.sha256(str(root).encode()).hexdigest()[:12]
    for _ in range(50):
        s = QLocalSocket()
        s.connectToServer(name)
        if s.waitForConnected(300):
            s.write(word)
            s.waitForBytesWritten(300)
            return None
        if not lock:
            break
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:              # another copy is just starting
            time.sleep(.1)
    else:
        return None
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.lock = lock               # held as long as the server
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)
    return server


def main(argv=None):
    hidden, demo = os.environ.pop("F98_TRAY", "") == "1", device.fake_wanted()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("f98-control")
    app.setApplicationDisplayName(APP)
    app.setDesktopFileName("f98-control")
    app.setQuitOnLastWindowClosed(False)
    theme.install(app)
    server = None
    if not demo:                     # one copy at a time: a second start shows the first
        server = only_copy(b"tray" if hidden else b"show")
        if server is None:
            return 0
    # data_dir() is a separate one for the simulated keyboard; it must not change the real login setting either
    win = make(demo=demo, autostart_file=data_dir() / "autostart.desktop" if demo else None)
    if server:
        def knock():
            c = server.nextPendingConnection()
            c.readyRead.connect(lambda: bytes(c.readAll().data()) == b"show" and win.show_up())
            c.disconnected.connect(c.deleteLater)
        server.newConnection.connect(knock)
    win.s.worker.start()
    if win.s.settings["live_auto"]:
        win.live.start()
    if not (hidden and win.has_tray):
        win.show()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: QTimer.singleShot(0, lambda: win.leave(False)))
    app.commitDataRequest.connect(lambda manager: win.s.busy and manager.cancel())     # the session ends
    beat = QTimer()                  # lets Python see signals
    beat.start(500)
    beat.timeout.connect(lambda: None)
    code = app.exec()
    win.shut_down()
    return code
