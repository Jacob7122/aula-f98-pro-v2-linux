"""Live effects: computed here, streamed to the keys, never stored."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QListWidget, QListWidgetItem, QWidget

from .. import live
from . import common
from .board import Board
from .common import ColorButton, Level, Page, Task, button, label, panel, quiet, restyle, row, scrolled

ROLE = Qt.ItemDataRole.UserRole
NO_PREVIEW = {"music": "Press Start to listen to the sound this computer plays."}


class LivePage(Page):
    title = "Live"

    def __init__(self, session, window):
        super().__init__(session)
        self.window_, self.engine, self.on = window, None, False
        self.sample, self.begun, self.problem, self.task = None, 0.0, "", None
        self.board = Board(name="Live picture")
        self.list = QListWidget()
        self.list.setAccessibleName("Live effect")
        self.list.setFixedWidth(164)
        for key, cls in live.ENGINES.items():
            it = QListWidgetItem(cls.name)
            it.setData(ROLE, key)
            it.setToolTip(cls.description)
            self.list.addItem(it)
        box, b = panel()
        self.name, self.about = label("", "head"), label("", "dim", wrap=True)
        self.switch = button("Start", self.toggle, "main")
        self.switch.setMinimumWidth(96)
        self.note = label("", "dim", wrap=True)
        self.pick = button("Choose a picture…", self.choose)
        self.auto = QCheckBox("Start when the app starts")
        self.auto.setChecked(session.settings["live_auto"])
        self.auto.toggled.connect(self._auto)
        b.addWidget(self.name)
        b.addWidget(self.about)
        b.addLayout(row(self.switch, self.pick, self.auto))
        b.addWidget(self.note)
        self.form = QWidget()
        self.grid = QGridLayout(self.form)
        self.grid.setContentsMargins(0, 4, 0, 0)
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(7)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        b.addWidget(self.form)
        b.addStretch(1)
        low = QHBoxLayout()
        low.setSpacing(12)
        low.addWidget(self.list)
        low.addWidget(scrolled(box), 1)
        v = self.column()
        v.addWidget(self.board)
        v.addLayout(low, 1)
        self.rows = []
        self.list.currentItemChanged.connect(lambda it, _: it and self.choose_engine(it.data(ROLE)))
        session.worker.pictured.connect(self._pictured)
        session.worker.live_changed.connect(self._changed)
        self.timer = QTimer(self, interval=62)
        self.timer.timeout.connect(self._tick)
        at = list(live.ENGINES).index(session.settings["live"]) if session.settings["live"] in live.ENGINES else 1
        self.list.setCurrentRow(at)

    # ---- the engine
    @property
    def key(self):
        return self.list.currentItem().data(ROLE)

    def values(self):
        """The saved options of this engine, as far as they still make sense."""
        saved, out = self.s.settings["live_options"].get(self.key), {}
        for o in live.ENGINES[self.key].options:
            try:
                out[o.id] = o.check(saved[o.id])
            except (KeyError, TypeError, ValueError):
                out[o.id] = o.default
        return out

    @property
    def lit(self):
        """Do the keys show it? An upload and a game take them for a while."""
        return self.on and not self.s.uploading and self.s.worker.wanted is self.engine

    def _make(self):
        e = live.ENGINES[self.key](seed=int(time.time()), **self.values())
        if self.key == "picture" and getattr(self, "frames", None):
            e.set_frames(*self.frames)
        return e

    def choose_engine(self, key):
        self.s.settings["live"] = key
        self.s.save_settings()
        self.problem = ""
        if key == "picture" and not getattr(self, "frames", None) and self.s.settings["live_picture"]:
            self.choose(self.s.settings["live_picture"], quiet=True)
        self._build()
        if self.on:
            self.start()
        else:
            self._sample()
        self.refresh()

    def _sample(self):
        """A preview that only this window sees."""
        if self.sample:
            self.sample.stop()
        self.sample, self.begun, self.board.colors = None, time.monotonic(), {}
        if self.key not in NO_PREVIEW:
            self.sample = self._make()
        self.board.update()

    def start(self):
        if self.sample:
            self.sample.stop()
            self.sample = None
        self.problem, self.on = "", True
        self.engine = self._make()
        self.s.worker.play(self.engine)
        self.refresh()
        self.window_.live_changed()

    def stop(self):
        self.s.worker.play(None)
        self.on, self.engine = False, None
        self._sample()
        self.refresh()
        self.window_.live_changed()

    def toggle(self):
        self.stop() if self.on else self.start()

    def _changed(self, on, why):
        if on or not self.on or self.s.worker.wanted is not None:
            return                      # a change from one engine to the next, or stopped here
        self.problem = why
        self.on, self.engine = False, None
        self.refresh()
        self.window_.live_changed()
        if why and not self.isVisible():
            self.s.message.emit(why, True)

    def _pictured(self, frame):
        if self.on and self.isVisible():
            self.board.colors = live.to_screen(frame)
            self.board.update()

    def _tick(self):
        if self.sample and not self.on:
            try:
                t = time.monotonic() - self.begun if self.s.settings["animate"] else 3
                self.board.colors = live.to_screen(self.sample.frame(t))
                self.board.update()
            except live.LiveError as e:
                self.problem, self.sample = str(e), None
        self._note()

    # ---- options
    def _build(self):
        for w in self.rows:
            w[1].setParent(None)
            w[1].deleteLater()
        self.rows = []
        values = self.values()
        for o in live.ENGINES[self.key].options:
            if o.kind == "range":
                scale = o.step if o.min % o.step == 0 else 1
                w = Level(o.label, o.max // scale, lambda v, o=o, k=scale: f"{v * k}{o.unit}", o.min // scale, 128)
                w.set(round(values[o.id] / scale))
                w.changed.connect(lambda v, o=o, k=scale: self._set(o.id, v * k))
            elif o.kind == "toggle":
                w = QCheckBox(o.label)
                w.setChecked(values[o.id])
                w.toggled.connect(lambda v, o=o: self._set(o.id, v))
            else:
                if o.kind == "choice":
                    c = QComboBox()
                    for value, text in o.choices:
                        c.addItem(text, value)
                    c.setCurrentIndex(c.findData(values[o.id]))
                    c.setAccessibleName(o.label)
                    c.activated.connect(lambda _, c=c, o=o: self._set(o.id, c.currentData()))
                else:
                    c = ColorButton(self.s, o.label)
                    c.set(values[o.id])
                    c.changed.connect(lambda v, o=o: self._set(o.id, list(v)))
                w = QWidget()
                h = QHBoxLayout(w)
                h.setContentsMargins(0, 0, 0, 0)
                n = label(o.label)
                n.setMinimumWidth(128)
                h.addWidget(n)
                h.addWidget(c)
                h.addStretch(1)
            self.rows.append((o, w))
        self._place()

    def _place(self):
        """Two columns of the options that count now."""
        values = self.values()
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [(o, w) for o, w in self.rows if not o.when or values.get(o.when[0]) in o.when[1]]
        for o, w in self.rows:
            w.setVisible(any(w is x for _, x in shown))
        half = (len(shown) + 1) // 2
        for n, (_, w) in enumerate(shown):
            self.grid.addWidget(w, n % half, n // half)

    def _set(self, option, value):
        self.s.settings["live_options"].setdefault(self.key, {})[option] = value
        self.s.save_settings()
        for e in (self.engine, self.sample):
            if e:
                e.set(option, value)
        if self.key == "timer" and not self.on:
            self._sample()
        self._place()

    def choose(self, path=None, quiet=False):
        path = path or common.open_file(self, "Picture for the keys", "Pictures and videos (*.gif *.png *.apng *.jpg "
                                        "*.jpeg *.webp *.bmp *.mp4 *.webm *.mkv *.mov)")
        if not path:
            return
        from .. import media
        from .page_screen import SPEC

        def done(clip, error):
            if error:
                if not quiet:
                    self.problem = str(error) or "This picture could not be opened."
                    self._note()
                return
            self.frames = clip.frames, clip.durations
            self.s.settings["live_picture"] = str(path)
            self.s.save_settings()
            if self.key == "picture":
                self.problem = ""
                self.start() if self.on else self._sample()
        self.task = Task(lambda t: media.load(path, SPEC, cancelled=lambda: t.stopped), done)

    def _auto(self, on):
        self.s.settings["live_auto"] = on
        self.s.save_settings()

    # ---- display
    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start()
        if not self.on:
            self._sample()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()
        if self.sample:
            self.sample.stop()
            self.sample = None

    def _note(self):
        engine = self.engine or self.sample
        if self.problem:
            text, role = self.problem, "bad"
        elif self.on:
            here = "Shown here only, because the keyboard is not connected." if self.s.status != "ready" else \
                "Waiting until the picture is sent." if self.s.uploading else \
                "Waiting while a game has the keys." if not self.lit else "On the keyboard now. Nothing is stored."
            text, role = f"{engine.message} {here}".strip(), "dim"
        else:
            text = NO_PREVIEW.get(self.key) or "This is a preview. Press Start to show it on the keyboard."
            role = "dim"
        if self.key == "music" and "music" in common.UNCONFIRMED and not self.problem:
            text += " Not tried with real music on this keyboard yet."
        if self.note.text() != text:
            self.note.setText(text)
        restyle(self.note, role=role)

    def refresh(self):
        cls = live.ENGINES[self.key]
        self.name.setText(cls.name)
        self.about.setText(cls.description)
        self.switch.setText("Stop" if self.on else "Start")
        self.pick.setVisible(self.key == "picture")
        self._note()
