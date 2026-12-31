"""The little screen: pictures, GIFs and videos, shown here exactly as the keyboard gets them."""
import base64, io, time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QListView,
                               QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QProgressBar, QSizePolicy, QSpinBox,
                               QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from .. import core, device, media
from . import common
from .common import ColorButton, Level, Page, Task, button, icon_button, label, panel, quiet, restyle, row, scrolled
from .theme import ACCENT, BG, DIM, EDGE, LINE, glyph

W, H = core.SCREEN_W, core.SCREEN_H
SPEC = media.ScreenSpec(W, H, core.MAX_FRAMES, device.SCREEN_DELAY_MS, 255, False, core.MIN_DELAY_UNITS)
KINDS = "Pictures and videos ({});;All files (*)".format(
    " ".join("*" + e for e in media.IMAGE_EXTENSIONS + media.VIDEO_EXTENSIONS))
FITS = [("Show all of it", "fit"), ("Fill the screen", "fill"), ("Stretch", "stretch")]


def pixmap(rgb):
    a = np.ascontiguousarray(rgb)
    return QPixmap.fromImage(QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format.Format_RGB888).copy())


def as_seen(encoded):
    """The picture that these bytes make on the keyboard."""
    return media.decode_rgb565(encoded, W, H, False)


def nice_time(s):
    s = max(1, round(s))
    return f"{s} seconds" if s < 60 else f"{s // 60} min {s % 60} s" if s % 60 else f"{s // 60} min"


class Preview(QWidget):
    dropped = Signal(str)
    moved = Signal(float, float)        # screen pixels
    zoomed = Signal(float)              # factor
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.pix, self.over, self.last, self.busy = None, False, None, ""
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Preview of the screen")
        self.setMinimumSize(W, H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        return QSize(2 * W, 2 * H)

    def area(self):
        s = min(self.width() / W, self.height() / H)
        for whole in (3, 2, 1):         # whole steps keep every pixel the same size
            if whole <= s < whole + .35:
                s = whole
        return QRectF((self.width() - W * s) / 2, (self.height() - H * s) / 2, W * s, H * s), s

    def paintEvent(self, _):
        p = QPainter(self)
        r, s = self.area()
        p.fillRect(r, QColor("#000000" if self.pix else BG))
        if self.pix:
            whole = abs(s * self.devicePixelRatioF() - round(s * self.devicePixelRatioF())) < .01
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not whole)
            p.drawPixmap(r, self.pix, QRectF(self.pix.rect()))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        hot = self.over or self.hasFocus()
        if not self.pix:
            p.setPen(QPen(QColor(ACCENT if hot else LINE), 2, Qt.PenStyle.DashLine))
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 10, 10)
            f = QFont(self.font())
            f.setPixelSize(15)
            p.setFont(f)
            p.setPen(QColor("#ebe9e4"))
            glyph("picture").paint(p, int(r.center().x() - 20), int(r.center().y() - 54), 40, 40)
            p.drawText(r.adjusted(16, 20, -16, 0), Qt.AlignmentFlag.AlignCenter, self.busy or
                       "Drop a GIF, picture or video here\nor click to choose one")
        else:
            p.setPen(QPen(QColor(ACCENT if hot else EDGE), 2 if hot else 1))
            p.drawRect(r.adjusted(.5, .5, -.5, -.5))
            if self.busy:
                p.fillRect(QRectF(r.left(), r.bottom() - 26, r.width(), 26), QColor(0, 0, 0, 190))
                p.setPen(QColor("#ffffff"))
                p.drawText(QRectF(r.left(), r.bottom() - 26, r.width(), 26), Qt.AlignmentFlag.AlignCenter, self.busy)
        p.end()

    def _file(self, e):
        urls = e.mimeData().urls()
        return urls[0].toLocalFile() if urls and urls[0].isLocalFile() else ""

    def dragEnterEvent(self, e):
        if self._file(e):
            self.over = True
            e.acceptProposedAction()
            self.update()

    def dragLeaveEvent(self, _):
        self.over = False
        self.update()

    def dropEvent(self, e):
        self.over = False
        self.update()
        self.dropped.emit(self._file(e))

    def mousePressEvent(self, e):
        self.last = e.position()
        if not self.pix:
            self.clicked.emit()

    def mouseMoveEvent(self, e):
        if self.last is not None and self.pix:
            d, s = e.position() - self.last, self.area()[1]
            self.last = e.position()
            self.moved.emit(d.x() / s, d.y() / s)

    def mouseReleaseEvent(self, _):
        self.last = None

    def wheelEvent(self, e):
        if self.pix:
            self.zoomed.emit(1.0015 ** e.angleDelta().y())
            e.accept()

    def keyPressEvent(self, e):
        k = Qt.Key
        far = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        move = {k.Key_Left: (-1, 0), k.Key_Right: (1, 0), k.Key_Up: (0, -1), k.Key_Down: (0, 1)}.get(e.key())
        if not self.pix and e.key() in (k.Key_Return, k.Key_Enter, k.Key_Space):
            self.clicked.emit()
        elif self.pix and move:
            self.moved.emit(move[0] * far, move[1] * far)
        elif self.pix and e.key() in (k.Key_Plus, k.Key_Equal, k.Key_Minus):
            self.zoomed.emit(1 / 1.1 if e.key() == k.Key_Minus else 1.1)
        else:
            super().keyPressEvent(e)


class TrimBar(QWidget):
    """Small pictures of the clip with a handle at each end."""
    changed = Signal(float, float)      # ms
    PAD = 9

    def __init__(self):
        super().__init__()
        self.total, self.start, self.end, self.at, self.thumbs, self.grab = 1.0, 0.0, 1.0, 0.0, [], None
        self.setFixedHeight(44)
        self.setMinimumWidth(200)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Trim: arrow keys move the start, Shift and arrow keys the end")
        self.setToolTip("Drag the ends to cut the clip")

    def load(self, clip):
        self.total, self.start, self.end, self.thumbs = max(1, clip.total_ms), 0.0, max(1, clip.total_ms), []
        ends = np.cumsum(clip.durations)
        for n in range(12):
            i = min(len(clip.frames) - 1, int(np.searchsorted(ends, (n + .5) / 12 * self.total, "right")))
            f = clip.frames[i]
            step = max(1, min(f.shape[:2]) // 80)
            self.thumbs.append(pixmap(f[::step, ::step, :3].copy()))
        self.update()

    def set(self, start, end):
        self.start, self.end = start, end
        self.update()

    def _x(self, ms):
        return self.PAD + ms / self.total * (self.width() - 2 * self.PAD)

    def _ms(self, x):
        return max(0.0, min(self.total, (x - self.PAD) / (self.width() - 2 * self.PAD) * self.total))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        full = QRectF(self.PAD, 4, self.width() - 2 * self.PAD, self.height() - 8)
        w = full.width() / max(1, len(self.thumbs))
        for i, t in enumerate(self.thumbs):
            box = QRectF(full.left() + i * w, full.top(), w, full.height())
            want = box.width() / box.height()
            tw, th = t.width(), t.height()
            src = QRectF((tw - th * want) / 2, 0, th * want, th) if tw / th > want else \
                QRectF(0, (th - tw / want) / 2, tw, tw / want)
            p.drawPixmap(box, t, src)
        a, b = self._x(self.start), self._x(self.end)
        shade = QColor(10, 11, 13, 190)
        p.fillRect(QRectF(full.left(), full.top(), a - full.left(), full.height()), shade)
        p.fillRect(QRectF(b, full.top(), full.right() - b, full.height()), shade)
        on = QColor(ACCENT if self.isEnabled() else DIM)
        p.setPen(QPen(on, 2))
        p.drawLine(QPointF(a, 4), QPointF(b, 4))
        p.drawLine(QPointF(a, self.height() - 4), QPointF(b, self.height() - 4))
        p.setPen(QPen(QColor("#ffffff"), 1) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(on)
        p.drawRoundedRect(QRectF(a - 8, 2, 8, self.height() - 4), 3, 3)
        p.drawRoundedRect(QRectF(b, 2, 8, self.height() - 4), 3, 3)
        if self.start <= self.at <= self.end:
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.drawLine(QPointF(self._x(self.at), 4), QPointF(self._x(self.at), self.height() - 4))
        p.end()

    def _move(self, start, end):
        gap = min(self.total, 20)
        if self.grab == "end":
            end = min(self.total, max(end, start + gap))
        else:
            start = max(0.0, min(start, end - gap))
        self.set(start, end)
        self.changed.emit(self.start, self.end)

    def mousePressEvent(self, e):
        x = e.position().x()
        self.grab = "start" if abs(x - self._x(self.start)) < abs(x - self._x(self.end)) else "end"
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self.grab:
            ms = self._ms(e.position().x())
            self._move(ms if self.grab == "start" else self.start, ms if self.grab == "end" else self.end)

    def mouseReleaseEvent(self, _):
        self.grab = None

    def keyPressEvent(self, e):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(e.key(), 0) * self.total / 100
        if not step:
            return super().keyPressEvent(e)
        end = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.grab = "end" if end else "start"
        self._move(self.start + (0 if end else step), self.end + (step if end else 0))
        self.grab = None


class Library(QDialog):
    """Saved clips."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.store = page, page.s.store
        self.setWindowTitle("Saved clips")
        self.resize(640, 430)
        self.list = QListWidget()
        self.list.setAccessibleName("Saved clips")
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setIconSize(QSize(160, 90))
        self.list.setGridSize(QSize(186, 142))
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setWordWrap(True)
        self.empty = label("Nothing saved yet. Open a picture and use “Save to library”.", "dim", wrap=True)
        self.bad = label("", "bad", wrap=True)
        self.use = button("Open", self.open_, "main")
        self.gone = button("Delete…", self.delete)
        self.list.itemActivated.connect(lambda _: self.open_())
        self.list.itemSelectionChanged.connect(self._buttons)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 16)
        v.addWidget(self.empty)
        v.addWidget(self.bad)
        v.addWidget(self.list, 1)
        line = row(self.use, self.gone)
        line.addWidget(button("Close", self.reject))
        v.addLayout(line)
        self.fill()

    def fill(self):
        self.list.clear()
        clips = self.store.clips()
        bad = self.page.window_.troubles()
        self.bad.setText(bad or self.bad.text())
        self.bad.setVisible(bool(self.bad.text()))
        for c in clips:
            pm = QPixmap()
            try:
                pm.loadFromData(base64.b64decode(str(c.meta.get("thumb", ""))))
            except ValueError:
                pass
            it = QListWidgetItem(QIcon(pm), f"{c.name}\n{c.frames} frame{'s' * (c.frames != 1)}")
            it.setData(Qt.ItemDataRole.UserRole, c.name)
            self.list.addItem(it)
        self.empty.setVisible(not clips)
        self.list.setVisible(bool(clips))
        if clips:
            self.list.setCurrentRow(0)
        self._buttons()

    def chosen(self):
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _buttons(self):
        for b in (self.use, self.gone):
            b.setEnabled(self.chosen() is not None)

    def open_(self):
        if self.chosen() and self.page.open_saved(self.chosen()):
            self.accept()

    def delete(self):
        name = self.chosen()
        if common.ask(self, "Delete clip", f"Delete “{name}” from this computer? This cannot be undone.", "Delete"):
            self.store.delete_clip(name)
            self.fill()


class ScreenPage(Page):
    title = "Screen"

    def __init__(self, session, window):
        super().__init__(session)
        self.window_ = window
        self.clip, self.name, self.edit, self.filling = None, "", media.Edit(), False
        self.encoded, self.delays, self.pictures, self.at, self.playing = [], [], {}, 0, True
        self.loader = self.maker = None
        self.version, self.quick_wanted, self.quick_busy = 0, False, False
        self.pages_done = 0, 1
        self.begun = 0.0

        self.tools = QWidget()
        t = QHBoxLayout(self.tools)
        t.setContentsMargins(0, 0, 0, 0)
        self.open_b = button("Open…", self.choose, tip="Open a GIF, picture or video")
        self.built = button("Built-in…", tip="Animations made by this app")
        m = QMenu(self.built)
        for key, (name, _) in media.builtin.GENERATORS.items():
            m.addAction(name, lambda key=key: self.built_in(key))
        self.built.setMenu(m)
        self.lib = button("Library…", lambda: Library(self).exec(), tip="Clips saved on this computer")
        for w in (self.open_b, self.built, self.lib):
            t.addWidget(w)

        left, l = panel()
        l.setContentsMargins(11, 11, 11, 11)
        self.view = Preview()
        self.view.dropped.connect(self.load)
        self.view.clicked.connect(self.choose)
        self.view.moved.connect(self._pan)
        self.view.zoomed.connect(self._wheel)
        self.play_b = icon_button("pause", "Play or pause", self._play)
        self.trim = TrimBar()
        self.trim.changed.connect(self._trimmed)
        self.line = QWidget()
        h = QHBoxLayout(self.line)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.play_b)
        h.addWidget(self.trim, 1)
        self.info, self.speed_note = label("", wrap=True), common.unconfirmed("gif_speed")
        self.speed_note.setText("The playing speed on this keyboard is not confirmed yet")
        self.send = button("Send to the keyboard…", self.upload, "main")
        self.keep = button("Save to library…", self.save_clip)
        l.addWidget(self.view, 1)
        l.addWidget(self.line)
        l.addWidget(self.info)
        l.addWidget(self.speed_note)
        ready = QWidget()
        r = QVBoxLayout(ready)
        r.setContentsMargins(0, 0, 0, 0)
        r.addLayout(row(self.send, self.keep))
        r.addStretch(1)
        sending = QWidget()
        g = QVBoxLayout(sending)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(4)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName("Sending")
        self.count = label("")
        g.addWidget(self.bar)
        g.addLayout(row(self.count, label("Do not unplug the keyboard. This cannot be stopped.", "warn")))
        self.foot = QStackedWidget()
        self.foot.addWidget(ready)
        self.foot.addWidget(sending)
        self.foot.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        l.addWidget(self.foot)

        clock, c = panel()
        c.setContentsMargins(11, 8, 11, 8)
        self.set_clock = button("Set the clock", lambda: self.s.sync_clock(), tip="Give the keyboard this computer's time")
        self.auto = QCheckBox("Keep it right by itself")
        self.auto.setToolTip("Sets the clock when the keyboard is connected, and every 30 minutes")
        self.auto.setChecked(session.settings["auto_clock"])
        self.auto.toggled.connect(self._auto)
        c.addLayout(row(label("Clock", "head"), self.set_clock, self.auto))
        side = QVBoxLayout()
        side.setSpacing(12)
        side.addWidget(left, 1)
        side.addWidget(clock)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setStyleSheet("QTabBar::tab { padding: 6px 9px; }")
        for name, page in (("Picture", self._picture_tab()), ("Colour", self._colour_tab()), ("Time", self._time_tab()),
                           ("Text", self._text_tab())):
            self.tabs.addTab(scrolled(page), name)
        right, d = panel()
        d.setContentsMargins(11, 8, 11, 11)
        d.addWidget(self.tabs, 1)
        self.reset = button("Reset all changes", self._reset)
        d.addLayout(row(self.reset))
        right.setFixedWidth(280)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addLayout(side, 1)
        h.addWidget(right)

        self.later = QTimer(self, singleShot=True, interval=180)
        self.later.timeout.connect(self._render)
        self.beat = QTimer(self, singleShot=True)
        self.beat.timeout.connect(self._next)
        session.worker.progress.connect(self._progress)
        session.uploaded.connect(self._uploaded)
        self._fill()
        self._show_state()

    # ---- the tabs
    def _form(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 6, 0)
        v.setSpacing(9)
        return w, v

    def _level(self, name, field, low, high, scale=100, show=lambda v: f"{v}%"):
        w = Level(name, high, show, low, 70)
        w.changed.connect(lambda v: self._set(**{field: v / scale}))
        return w

    def _picture_tab(self):
        w, v = self._form()
        self.fit = QComboBox()
        self.fit.setAccessibleName("Size")
        for n, d in FITS:
            self.fit.addItem(n, d)
        self.fit.activated.connect(lambda _: self._set(fit=self.fit.currentData(), zoom=1.0, pan_x=0.0, pan_y=0.0))
        self.zoom = self._level("Zoom", "zoom", 25, 600)
        self.back = ColorButton(self.s, "Background colour")
        self.back.changed.connect(lambda c: self._set(background=QColor(*c).name()))
        self.flip_h = icon_button("flip_h", "Mirror left and right", lambda: self._set(flip_h=self.flip_h.isChecked()), True)
        self.flip_v = icon_button("flip_v", "Mirror top and bottom", lambda: self._set(flip_v=self.flip_v.isChecked()), True)
        v.addLayout(row(label("Size"), self.fit))
        v.addWidget(self.zoom)
        v.addWidget(label("Drag the picture to move it and scroll to zoom. What is outside gets cropped. The arrow keys, + "
                          "and - work too.", "dim", wrap=True))
        v.addLayout(row(button("Centre", lambda: self._set(pan_x=0.0, pan_y=0.0)),
                        button("No zoom", lambda: self._set(zoom=1.0, pan_x=0.0, pan_y=0.0))))
        v.addLayout(row(label("Turn"), icon_button("left", "Turn left", lambda: self._turn(-90)),
                        icon_button("right", "Turn right", lambda: self._turn(90)), self.flip_h, self.flip_v))
        v.addLayout(row(label("Background"), self.back))
        v.addStretch(1)
        return w

    def _colour_tab(self):
        w, v = self._form()
        self.levels = {n: self._level(t, n, 0, 200) for n, t in
                       (("brightness", "Brightness"), ("contrast", "Contrast"), ("saturation", "Saturation"))}
        self.levels["gamma"] = Level("Midtones", 200, lambda x: f"{x}%", 50, 70)
        self.levels["gamma"].changed.connect(lambda x: self._set(gamma=x / 100))
        for x in self.levels.values():
            v.addWidget(x)
        self.dither = QCheckBox("Smooth colour steps")
        self.dither.setToolTip("Mixes neighbouring pixels, because the screen has only 65,536 colours")
        self.dither.toggled.connect(lambda x: self._set(dither=x))
        v.addWidget(self.dither)
        v.addStretch(1)
        return w

    def _time_tab(self):
        w, v = self._form()
        self.speed = self._level("Speed", "speed", 25, 400)
        self.t0, self.t1 = QDoubleSpinBox(), QDoubleSpinBox()
        for s, n in ((self.t0, "Start"), (self.t1, "End")):
            s.setDecimals(2)
            s.setSingleStep(.1)
            s.setSuffix(" s")
            s.setAccessibleName(n)
            s.setKeyboardTracking(False)
            s.valueChanged.connect(lambda _: self._times())
        self.reverse, self.pong = QCheckBox("Play backwards"), QCheckBox("Play forwards, then backwards")
        self.reverse.toggled.connect(lambda x: self._set(reverse=x))
        self.pong.toggled.connect(lambda x: self._set(ping_pong=x))
        self.most = QSpinBox()
        self.most.setRange(1, core.MAX_FRAMES)
        self.most.setAccessibleName("Most frames")
        self.most.setKeyboardTracking(False)
        self.most.valueChanged.connect(lambda x: self._set(max_frames=None if x == core.MAX_FRAMES else x))
        v.addWidget(self.speed)
        f = QFormLayout()
        f.addRow("From", self.t0)
        f.addRow("To", self.t1)
        f.addRow("Most frames", self.most)
        v.addLayout(f)
        v.addWidget(self.reverse)
        v.addWidget(self.pong)
        v.addWidget(label(f"The screen holds {core.MAX_FRAMES} frames. A longer clip keeps its length and plays with fewer "
                          "frames. Fewer frames are also faster to send.", "dim", wrap=True))
        v.addStretch(1)
        return w

    def _text_tab(self):
        w, v = self._form()
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Text on the picture")
        self.text.setAccessibleName("Text")
        self.text.setTabChangesFocus(True)
        self.text.setFixedHeight(58)
        self.text.textChanged.connect(lambda: self._text(text=self.text.toPlainText()))
        self.size_ = Level("Size", 80, lambda x: f"{x}%", 6, 70)
        self.size_.changed.connect(lambda x: self._text(size=float(x)))
        self.tx, self.ty = Level("Across", 100, lambda x: f"{x}%", 0, 70), Level("Down", 100, lambda x: f"{x}%", 0, 70)
        self.tx.changed.connect(lambda x: self._text(x=x / 100))
        self.ty.changed.connect(lambda x: self._text(y=x / 100))
        self.ink, self.rim = ColorButton(self.s, "Text colour"), ColorButton(self.s, "Outline colour")
        self.ink.changed.connect(lambda c: self._text(colour=QColor(*c).name()))
        self.rim.changed.connect(lambda c: self._text(outline_colour=QColor(*c).name()))
        self.rim_w = Level("Outline", 6, lambda x: f"{x} px", 0, 70)
        self.rim_w.changed.connect(lambda x: self._text(outline=float(x)))
        for x in (self.text, self.size_, self.tx, self.ty, self.rim_w):
            v.addWidget(x)
        v.addLayout(row(label("Text"), self.ink, label("Outline"), self.rim))
        v.addStretch(1)
        return w

    # ---- opening
    def choose(self):
        path = common.open_file(self, "Open a GIF, picture or video", KINDS)
        if path:
            self.load(path)

    def _stop_loading(self):
        if self.loader and self.loader.running:
            self.loader.cancel()

    def load(self, path):
        if path:
            self._load(lambda t: media.load(path, SPEC, t.progress.emit, lambda: t.stopped))

    def built_in(self, key):
        self._load(lambda t: media.builtin.generate(key, SPEC))

    def _load(self, fn):
        if self.s.uploading:
            return
        self._stop_loading()
        self.view.busy = "Opening…"
        self.view.update()

        def progress(x):
            if self.loader and self.loader.running:
                self.view.busy = f"Opening… {round(x * 100)}%"
                self.view.update()

        def done(clip, error):
            self.view.busy = ""
            self.view.update()
            if error:
                known = isinstance(error, media.MediaError)
                return self.s.message.emit(str(error) if known else "This file could not be opened.", True)
            self.use(clip, clip.name)
        self.loader = Task(fn, done, progress)

    def open_saved(self, name):
        try:
            frames, delays = self.s.store.load_clip(name)
        except (ValueError, OSError) as e:
            self.s.message.emit(str(e), True)
            return False
        self.use(media.Clip([as_seen(f) for f in frames], [d * SPEC.delay_unit_ms for d in delays], name, (W, H),
                            len(frames)), name)
        return True

    def use(self, clip, name):
        self.clip, self.name, self.edit = clip, name, media.Edit()
        if (clip.source_size[0] or W) * H != (clip.source_size[1] or H) * W and clip.source_size[0] >= W:
            self.edit.fit = "fill"
        self.encoded, self.delays, self.pictures, self.at = [], [], {}, 0
        self.trim.load(clip)
        self._fill()
        self._edited(now=True)

    # ---- editing
    def _set(self, **values):
        if self.filling or not self.clip:
            return
        for k, v in values.items():
            setattr(self.edit, k, v)
        self._fill()
        self._edited()

    def _text(self, **values):
        if self.filling or not self.clip:
            return
        t = self.edit.text or media.TextOverlay()
        for k, v in values.items():
            setattr(t, k, v)
        self.edit.text = t
        self._edited()

    def _reset(self):
        fit = self.edit.fit
        self.edit = media.Edit(fit=fit)
        self._fill()
        self._edited()

    def _turn(self, by):
        self._set(rotate=(self.edit.rotate + by) % 360, pan_x=0.0, pan_y=0.0)

    def _size(self):
        """The whole picture on the screen, in screen pixels, as the renderer sees it."""
        h, w = self.clip.frames[0].shape[:2]
        if self.edit.rotate % 180:
            w, h = h, w
        sx, sy = W / w, H / h
        if self.edit.fit != "stretch":
            sx = sy = (min if self.edit.fit == "fit" else max)(sx, sy)
        return w * sx * self.edit.zoom, h * sy * self.edit.zoom

    def _pan(self, dx, dy):
        if not self.clip or self.s.uploading:
            return
        w, h = self._size()
        go = lambda pan, d, size, room: pan if abs(room - size) < 1 else max(-1.0, min(1.0, pan + 2 * d / (room - size)))
        self._set(pan_x=go(self.edit.pan_x, dx, w, W), pan_y=go(self.edit.pan_y, dy, h, H))

    def _wheel(self, by):
        if self.clip and not self.s.uploading:
            self._set(zoom=max(.25, min(6.0, self.edit.zoom * by)))

    def _trimmed(self, start, end):
        whole = end >= self.trim.total - 1
        self._set(trim_start_ms=start, trim_end_ms=None if whole else end)

    def _times(self):
        if not self.filling and self.clip:
            start = min(self.t0.value() * 1000, self.trim.total - 20)
            end = max(self.t1.value() * 1000, start + 20)
            self.trim.set(max(0, start), min(end, self.trim.total))
            self._trimmed(self.trim.start, self.trim.end)

    def _fill(self):
        """Show the edit in the controls."""
        e, t = self.edit, self.edit.text or media.TextOverlay()
        total = self.trim.total
        self.filling = True
        self.fit.setCurrentIndex(self.fit.findData(e.fit))
        self.zoom.set(round(e.zoom * 100))
        self.back.set(QColor(e.background).getRgb()[:3])
        self.flip_h.setChecked(e.flip_h)
        self.flip_v.setChecked(e.flip_v)
        for n, w in self.levels.items():
            w.set(round(getattr(e, n) * 100))
        self.dither.setChecked(e.dither)
        self.speed.set(round(e.speed * 100))
        end = total if e.trim_end_ms is None else e.trim_end_ms
        for s, v in ((self.t0, e.trim_start_ms), (self.t1, end)):
            s.setRange(0, total / 1000)
            s.setValue(v / 1000)
        self.trim.set(e.trim_start_ms, end)
        self.reverse.setChecked(e.reverse)
        self.pong.setChecked(e.ping_pong)
        self.most.setValue(e.max_frames or core.MAX_FRAMES)
        if self.text.toPlainText() != t.text:
            self.text.setPlainText(t.text)
        self.size_.set(round(t.size))
        self.tx.set(round(t.x * 100))
        self.ty.set(round(t.y * 100))
        self.rim_w.set(round(t.outline))
        self.ink.set(QColor(t.colour).getRgb()[:3])
        self.rim.set(QColor(t.outline_colour).getRgb()[:3])
        self.filling = False

    # ---- rendering, in the background
    def _edited(self, now=False):
        self.version += 1
        if self.maker:
            self.maker.cancel()
        self.beat.stop()
        self.encoded = []
        self._quick()
        self.later.start(0 if now else 180)
        self._show_state()

    def _quick(self):
        """One finished frame at once; the rest follows."""
        if self.quick_busy:
            self.quick_wanted = True
            return
        self.quick_busy, self.quick_wanted = True, False
        clip, edit, at = self.clip, self.edit.cleaned(), self.trim.at
        at = max(edit.trim_start_ms, min(at, edit.trim_end_ms or clip.total_ms))

        def done(rgb, error):
            self.quick_busy = False
            if error is None and not self.encoded:
                self.view.pix = pixmap(rgb)
                self.view.update()
            if self.quick_wanted:
                self._quick()
        Task(lambda t: as_seen(media.encode_rgb565(media.render_frame(clip, edit, SPEC, at), False)), done)

    def _render(self):
        clip, edit, version = self.clip, self.edit.cleaned(), self.version
        self.view.busy = "Preparing…" if clip.animated else ""

        def work(t):
            r = media.render(clip, edit, SPEC, cancelled=lambda: t.stopped or version != self.version)
            return [media.encode_rgb565(f, False) for f in r.frames], r.delays

        def done(value, error):
            if version != self.version:
                return
            self.view.busy = ""
            if error:
                self.s.message.emit(str(error) or "The picture could not be prepared.", True)
                return self._show_state()
            self.encoded, self.delays = value
            self.pictures, self.at = {}, 0
            self._draw()
            self._show_state()
            self._schedule()
        self.maker = Task(work, done)

    def _draw(self):
        if self.at not in self.pictures:
            self.pictures[self.at] = pixmap(as_seen(self.encoded[self.at]))
        self.view.pix = self.pictures[self.at]
        self.view.update()
        e, clip = self.edit, self.clip      # where in the clip this is, roughly
        share = sum(self.delays[:self.at]) / max(1, sum(self.delays))
        if e.ping_pong:
            share = 1 - abs(2 * share - 1)
        end = clip.total_ms if e.trim_end_ms is None else e.trim_end_ms
        self.trim.at = e.trim_start_ms + (1 - share if e.reverse else share) * (end - e.trim_start_ms)
        self.trim.update()

    def _schedule(self):
        if self.playing and len(self.encoded) > 1 and self.isVisible():
            self.beat.start(max(10, round(self.delays[self.at] * SPEC.delay_unit_ms)))

    def _next(self):
        if self.encoded:
            self.at = (self.at + 1) % len(self.encoded)
            self._draw()
            self._schedule()

    def _play(self):
        self.playing = not self.playing
        self.play_b.setIcon(glyph("pause" if self.playing else "play"))
        self.beat.stop()
        self._schedule()

    def showEvent(self, e):
        super().showEvent(e)
        if self.encoded:
            self._schedule()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.beat.stop()

    # ---- library and upload
    def save_clip(self):
        name = common.prompt(self, "Save to library", "Name", self.name.rsplit(".", 1)[0][:60])
        if not name or not self.encoded:
            return
        if any(c.name == name for c in self.s.store.clips()) and not common.ask(
                self, "Save to library", f"Replace the clip “{name}”?", "Replace"):
            return
        from PIL import Image
        out = io.BytesIO()
        Image.fromarray(as_seen(self.encoded[0])).resize((160, 90)).save(out, "PNG")
        try:
            self.s.store.save_clip(name, self.encoded, self.delays, {"thumb": base64.b64encode(out.getvalue()).decode()})
        except (ValueError, OSError) as e:
            return self.s.message.emit(f"Could not save the clip: {e}", True)
        self.name = name
        self.s.message.emit(f"Saved “{name}” to the library.", False)

    def upload(self):
        if not self.encoded or not self.s.can_write:
            return
        if self.s.first:
            return self.s.message.emit(device.SCREEN_BLOCKED, True)
        frames, delays, name = list(self.encoded), list(self.delays), self.name
        took = nice_time(device.upload_seconds(len(frames)))
        text = (f"This takes about {took} and cannot be stopped once it starts.\n\nDo not unplug the keyboard, and do not "
                "turn off or suspend the computer, until it is done. It replaces the picture that is on the keyboard now.")
        if common.ask(self, "Send to the keyboard", text, "Send"):
            self.begun, self.pages_done = time.monotonic(), (0, core.screen_pages(len(frames)))
            if self.s.upload(frames, delays, name):
                self._progress(*self.pages_done)
                self._show_state()

    def _progress(self, done, total):
        self.pages_done = done, total
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        per = (time.monotonic() - self.begun) / done if done > 4 else device.PAGE_SECONDS
        self.count.setText(f"{done * 100 // total}%, about {nice_time((total - done) * per)} left" if done < total else
                           "Finishing…")

    def _uploaded(self, _):
        self._show_state()

    def _auto(self, on):
        self.s.settings["auto_clock"] = on
        self.s.save_settings()
        if on:
            self.s.sync_clock(quiet=True)

    # ---- display
    def _show_state(self):
        clip, n, up = self.clip, len(self.encoded), self.s.uploading
        moving = bool(clip and clip.animated)
        self.line.setVisible(moving)
        self.trim.setEnabled(not up)
        self.tabs.setEnabled(bool(clip) and not up)
        self.tabs.setTabEnabled(2, moving)
        self.tools.setEnabled(not up)
        self.reset.setEnabled(bool(clip) and not up)
        self.keep.setEnabled(n > 0)
        self.send.setEnabled(n > 0 and self.s.can_write)
        self.foot.setCurrentIndex(int(up))
        self.speed_note.setVisible(moving and "gif_speed" in common.UNCONFIRMED)
        if not clip:
            last = self.s.settings["last_screen"]
            self.info.setText(f"Sent last from this app: {last}" if last else "The keyboard's screen has 240 x 135 pixels.")
            restyle(self.info, role="dim")
            return
        restyle(self.info, role="")
        if not n:
            return self.info.setText("Preparing…")
        text = f"{n} frame{'s' * (n != 1)}" + (f" of {core.MAX_FRAMES}" if moving else "")
        if moving:
            text += f", {sum(self.delays) * SPEC.delay_unit_ms / 1000:.1f} s long"
        text += f". Sending takes about {nice_time(device.upload_seconds(n))}."
        if clip.source_frames > n and moving:
            text += f" The file has {clip.source_frames} frames."
        self.info.setText(text)

    def refresh(self):
        self.set_clock.setEnabled(self.s.status == "ready" and not self.s.uploading)
        self._show_state()
