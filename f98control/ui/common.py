"""Small widgets and dialogs used by several pages."""
import os, re, threading

from PySide6.QtCore import QObject, QPoint, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from .theme import ACCENT, ICON_SIZE, LINE, glyph

# Parts whose bytes were never checked on this keyboard model. Take a name out once it is proven there,
# or empty the set, and its note disappears from the interface.
# Proven on the F98 Pro V2: effects, stored and live key colours, the clock, still pictures on the screen,
# normal-layer remaps, media keys and macros that play once.
UNCONFIRMED = {"macro_repeat", "gif_speed", "locks", "fn_toggle", "sleep", "response", "direction", "mouse", "music", "fn_layer"}

PRESETS = [("Red", (255, 0, 0)), ("Orange", (255, 128, 0)), ("Yellow", (255, 255, 0)), ("Green", (0, 255, 0)),
           ("Blue", (0, 0, 255)), ("Cyan", (0, 255, 255)), ("Magenta", (255, 0, 255)), ("White", (255, 255, 255))]


# ---------------------------------------------------------------- dialogs (one place, so tests can replace them)
def ask(parent, title, text, ok):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    yes = box.addButton(ok, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole))
    box.exec()
    return box.clickedButton() is yes


def prompt(parent, title, label, text=""):
    text, ok = QInputDialog.getText(parent, title, label, QLineEdit.EchoMode.Normal, text)
    return text.strip() if ok and text.strip() else None


def open_file(parent, title, kinds="JSON files (*.json);;All files (*)"):
    return QFileDialog.getOpenFileName(parent, title, "", kinds)[0]


def save_file(parent, title, name):
    path = QFileDialog.getSaveFileName(parent, title, name, "JSON files (*.json)")[0]
    if path and not path.endswith(".json"):
        path += ".json"         # the dialog did not ask about this name
        if os.path.exists(path) and not ask(parent, title, f"Replace the file “{os.path.basename(path)}”?", "Replace"):
            return ""
    return path


# ---------------------------------------------------------------- helpers
def label(text, role=None, wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def button(text, slot=None, role=None, tip=None, checkable=False):
    b = QPushButton(text)
    b.setCheckable(checkable)
    if role:
        b.setProperty("role", role)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if slot:
        b.clicked.connect(lambda *_: slot())
    return b


def panel(title=None):
    f = QFrame()
    f.setProperty("role", "panel")
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 10, 14, 12)
    v.setSpacing(8)
    if title:
        v.addWidget(label(title, "head"))
    return f, v


def row(*items, stretch=True):
    h = QHBoxLayout()
    h.setSpacing(8)
    for i in items:
        h.addLayout(i) if isinstance(i, QHBoxLayout) else h.addWidget(i)
    if stretch:
        h.addStretch(1)
    return h


def restyle(w, **props):
    """Set style properties and make the style sheet look at them again."""
    if any(w.property(k) != v for k, v in props.items()):
        for k, v in props.items():
            w.setProperty(k, v)
        w.style().unpolish(w)
        w.style().polish(w)


def icon_button(name, tip, slot=None, checkable=False, flat=False):
    b = QToolButton()
    b.setIcon(glyph(name))
    b.setIconSize(ICON_SIZE)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    if flat:
        b.setProperty("role", "flat")
    b.setFixedSize(34, 30)
    b.setStyleSheet("padding: 0;")
    if slot:
        b.clicked.connect(lambda *_: slot())
    return b


def unconfirmed(*parts):
    """The quiet note for features not yet proven on this model; hidden once they are."""
    w = label("Not confirmed on this keyboard yet", "note")
    w.setToolTip("Read from the keyboard's own firmware, so it should work, but nobody has tried it on a real F98 Pro V2.")
    w.setVisible(any(p in UNCONFIRMED for p in parts))
    return w


def scrolled(widget):
    a = QScrollArea()
    a.setWidgetResizable(True)
    a.setFrameShape(QFrame.Shape.NoFrame)
    a.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    a.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if not isinstance(widget, QFrame):      # a panel keeps its own background
        widget.setObjectName("scrolled")
    a.setWidget(widget)
    return a


class Segments(QFrame):
    """A row of choices, one of them on."""
    changed = Signal(int)

    def __init__(self, names, name=""):
        super().__init__()
        self.setProperty("role", "segs")
        self.setAccessibleName(name)
        h = QHBoxLayout(self)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        self.group = QButtonGroup(self)
        for i, n in enumerate(names):
            b = button(n, role="seg", checkable=True)
            self.group.addButton(b, i)
            h.addWidget(b)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.changed)

    @property
    def index(self):
        return self.group.checkedId()

    def set(self, i):
        self.group.button(i).setChecked(True)


def quiet(widget, fn, *args):
    """Call a setter without its change signal."""
    with QSignalBlocker(widget):
        fn(*args)


class Level(QWidget):
    """A labelled slider with its value."""
    changed = Signal(int)

    def __init__(self, text, top, show=str, low=0, name_width=74):
        super().__init__()
        self.show_ = show
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(low, top)
        self.slider.setPageStep(1)
        self.slider.setAccessibleName(text)
        self.value_ = QLabel(show(low))
        self.value_.setFixedWidth(52)
        name = QLabel(text)
        name.setMinimumWidth(name_width)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        for w in (name, self.slider, self.value_):
            h.addWidget(w)
        self.slider.valueChanged.connect(self._moved)

    def _moved(self, v):
        self.value_.setText(self.show_(v))
        self.changed.emit(v)

    def set(self, v):
        quiet(self.slider, self.slider.setValue, v)
        self.value_.setText(self.show_(self.slider.value()))


class HueField(QWidget):
    """Saturation and value square with a hue strip."""
    picked = Signal(QColor)

    def __init__(self):
        super().__init__()
        self.h, self.s, self.v = 0.0, 1.0, 1.0
        self.part = None
        self.setMinimumSize(112, 96)
        self.setMaximumSize(360, 230)

    def sizeHint(self):
        return QSize(190, 130)

    def set(self, c):
        if self.part:
            return
        if c.hsvHueF() >= 0:
            self.h = c.hsvHueF()
        self.s, self.v = c.hsvSaturationF(), c.valueF()
        self.update()

    def _areas(self):
        return QRectF(6, 6, self.width() - 36, self.height() - 12), QRectF(self.width() - 18, 6, 14, self.height() - 12)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.3)
        box, strip = self._areas()
        g = QLinearGradient(box.topLeft(), box.topRight())
        g.setColorAt(0, QColor("white"))
        g.setColorAt(1, QColor.fromHsvF(min(self.h, .9999), 1, 1))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(box, 5, 5)
        g = QLinearGradient(box.topLeft(), box.bottomLeft())
        g.setColorAt(0, QColor(0, 0, 0, 0))
        g.setColorAt(1, QColor(0, 0, 0))
        p.setBrush(g)
        p.drawRoundedRect(box, 5, 5)
        g = QLinearGradient(strip.topLeft(), strip.bottomLeft())
        for i in range(7):
            g.setColorAt(i / 6, QColor.fromHsvF(i / 6 % 1, 1, 1))
        p.setBrush(g)
        p.drawRoundedRect(strip, 4, 4)
        p.setBrush(Qt.BrushStyle.NoBrush)
        dot = QRectF(box.left() + self.s * box.width() - 6, box.top() + (1 - self.v) * box.height() - 6, 12, 12)
        bar = QRectF(strip.left() - 1, strip.top() + self.h * strip.height() - 3, strip.width() + 2, 6)
        for color, width in (("#000000", 3), ("#ffffff", 1.5)):
            p.setPen(QPen(QColor(color), width))
            p.drawEllipse(dot)
            p.drawRoundedRect(bar, 2, 2)
        p.end()

    def mousePressEvent(self, e):
        self.part = "hue" if e.position().x() > self.width() - 24 else "box"
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if not self.part:
            return
        box, _ = self._areas()
        x = min(1, max(0, (e.position().x() - box.left()) / box.width()))
        y = min(1, max(0, (e.position().y() - box.top()) / box.height()))
        if self.part == "hue":
            self.h = y
        else:
            self.s, self.v = x, 1 - y
        self.update()
        self.picked.emit(QColor.fromHsvF(self.h % 1, self.s, self.v))

    def mouseReleaseEvent(self, _):
        self.part = None


class Swatch(QPushButton):
    def __init__(self, tip=""):
        super().__init__()
        self.rgb = None
        self.setFixedSize(26, 26)
        self.setToolTip(tip)
        self.setAccessibleName(tip or "Empty colour")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.3)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(ACCENT), 2) if self.hasFocus() else QPen(QColor(LINE), 1))
        p.setBrush(QColor(*self.rgb) if self.rgb else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 5, 5)
        p.end()


class ColorPanel(QWidget):
    """Picker, hex, RGB, presets and the saved colours (shared through the session settings)."""
    changed = Signal(tuple)

    def __init__(self, session):
        super().__init__()
        self.session, self.rgb = session, (255, 0, 0)
        self.setMinimumHeight(148)       # below this the swatches would overlap
        self.field = HueField()
        self.field.picked.connect(lambda c: self.pick((c.red(), c.green(), c.blue())))
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        self.hex.setAccessibleName("Hex colour")
        self.hex.setFixedWidth(82)
        self.hex.editingFinished.connect(self._hex)
        self.hex.textEdited.connect(self._typed)
        self.spins = []
        form = QGridLayout()
        form.setSpacing(5)
        form.addWidget(label("Hex", "dim"), 0, 0)
        form.addWidget(self.hex, 0, 1)
        for i, n in enumerate(("Red", "Green", "Blue")):
            s = QSpinBox()
            s.setRange(0, 255)
            s.setFixedWidth(82)
            s.setAccessibleName(n)
            s.valueChanged.connect(lambda _: self.pick(tuple(x.value() for x in self.spins)))
            self.spins.append(s)
            form.addWidget(label(n, "dim"), i + 1, 0)
            form.addWidget(s, i + 1, 1)
        form.setRowStretch(4, 1)
        grid = QGridLayout()
        grid.setSpacing(3)
        for i, (n, rgb) in enumerate(PRESETS):
            b = Swatch(n)
            b.rgb = rgb
            b.clicked.connect(lambda _=0, c=rgb: self.pick(c))
            grid.addWidget(b, i // 4, i % 4)
        self.own = []
        for i in range(10):
            b = Swatch()
            b.clicked.connect(lambda _=0, b=b: b.rgb and self.pick(b.rgb))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _, i=i: self._forget(i))
            self.own.append(b)
        mine = QGridLayout()
        mine.setSpacing(3)
        for i, b in enumerate(self.own):
            mine.addWidget(b, i // 5, i % 5)
        self.add = button("Save colour", self._remember, tip="Keep this colour in the row above")
        side = QVBoxLayout()
        side.setSpacing(4)
        for x in (grid, mine):
            line = QHBoxLayout()
            line.addLayout(x)
            line.addStretch(1)
            side.addLayout(line)
        side.addWidget(self.add)
        side.addStretch(1)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        left = QVBoxLayout()
        left.addWidget(self.field, 100)
        left.addStretch(1)
        h.addLayout(left, 10)
        h.addLayout(form)
        h.addLayout(side)
        h.addStretch(1)
        self.set(self.rgb)

    def set(self, rgb):
        self.rgb = tuple(rgb)
        c = QColor(*self.rgb)
        self.field.set(c)
        if not self.hex.hasFocus():
            quiet(self.hex, self.hex.setText, c.name().upper())
        for s, v in zip(self.spins, self.rgb):
            quiet(s, s.setValue, v)
        for i, b in enumerate(self.own):
            saved = self.session.settings["swatches"]
            b.rgb = tuple(saved[i]) if i < len(saved) else None
            b.setToolTip(f"{QColor(*b.rgb).name().upper()} (right-click to remove)" if b.rgb else "Empty")
            b.setAccessibleName(f"Saved colour {QColor(*b.rgb).name().upper()}" if b.rgb else "Empty colour")
            b.update()

    def pick(self, rgb):
        self.set(rgb)
        quiet(self.hex, self.hex.setText, QColor(*self.rgb).name().upper())
        self.changed.emit(self.rgb)

    def _typed(self, text):
        """A whole colour counts at once, so that Ctrl+S cannot store the old one."""
        if re.fullmatch("#?[0-9a-fA-F]{6}", text):
            self.set(QColor("#" + text.lstrip("#")).getRgb()[:3])
            self.changed.emit(self.rgb)

    def _hex(self):
        c = QColor("#" + self.hex.text().strip().lstrip("#"))
        if c.isValid() and (c.red(), c.green(), c.blue()) != self.rgb:
            self.pick((c.red(), c.green(), c.blue()))
        else:
            self.hex.setText(QColor(*self.rgb).name().upper())

    def _remember(self):
        s = self.session.settings["swatches"]
        if list(self.rgb) not in s:
            self.session.settings["swatches"] = (s + [list(self.rgb)])[-10:]
            self.session.save_settings()
        self.set(self.rgb)

    def _forget(self, i):
        s = self.session.settings["swatches"]
        if i < len(s):
            del s[i]
            self.session.save_settings()
            self.set(self.rgb)


class GradientBar(QWidget):
    def __init__(self):
        super().__init__()
        self.stops = []
        self.setMinimumSize(60, 18)
        self.setAccessibleName("Gradient")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        g = QLinearGradient(r.topLeft(), r.topRight())
        for i, c in enumerate(self.stops):
            g.setColorAt(i / max(1, len(self.stops) - 1), QColor(*c))
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(g)
        p.drawRoundedRect(r, 5, 5)
        p.end()


class Page(QWidget):
    """One page. With a drawn keyboard, it gives that a height that leaves room for the rest."""
    title, board, share, tools = "", None, .46, None

    def __init__(self, session):
        super().__init__()
        self.s = session

    def column(self, spacing=10):
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(spacing)
        return v

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.board:
            self.board.setFixedHeight(max(190, min(self.board.heightForWidth(self.width()), int(self.height() * self.share))))

    def refresh(self):
        pass


class ColorButton(Swatch):
    """A colour that opens the picker when clicked."""
    changed = Signal(tuple)

    def __init__(self, session, name):
        super().__init__(name)
        self.setFixedSize(46, 26)
        self.session = session
        self.clicked.connect(lambda _: self.open())

    def set(self, rgb):
        self.rgb = tuple(rgb)
        self.update()

    def open(self):
        self.pop = QFrame(self, Qt.WindowType.Popup)
        self.pop.setProperty("role", "panel")
        self.pop.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        v = QVBoxLayout(self.pop)
        self.panel = ColorPanel(self.session)
        self.panel.set(self.rgb)
        self.panel.changed.connect(self._changed)
        v.addWidget(self.panel)
        self.pop.adjustSize()
        at = self.mapToGlobal(QPoint(0, self.height() + 4))
        room = self.screen().availableGeometry()
        at.setX(max(room.left(), min(at.x(), room.right() - self.pop.width())))
        if at.y() + self.pop.height() > room.bottom():
            at.setY(self.mapToGlobal(QPoint(0, 0)).y() - self.pop.height() - 4)
        self.pop.move(at)
        self.pop.show()
        self.panel.hex.setFocus()

    def _changed(self, rgb):
        self.set(rgb)
        self.changed.emit(rgb)


TASKS = set()


class Task(QObject):
    """Slow work away from the interface thread: fn(task) -> value, then done(value, error) back here."""
    progress = Signal(float)
    _end = Signal(object, object)

    def __init__(self, fn, done, progress=None):
        super().__init__()
        self.stopped, self.running, self._done, self._fn = False, True, done, fn
        TASKS.add(self)             # nobody else may hold it, and it must end on this thread
        if progress:
            self.progress.connect(progress)
        self._end.connect(self._finish)
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self):
        self.stopped = True

    def _run(self):
        try:
            value, error = self._fn(self), None
        except Exception as e:
            value, error = None, e
        try:
            self._end.emit(value, error)
        except RuntimeError:        # the window is gone
            pass

    def _finish(self, value, error):
        self.running = False
        TASKS.discard(self)
        if not self.stopped:
            self._done(value, error)
