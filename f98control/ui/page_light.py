"""Lighting: the built-in effects, and painting each key."""
import time

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QListWidget, QListWidgetItem, QMenu,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import core
from . import common, effects
from .board import H, W, Board, row_of
from .common import ColorPanel, Level, Page, Segments, Swatch, button, icon_button, label, panel, quiet, row, scrolled

ROLE = Qt.ItemDataRole.UserRole
PALETTES = {
    "Neon": ["#ff008c", "#9600ff", "#006eff", "#00ffe6", "#39ff14", "#fff200", "#ff7a00", "#ff0033"],
    "Sunset": ["#ffbe1e", "#ff8a14", "#ff5a14", "#ff2d46", "#ff145a", "#d214a0", "#8214dc", "#3c14b4"],
    "Ocean": ["#0028c8", "#0064ff", "#008cff", "#00b4ff", "#00f0dc", "#32ffc8", "#78ffdc", "#e6ffff"],
    "Forest": ["#006e32", "#14a03c", "#28dc28", "#78ff14", "#beff14", "#ffdc14", "#ff9614", "#a05014"],
    "Pastel": ["#ff9ab4", "#ffbe96", "#fff096", "#b4ffa0", "#96ffe6", "#96c8ff", "#b496ff", "#ff96f0"],
    "Fire": ["#780000", "#c80000", "#ff1e00", "#ff5a00", "#ff8c00", "#ffb400", "#ffdc3c", "#fff5b4"],
    "Ice": ["#143cff", "#2878ff", "#28aaff", "#64d2ff", "#96e6ff", "#c8f5ff", "#ebfaff", "#ffffff"],
    "Warm white": ["#ff7814", "#ff963c", "#ffaa5a", "#ffbe78", "#ffd2a0", "#ffe1be", "#fff0dc", "#ffffff"],
}


def rgb_of(text):
    return QColor(text).getRgb()[:3]


def _usage(*spans):
    return {k.index for k in core.KEYS if k.usage and any(a <= k.usage <= b for a, b in spans)}


GROUPS = {
    "Letters": _usage((0x04, 0x1D)), "Numbers": _usage((0x1E, 0x27)), "Function keys": _usage((0x3A, 0x45)),
    "WASD": _usage((0x04, 0x04), (0x07, 0x07), (0x16, 0x16), (0x1A, 0x1A)), "Arrows": _usage((0x4F, 0x52)),
    "Number pad": _usage((0x53, 0x63)), "Ctrl, Shift, Alt and Win": _usage((0xE0, 0xE7)) | {core.FN},
}


def spread(stops, at):
    """The colour at 0..1 along a list of colours."""
    at = max(0, min(1, at)) * (len(stops) - 1)
    i = min(int(at), len(stops) - 2)
    return tuple(round(a + (b - a) * (at - i)) for a, b in zip(stops[i], stops[i + 1]))


def along(keys, stops, a=None, b=None):
    """Colours for keys, by where they lie on the way from a to b (layout places)."""
    mid = {k.index: (k.x + k.w / 2, k.y + k.h / 2) for k in keys}
    if a is None:
        a, b = (min(x for x, _ in mid.values()), 0), (max(x for x, _ in mid.values()), 0)
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy or 1
    return {i: spread(stops, ((x - a[0]) * dx + (y - a[1]) * dy) / n) for i, (x, y) in mid.items()}


def dimmed(colors, brightness):
    return {i: tuple(c * brightness // 5 for c in rgb) for i, rgb in colors.items()}


def still(profile):
    """What a profile looks like, standing still."""
    if profile.per_key_on:
        return dimmed(profile.per_key, profile.lighting.brightness)
    return effects.picture(profile.lighting, 1.3)


class EffectsPanel(QWidget):
    def __init__(self, session, board):
        super().__init__()
        self.s, self.board, self.hover = session, board, None
        self.list = QListWidget()
        self.list.setAccessibleName("Effect")
        self.list.setMouseTracking(True)
        self.list.viewport().installEventFilter(self)
        self.list.itemEntered.connect(lambda it: setattr(self, "hover", it.data(ROLE)))
        for e in [*(e for e in core.EFFECTS if e.id), *(e for e in core.EFFECTS if not e.id)]:
            it = QListWidgetItem(e.name)
            it.setData(ROLE, e.id)
            self.list.addItem(it)
        self.list.currentItemChanged.connect(lambda it, _: it and self._edit("effect", effect=it.data(ROLE)))
        self.list.setFixedWidth(164)
        self.name, self.about = label("", "head"), label("", "dim")
        self.bright, self.speed = Level("Brightness", 5), Level("Speed", 5)
        self.way_name, self.way = label("Direction"), Segments(["Left", "Right"], "Direction")
        self.way_note = common.unconfirmed("direction")
        self.rainbow = QCheckBox("Rainbow (many colours)")
        self.color = ColorPanel(session)
        self.bright.changed.connect(lambda v: self._edit("brightness", brightness=v))
        self.speed.changed.connect(lambda v: self._edit("speed", speed=v))
        self.way.changed.connect(lambda v: self._edit("direction", direction=v))
        self.rainbow.toggled.connect(lambda v: self._edit("rainbow", rainbow=v))
        self.color.changed.connect(lambda c: self._edit("colour", rgb=c, rainbow=False))
        mid, m = panel()
        head = row(self.name, self.about)
        head.addWidget(self.rainbow)
        m.addLayout(head)
        levels = QHBoxLayout()
        levels.setSpacing(24)
        levels.addWidget(self.bright)
        levels.addWidget(self.speed)
        m.addLayout(levels)
        self.way_row = QWidget()
        w = QHBoxLayout(self.way_row)
        w.setContentsMargins(0, 0, 0, 0)
        for x in (self.way_name, self.way, self.way_note):
            w.addWidget(x)
        w.addStretch(1)
        self.way_name.setMinimumWidth(74)
        m.addWidget(self.way_row)
        m.addWidget(self.color, 1)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(self.list)
        h.addWidget(scrolled(mid), 1)

    def eventFilter(self, _, e):
        if e.type() == QEvent.Type.Leave:
            self.hover = None
        return False

    def _edit(self, what, **kw):
        def change(p):
            p.per_key_on = False
            for k, v in kw.items():
                setattr(p.lighting, k, v)
            if "effect" in kw and not self._effect(kw["effect"]).directions:
                p.lighting.direction = 0
        self.s.edit("lighting", change, what)

    def _effect(self, i):
        return next(e for e in core.EFFECTS if e.id == i)

    def refresh(self):
        light = self.s.p.lighting
        e = self._effect(light.effect)
        for i in range(self.list.count()):
            if self.list.item(i).data(ROLE) == e.id:
                quiet(self.list, self.list.setCurrentRow, i)
        self.name.setText(e.name)
        self.about.setText(effects.ABOUT.get(e.id, ""))
        self.bright.set(light.brightness)
        self.speed.set(light.speed)
        self.bright.setEnabled(e.id != 0)
        self.speed.setEnabled(e.speed)
        self.way_row.setVisible(bool(e.directions))
        if e.directions:
            for n, text in enumerate(e.directions[:2]):
                self.way.group.button(n).setText(text.capitalize())
            self.way.set(min(1, light.direction))
        quiet(self.rainbow, self.rainbow.setChecked, light.rainbow or (not e.color and e.id != 0))
        self.rainbow.setEnabled(e.color)
        self.rainbow.setText("Rainbow (many colours)" if e.color or not e.id else "This effect uses its own colours")
        self.color.setEnabled(e.color)
        self.color.set(light.rgb)

    def draw(self, t):
        light = self.s.p.lighting
        if self.hover is not None and self.hover != light.effect:
            light = core.Lighting(self.hover, light.rgb, light.rainbow, max(3, light.brightness), light.speed, 0)
        self.board.colors = effects.picture(light, t)
        self.board.update()


TOOLS = [("select", "Select", "Drag over keys or Ctrl+click, then paint them."),
         ("brush", "Brush", "Click or drag to paint. The right button clears."),
         ("fill", "Fill", "Repaints every key with the same colour as the clicked one."),
         ("row", "Row", "Paints a whole row of keys."),
         ("gradient", "Gradient", "Drag from the first colour to the second."),
         ("pick", "Pick up a colour", "Click a key to take its colour."),
         ("erase", "Erase", "Click or drag to turn keys off.")]


class PaintPanel(QWidget):
    def __init__(self, session, board):
        super().__init__()
        self.s, self.board, self.tool, self.before = session, board, "brush", "brush"
        self.stroke_id, self.start = 0, None
        self.color = ColorPanel(session)
        self.color.changed.connect(lambda _: self._stops())
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.group = QButtonGroup(self)
        self.tools = {}
        for n, (key, name, tip) in enumerate(TOOLS):
            b = icon_button(key, name, checkable=True)
            self.group.addButton(b, n)
            self.tools[key] = b
            bar.addWidget(b)
        self.group.idClicked.connect(lambda n: self.set_tool(TOOLS[n][0]))
        self.hint = label("", "dim")
        self.hint.setMinimumWidth(40)
        bar.addSpacing(8)
        bar.addWidget(self.hint, 1)
        self.select_menu, self.ready_menu = button("Select…"), button("Ready-made…")
        m = QMenu(self.select_menu)
        m.addAction("All keys", lambda: self._select(k.index for k in core.KEYS))
        for n, keys in GROUPS.items():
            m.addAction(n, lambda keys=keys: self._select(keys))
        m.addSeparator()
        m.addAction("Nothing", lambda: self._select(()))
        self.select_menu.setMenu(m)
        m = QMenu(self.ready_menu)
        for n in ("Rainbow", "Rainbow rows", "Key groups", "Gaming", "Typing"):
            m.addAction(n, lambda n=n: self.ready(n))
        m.addSeparator()
        m.addAction("From a picture…", self.from_picture)
        self.ready_menu.setMenu(m)
        bar.addWidget(self.select_menu)
        bar.addWidget(self.ready_menu)

        left, a = panel()
        a.addWidget(self.color, 1)
        right, b = panel()
        b.setSpacing(6)
        self.palette_ = QComboBox()
        self.palette_.setAccessibleName("Palette")
        self.palette_.addItems(list(PALETTES))
        self.palette_.currentIndexChanged.connect(lambda _: self._palette())
        self.sheet = button("Spread", self._spread, tip="Lay the palette over the selected keys, or over all of them")
        b.addLayout(row(label("Palette"), self.palette_, self.sheet))
        self.swatches = []
        line = QHBoxLayout()
        line.setSpacing(3)
        for _ in range(8):
            sw = Swatch("Palette colour")
            sw.clicked.connect(lambda _=0, sw=sw: self.color.pick(sw.rgb))
            self.swatches.append(sw)
            line.addWidget(sw)
        line.addStretch(1)
        b.addLayout(line)
        self.second = Swatch("Second colour of the gradient. Click to use the current colour.")
        self.second.rgb = (0, 80, 255)
        self.second.clicked.connect(self._second)
        self.grad = common.GradientBar()
        line = row(label("Gradient"), self.grad, self.second, button("Swap", self._swap), stretch=False)
        line.setStretch(1, 1)
        b.addLayout(line)
        self.paint = button("Paint selected", lambda: self._set(self._chosen(), self.color.rgb), "main")
        self.wipe = button("Clear", lambda: self._set(self._chosen(), (0, 0, 0)), tip="Clear the selected keys")
        self.clear = button("Clear all", lambda: self._set({k.index for k in core.KEYS}, (0, 0, 0)))
        b.addLayout(row(self.paint, self.wipe, self.clear))
        self.bright = Level("Brightness", 5)
        self.bright.changed.connect(self._bright)
        b.addWidget(self.bright)
        self.live = QCheckBox("Show on the keyboard while I paint")
        self.live.setToolTip("Sends a passing picture only. Nothing is stored until you press Apply.")
        self.live.toggled.connect(lambda _: self.preview())
        b.addLayout(row(self.live))
        b.addStretch(1)
        low = QHBoxLayout()
        low.setSpacing(12)
        low.addWidget(scrolled(left), 11)
        low.addWidget(scrolled(right), 8)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addLayout(bar)
        v.addLayout(low, 1)
        board.stroke.connect(self._stroke)
        board.selected_changed.connect(self._count)
        self._palette()
        self._stops()
        self.set_tool("brush")

    # ---- tools
    def set_tool(self, tool):
        if tool == "pick" and self.tool != "pick":
            self.before = self.tool
        self.tool = tool
        self.tools[tool].setChecked(True)
        text = next(t[2] for t in TOOLS if t[0] == tool)
        self.hint.setText(text)
        self.hint.setToolTip(text)
        self.board.set_mode("many" if tool == "select" else "paint")
        self._count()

    def _select(self, keys):
        self.set_tool("select")
        self.board.set_selected(keys)

    def _chosen(self):
        return set(self.board.selected)

    def _count(self):
        n = len(self.board.selected)
        self.paint.setEnabled(bool(n))
        self.wipe.setEnabled(bool(n))
        self.paint.setText(f"Paint {n} key{'s' * (n != 1)}" if n else "Paint selected")

    def _put(self, colors, merge=None):
        """Lay {index: rgb} over the painting."""
        def change(p):
            p.per_key_on = True
            for i, c in colors.items():
                if any(c):
                    p.per_key[i] = tuple(c)
                else:
                    p.per_key.pop(i, None)
        self.s.edit("lighting", change, merge)

    def _set(self, keys, rgb, merge=None):
        self._put({i: rgb for i in keys}, merge)

    def _to_layout(self, q):
        s, ox, oy = self.board.geometry_()
        return (q.x() - ox) / s, (q.y() - oy) / s

    def _stroke(self, phase, key, at, mouse):
        if not self.isVisible():
            return
        tool = "erase" if mouse == Qt.MouseButton.RightButton else self.tool
        if phase == "press":
            self.stroke_id += 1
            self.start = QPointF(at)
        merge = f"stroke{self.stroke_id}"
        if tool in ("brush", "erase"):
            if key and phase != "release":
                self._set({key.index}, self.color.rgb if tool == "brush" else (0, 0, 0), merge)
        elif tool == "row":
            if key and phase != "release":
                self._set({k.index for k in row_of(key)}, self.color.rgb, merge)
        elif tool == "fill" and phase == "press" and key:
            have = self.s.p.per_key
            old = have.get(key.index, (0, 0, 0))
            self._set({k.index for k in core.KEYS if have.get(k.index, (0, 0, 0)) == old}, self.color.rgb)
        elif tool == "pick" and phase == "press" and key:
            rgb = self.s.p.per_key.get(key.index)
            if rgb:
                self.color.pick(rgb)
                self.set_tool(self.before)
        elif tool == "gradient":
            self.board.line = (self.start, QPointF(at)) if phase != "release" else None
            self.board.update()
            if phase == "release" and (at - self.start).manhattanLength() > 10:
                self._put(along(self._target(), [self.color.rgb, self.second.rgb], self._to_layout(self.start),
                                self._to_layout(at)))

    def _target(self):
        return [k for k in core.KEYS if not self.board.selected or k.index in self.board.selected]

    def _spread(self):
        self._put(along(self._target(), [s.rgb for s in self.swatches]))

    def _palette(self):
        for sw, c in zip(self.swatches, PALETTES[self.palette_.currentText()]):
            sw.rgb = rgb_of(c)
            sw.setToolTip(c.upper())
            sw.setAccessibleName(f"Colour {c.upper()}")
            sw.update()

    def _second(self):
        self.second.rgb = self.color.rgb
        self._stops()

    def _swap(self):
        first = self.color.rgb
        self.color.pick(self.second.rgb)
        self.second.rgb = first
        self._stops()

    def _stops(self):
        self.grad.stops = [self.color.rgb, self.second.rgb]
        self.grad.update()
        self.second.update()

    def ready(self, name):
        every = {k.index: (0, 0, 0) for k in core.KEYS}
        whole = lambda c: tuple(map(round, c))
        if name == "Rainbow":
            out = along(core.KEYS, [whole(effects.hue(i / 8, 255)) for i in range(8)], (0, 0), (W, H))
        elif name == "Rainbow rows":
            out = {k.index: whole(effects.hue(round(k.y / 37) / 6, 255)) for k in core.KEYS}
        elif name == "Gaming":
            out = {**every, **{i: (90, 90, 90) for i in GROUPS["Numbers"]},
                   **{k.index: (255, 120, 0) for k in core.KEYS
                      if k.usage in (0x2C, 0xE0, 0xE1, 0x2B, 0x14, 0x08, 0x15, 0x09)},
                   **{i: (255, 30, 30) for i in GROUPS["WASD"]}, **{i: (0, 120, 255) for i in GROUPS["Arrows"]}}
        elif name == "Typing":
            home = {0x04, 0x16, 0x07, 0x09, 0x0D, 0x0E, 0x0F, 0x33}
            out = {**{i: (40, 70, 120) for i in every}, **{i: (120, 170, 255) for i in GROUPS["Letters"]},
                   **{k.index: (255, 160, 40) for k in core.KEYS if k.usage in home}}
        else:
            tones = {"Letters": (255, 255, 255), "Numbers": (0, 190, 255), "Function keys": (255, 120, 0),
                     "Arrows": (0, 255, 120), "Number pad": (150, 60, 255), "Ctrl, Shift, Alt and Win": (255, 40, 80)}
            out = {i: (255, 200, 60) for i in every}
            for n, c in tones.items():
                out.update({i: c for i in GROUPS[n]})
        self._put(out)

    def from_picture(self, path=None):
        path = path or common.open_file(self, "Colours from a picture", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if not path:
            return
        from PIL import Image, ImageOps
        try:
            with Image.open(path) as im:
                im.draft("RGB", (W, H))
                small = ImageOps.fit(im.convert("RGB"), (W, H))
        except Exception:
            return self.s.message.emit("This picture could not be opened.", True)
        self._put({k.index: small.crop((k.x, k.y, k.x + k.w, k.y + k.h)).resize((1, 1), Image.Resampling.BOX)
                   .getpixel((0, 0)) for k in core.KEYS})

    def _bright(self, v):
        def change(p):
            p.per_key_on, p.lighting.brightness = True, v
        self.s.edit("lighting", change, "brightness")

    # ---- display
    def preview(self):
        on = self.live.isChecked() and self.isVisible()
        self.s.worker.hold(dimmed(self.s.p.per_key, self.s.p.lighting.brightness) if on else None)

    def showEvent(self, e):
        super().showEvent(e)
        self.preview()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.s.worker.hold(None)

    def refresh(self):
        self.bright.set(self.s.p.lighting.brightness)
        self.color.set(self.color.rgb)
        self.board.colors = dict(self.s.p.per_key)
        self.board.update()
        self.preview()


class LightPage(Page):
    title = "Lighting"

    def __init__(self, session, _window):
        super().__init__(session)
        self.board = Board(name="Keyboard with the lighting")
        self.modes = self.tools = Segments(["Effects", "Per-key colours"], "Kind of lighting")
        self.modes.changed.connect(self._mode)
        self.effects, self.paint = EffectsPanel(session, self.board), PaintPanel(session, self.board)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.effects)
        self.stack.addWidget(self.paint)
        v = self.column()
        v.addWidget(self.board)
        v.addWidget(self.stack, 1)
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self._tick)
        self.shown = None

    def _mode(self, i):
        self.s.edit("lighting", lambda p: setattr(p, "per_key_on", bool(i)))

    def _tick(self):
        if self.stack.currentIndex() == 0 and self.isVisible():
            self.effects.draw(time.monotonic() if self.s.settings["animate"] else 1.3)

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def refresh(self):
        i = int(self.s.p.per_key_on)
        if i != self.shown:
            self.shown = i
            self.modes.set(i)
            self.stack.setCurrentIndex(i)
            self.board.setFocusPolicy(Qt.FocusPolicy.StrongFocus if i else Qt.FocusPolicy.NoFocus)
            self.board.set_selected(())
            self.paint.set_tool(self.paint.tool) if i else self.board.set_mode("none")
        self.stack.currentWidget().refresh()
        self._tick()
