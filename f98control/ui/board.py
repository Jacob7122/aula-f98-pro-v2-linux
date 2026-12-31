"""The drawn keyboard."""
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .. import core
from .keymap import hid_of
from .theme import ACCENT, DIM, EDGE, FAINT, LINE, PANEL, RAISED, SOFT, TEXT

W = max(k.x + k.w for k in core.KEYS)
H = max(k.y + k.h for k in core.KEYS)
PAD = 12
SCREEN = QRectF(573, 0, 62, 35)     # 240:135, where the real one sits
KNOB = QPointF(694, 17)
LEGEND = {"up": "↑", "down": "↓", "left": "←", "right": "→"}
BY_USAGE = {k.usage: k for k in core.KEYS if k.usage}


def row_of(key):
    """All keys of the row that this key is in, left to right."""
    y = key.y + 15
    return [k for k in core.KEYS if k.y - 8 <= y <= k.y + min(k.h, 31) + 8]


class Board(QWidget):
    """mode: "none" (picture only), "one" key, "many" (drag and Ctrl+click) or "paint" (strokes go to the page)."""
    selected_changed = Signal()
    stroke = Signal(str, object, object, object)     # press / move / release, key or None, place, mouse button
    menu = Signal(object, object)                    # key, global place

    def __init__(self, mode="none", name="Keyboard"):
        super().__init__()
        self.mode = mode
        self.colors = {}        # index -> (r, g, b)
        self.notes = {}         # index -> small text under the legend
        self.tips = {}          # index -> longer text for the tooltip
        self.marked = set()     # keys with a change mark
        self.locked = {}        # index -> why it cannot be edited
        self.selected = set()
        self.screen = None      # QPixmap shown on the little screen
        self.line = None        # (from, to) of a gradient being drawn, in widget pixels
        self.cursor = core.KEYS[0]
        self.drag = None
        self.before, self.hit = set(), set()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMouseTracking(True)
        self.setAccessibleName(name)
        if mode != "none":
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self):
        return QSize(860, 312)

    def minimumSizeHint(self):
        return QSize(560, 208)

    def heightForWidth(self, w):
        return min(400, int((w - 2 * PAD) / W * H) + 2 * PAD)

    def geometry_(self):
        s = min((self.width() - 2 * PAD) / W, (self.height() - 2 * PAD) / H)
        return s, (self.width() - s * W) / 2, (self.height() - s * H) / 2

    def place(self, r):
        s, ox, oy = self.geometry_()
        return QRectF(ox + r.x() * s, oy + r.y() * s, r.width() * s, r.height() * s)

    def key_rect(self, k):
        return self.place(QRectF(k.x, k.y, k.w, k.h)).adjusted(-.6, -.6, .6, .6)

    def key_at(self, pos):
        return next((k for k in core.KEYS if self.key_rect(k).contains(QPointF(pos))), None)

    def set_selected(self, keys):
        keys = set(keys)
        if keys != self.selected:
            self.selected = keys
            self.selected_changed.emit()
        self.update()

    def set_mode(self, mode):
        self.mode, self.drag, self.line = mode, None, None
        self.setCursor(Qt.CursorShape.CrossCursor if mode == "paint" else Qt.CursorShape.ArrowCursor)
        self.update()

    # ---- painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, ox, oy = self.geometry_()
        case = QRectF(ox - PAD + 1, oy - PAD + 1, s * W + 2 * PAD - 2, s * H + 2 * PAD - 2)
        shade = QLinearGradient(case.topLeft(), case.bottomLeft())
        shade.setColorAt(0, QColor("#22262d"))
        shade.setColorAt(1, QColor(PANEL))
        p.setPen(QPen(QColor(EDGE), 1))
        p.setBrush(shade)
        p.drawRoundedRect(case, 12, 12)
        if not self.isEnabled():
            p.setOpacity(.5)
        self._extras(p, s)
        big, small = QFont(self.font()), QFont(self.font())
        big.setPixelSize(max(9, int(s * 11.5)))
        small.setPixelSize(max(8, int(s * 8.6)))
        for k in core.KEYS:
            self._key(p, k, big, small)
        if self.drag and self.mode == "many" and self.drag[0] != self.drag[1]:
            p.setPen(QPen(QColor(ACCENT), 1))
            p.setBrush(QColor(242, 179, 93, 40))
            p.drawRect(QRectF(*self.drag).normalized())
        if self.line:
            for c, w in (("#000000", 5), ("#ffffff", 2)):
                p.setPen(QPen(QColor(c), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.setBrush(QColor(c))
                p.drawLine(*self.line)
                for q in self.line:
                    p.drawEllipse(q, 3, 3)
        p.end()

    def _extras(self, p, s):
        """The little screen and the knob; neither is a key."""
        r = self.place(SCREEN)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor("#08090b"))
        p.drawRoundedRect(r, 4, 4)
        if self.screen:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(r.adjusted(2, 2, -2, -2), self.screen, QRectF(self.screen.rect()))
        c = self.place(QRectF(KNOB, KNOB)).topLeft()
        shade = QLinearGradient(c - QPointF(0, 16 * s), c + QPointF(0, 16 * s))
        shade.setColorAt(0, QColor("#4a505c"))
        shade.setColorAt(1, QColor("#23262d"))
        p.setBrush(shade)
        p.drawEllipse(c, 16 * s, 16 * s)
        p.setBrush(QColor(RAISED))
        p.drawEllipse(c, 11 * s, 11 * s)

    def _key(self, p, k, big, small):
        i, r = k.index, self.key_rect(k)
        rgb = self.colors.get(i)
        lit = rgb is not None and any(rgb)
        sel, locked = i in self.selected, i in self.locked
        p.setPen(Qt.PenStyle.NoPen)
        if lit:                                 # the light around the cap, then a softer face
            c = QColor(*rgb)
            p.setBrush(c)
            p.drawRoundedRect(r, 5, 5)
            cap = r.adjusted(2, 1.6, -2, -3.4)
            m = lambda v, b: int(b + (v - b) * .13)
            p.setBrush(QColor(SOFT) if sel else QColor(m(rgb[0], 34), m(rgb[1], 37), m(rgb[2], 44)))
            ink = QColor.fromHslF(max(0, c.hslHueF()), c.hslSaturationF(), max(.74, c.lightnessF()))
        else:
            p.setBrush(QColor("#0f1114"))
            p.drawRoundedRect(r, 5, 5)
            cap = r.adjusted(1, 1, -1, -2.4)
            p.setBrush(QColor(SOFT if sel else "#191c21" if locked else "#2b2f38"))
            ink = QColor(FAINT if locked else TEXT)
        p.drawRoundedRect(cap, 4, 4)
        note, text = self.notes.get(i), LEGEND.get(k.id, k.label)
        p.setPen(ink)
        p.setFont(big)
        inner = cap.adjusted(3, 1.5, -2, -1)
        if note:
            fm = p.fontMetrics()
            p.drawText(inner, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                       fm.elidedText(text, Qt.TextElideMode.ElideRight, int(inner.width())))
            p.setFont(small)
            p.setPen(QColor(ACCENT if i in self.marked else DIM))
            self._note(p, inner.adjusted(0, fm.height() - 2, 1, 1), note)
        else:
            fm = p.fontMetrics()
            if fm.horizontalAdvance(text) > inner.width() + 1:
                p.setFont(small)
                wide = QFontMetricsF(small).horizontalAdvance(text)
                if wide > inner.width():
                    tiny = QFont(small)
                    tiny.setPixelSize(max(5, int(small.pixelSize() * inner.width() / wide)))
                    p.setFont(tiny)
            p.drawText(cap, Qt.AlignmentFlag.AlignCenter, text)
        if i in self.marked:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ACCENT))
            p.drawEllipse(QPointF(cap.right() - 5, cap.top() + 5), 2.4, 2.4)
        focus = self.mode != "none" and self.hasFocus() and k is self.cursor
        if sel or focus:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#ffffff" if focus else ACCENT), 2))
            p.drawRoundedRect(r, 5, 5)

    def _note(self, p, r, text):
        """Up to two lines; long words are cut."""
        fm, lines = p.fontMetrics(), [""]
        for w in text.split(" "):
            trial = (lines[-1] + " " + w).strip()
            if fm.horizontalAdvance(trial) <= r.width() or not lines[-1]:
                lines[-1] = trial
            else:
                lines.append(w)
        room = max(1, int((r.height() + 3) / (fm.height() - 2)))
        if len(lines) > room:
            lines = lines[:room - 1] + [" ".join(lines[room - 1:])]
        for n, line in enumerate(lines):
            p.drawText(QPointF(r.left(), r.top() + fm.ascent() + n * (fm.height() - 2)),
                       fm.elidedText(line, Qt.TextElideMode.ElideRight, int(r.width())))

    # ---- mouse
    def mousePressEvent(self, e):
        k = self.key_at(e.position())
        if self.mode == "paint" and e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.cursor = k or self.cursor
            self.drag = [e.position(), e.position(), e.button()]
            self.stroke.emit("press", k, e.position(), e.button())
            return
        if self.mode == "none" or e.button() != Qt.MouseButton.LeftButton:
            return
        if k:
            self.cursor = k
        if self.mode == "one":
            if k:
                self.set_selected({k.index})
            return
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        self.before = set(self.selected) if ctrl else set()
        self.drag = [e.position(), e.position()]
        self.hit = {k.index} if k else set()
        self.set_selected(self.before ^ self.hit)

    def mouseMoveEvent(self, e):
        if not self.drag:
            return
        last, self.drag[1] = self.drag[1], e.position()
        if self.mode == "paint":
            steps = max(1, int((e.position() - last).manhattanLength() / 8))     # a fast hand skips no key
            for n in range(1, steps + 1):
                q = last + (e.position() - last) * (n / steps)
                self.stroke.emit("move", self.key_at(q), q, self.drag[2])
            return
        box = QRectF(*self.drag).normalized().adjusted(-1, -1, 1, 1)
        if box.width() + box.height() > 6:
            over = {k.index for k in core.KEYS if self.key_rect(k).intersects(box)}
            # still on the key where it began: a click with an unsteady hand
            self.set_selected(self.before ^ over if over == self.hit else self.before | over)

    def mouseReleaseEvent(self, e):
        if self.drag and self.mode == "paint":
            self.stroke.emit("release", self.key_at(e.position()), e.position(), self.drag[2])
        self.drag = None
        self.update()

    def contextMenuEvent(self, e):
        k = self.key_at(e.pos()) if e.reason() == e.Reason.Mouse else self.cursor
        if self.mode in ("one", "many") and k:
            self.cursor = k
            if self.mode == "one":
                self.set_selected({k.index})
            self.menu.emit(k, e.globalPos() if e.reason() == e.Reason.Mouse else
                           self.mapToGlobal(self.key_rect(k).center().toPoint()))

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            k = self.key_at(e.pos())
            note = k and (self.locked.get(k.index) or self.notes.get(k.index))
            QToolTip.showText(e.globalPos(), f"{self.tips.get(k.index, note)}" if note else "", self)
            return True
        return super().event(e)

    # ---- keyboard
    def keyPressEvent(self, e):
        step = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        ctrl = e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
                                | Qt.KeyboardModifier.MetaModifier)
        if self.mode == "none":
            return super().keyPressEvent(e)
        if e.key() in step and not ctrl:
            dx, dy = step[e.key()]
            a = self.key_rect(self.cursor).center()
            best = None
            for k in core.KEYS:
                d = self.key_rect(k).center() - a
                along, off = d.x() * dx + d.y() * dy, abs(d.x() * dy) + abs(d.y() * dx)
                if along > 4 and (best is None or along + 3 * off < best[0]):
                    best = (along + 3 * off, k)
            if best:
                self.cursor = best[1]
                if self.mode == "one":
                    self.set_selected({self.cursor.index})
        elif e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.mode == "paint":
                at = self.key_rect(self.cursor).center()
                self.stroke.emit("press", self.cursor, at, Qt.MouseButton.LeftButton)
                self.stroke.emit("release", self.cursor, at, Qt.MouseButton.LeftButton)
            else:
                self.set_selected({self.cursor.index} if self.mode == "one" else self.selected ^ {self.cursor.index})
        elif e.key() == Qt.Key.Key_A and ctrl and self.mode == "many":
            self.set_selected(k.index for k in core.KEYS)
        elif e.key() == Qt.Key.Key_Escape and self.selected:
            self.set_selected(())
        elif self.mode == "one" and not ctrl and e.key() != Qt.Key.Key_Tab and hid_of(e) in BY_USAGE:
            self.cursor = BY_USAGE[hid_of(e)]       # typing a key picks it
            self.set_selected({self.cursor.index})
        else:
            return super().keyPressEvent(e)
        self.update()

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()
