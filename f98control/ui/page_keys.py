"""Key assignment."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QToolButton, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QListView, QListWidget,
                               QListWidgetItem, QMenu, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import core
from . import common
from .board import Board
from .common import Page, Segments, button, label, panel, row, scrolled
from .keymap import ComboCatcher

ROLE = Qt.ItemDataRole.UserRole
LAYERS = [("base", "Normal"), ("fn", "With Fn held")]
FN_WHY = "The Fn key always stays as it is."
FIXED_WHY = "The keyboard keeps its built-in function here."
FN_OFF = ("Editing the Fn layer is off until it is proven safe on this keyboard. A mistake could remove the built-in "
          "Fn shortcuts.")
MODE_NOTES = {0: "Plays once for each press.", 1: "Plays the chosen number of times for each press.",
              2: "Press to start, press again to stop.", 3: "Repeats for as long as you hold the key.",
              4: "Plays for a short click."}
KEYBOARD = ("Letters", "Numbers", "Symbols", "Function keys", "Navigation", "Numpad", "Modifiers")


def key_name(k):
    return core.HID.get(k.usage, "Fn" if k.index == core.FN else k.label)


def picks_list(name):
    w = QListWidget()
    w.setObjectName("picks")
    w.setFlow(QListView.Flow.LeftToRight)
    w.setWrapping(True)
    w.setResizeMode(QListView.ResizeMode.Adjust)
    w.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
    w.setAccessibleName(name)
    return w


class MacroChoice(QWidget):
    """Which macro, and how it repeats. The page lays the widgets out."""

    def __init__(self, session):
        super().__init__()
        self.s = session
        self.macro, self.mode, self.times = QComboBox(), QComboBox(), QSpinBox()
        self.macro.setAccessibleName("Macro")
        self.mode.setAccessibleName("Repeat")
        for m, n in core.MACRO_MODES.items():
            self.mode.addItem(n, m)
        self.times.setRange(1, 255)
        self.times.setAccessibleName("Number of times")
        self.times.setSuffix(" times")
        self.note, self.doubt = label("", "dim", wrap=True), common.unconfirmed("macro_repeat")
        self.mode.currentIndexChanged.connect(lambda _: self._mode())
        self._mode()

    def _mode(self):
        mode = self.mode.currentData()
        self.times.setVisible(mode == 1)
        self.note.setText(MODE_NOTES[mode])
        self.doubt.setVisible(mode != 0 and "macro_repeat" in common.UNCONFIRMED)

    def binding(self, number):
        mode = self.mode.currentData()
        return core.macro_binding(number, mode, self.times.value() if mode == 1 else 1)

    def show_binding(self, code):
        self.mode.setCurrentIndex(self.mode.findData(code[2]))
        if code[2] == 1:
            self.times.setValue(code[3])

    def refresh(self):
        names = [f"{i + 1}. {m.name}" for i, m in enumerate(self.s.p.macros)]
        if names != [self.macro.itemText(i) for i in range(self.macro.count())]:
            at = self.macro.currentIndex()
            self.macro.clear()
            self.macro.addItems(names)
            self.macro.setCurrentIndex(min(max(at, 0), len(names) - 1))


class KeysPage(Page):
    title = "Keys"

    def __init__(self, session, window):
        super().__init__(session)
        self.window_, self.copied = window, None
        self.board = Board("one", "Keys to assign")
        self.board.selected_changed.connect(self._picked)
        self.board.menu.connect(self._menu)
        self.layers = self.tools = Segments([n for _, n in LAYERS], "Layer")
        self.layers.changed.connect(lambda _: (self.refresh(), self._picked()))

        info, i = panel()
        self.name, self.now, self.was = label("", "big"), label("", wrap=True), label("", "dim", wrap=True)
        self.doubt = common.unconfirmed("mouse")
        self.off = button("Disable", lambda: self.assign(core.DISABLED))
        self.reset = button("Restore", lambda: self.assign(core.DEFAULT), tip="Give this key its default action again")
        self.count = label("", "dim", wrap=True)
        self.reset_all = button("Restore defaults…", self._reset_layer, tip="Restore every key of this layer")
        for x in (self.name, self.now, self.doubt, self.was):
            i.addWidget(x)
        i.addLayout(row(self.off, self.reset))
        i.addStretch(1)
        i.addWidget(self.count)
        i.addLayout(row(self.reset_all))
        info.setFixedWidth(214)

        pick, p = panel()
        self.picker = pick
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search all actions, for example “volume” or “copy”")
        self.search.setAccessibleName("Search actions")
        self.search.setClearButtonEnabled(True)
        self.search.findChild(QToolButton).setAccessibleName("Clear the search")
        self.search.textChanged.connect(lambda _: self._fill())
        self.search.returnPressed.connect(self._first)
        self.groups = QListWidget()
        self.groups.setAccessibleName("Kinds of actions")
        self.groups.setFixedWidth(138)
        self.names = [n for n in core.CATEGORIES if n not in ("Macros", "Disable")]
        self.names.insert(0, self.names.pop(self.names.index("Shortcuts")))
        self.groups.addItems([*self.names, "Combination", "Macro"])
        self.groups.currentRowChanged.connect(lambda _: self._fill())
        self.picks = picks_list("Actions")
        self.picks.itemClicked.connect(lambda it: self.assign(bytes(it.data(ROLE))))
        self.picks.itemActivated.connect(lambda it: self.assign(bytes(it.data(ROLE))))
        self.none = label("Nothing matches. Clear the search and use Combination to press any keys yourself.", "dim",
                          wrap=True)
        self.none.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.stack = QStackedWidget()
        for w in (self.picks, self._combo_page(), self._macro_page(), self.none):
            self.stack.addWidget(w)
        low = QHBoxLayout()
        low.setSpacing(10)
        low.addWidget(self.groups)
        low.addWidget(self.stack, 1)
        p.addWidget(self.search)
        p.addLayout(low, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        bottom.addWidget(info)
        bottom.addWidget(pick, 1)
        v = self.column()
        v.addWidget(self.board)
        v.addLayout(bottom, 1)
        self.groups.setCurrentRow(0)

    def _combo_page(self):
        w = QWidget()
        g = QGridLayout()
        g.setVerticalSpacing(4)
        self.mods = {}
        for i, (m, n) in enumerate(core.MODS):
            c = QCheckBox(n if m > 8 else "Left " + n)
            self.mods[m] = c
            g.addWidget(c, i // 4, i % 4)
        self.key = QComboBox()
        self.key.setAccessibleName("Key in the combination")
        self.key.addItem("No key", 0)
        for c, n in core.HID.items():
            if c < 0xE0:
                self.key.addItem(n, c)
        self.catch = ComboCatcher()
        self.catch.setMinimumHeight(44)
        self.catch.caught.connect(self._caught)
        self.use_combo = button("Assign", self._combo, "main", tip="Assign the combination")
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 2, 4, 0)
        v.addWidget(self.catch)
        v.addLayout(g)
        v.addLayout(row(label("Key"), self.key, self.use_combo))
        v.addStretch(1)
        return scrolled(w)

    def _macro_page(self):
        w = QWidget()
        self.choice = c = MacroChoice(self.s)
        self.use_macro = button("Assign", lambda: self.assign(c.binding(c.macro.currentIndex())), "main",
                                tip="Assign the macro")
        self.no_macro = label("There are no macros yet.", "dim")
        self.to_macros = button("Make a macro", lambda: self.window_.go("Macros"))
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 2, 4, 0)
        v.addLayout(row(self.no_macro, self.to_macros))
        self.macro_rows = QWidget()
        m = QVBoxLayout(self.macro_rows)
        m.setContentsMargins(0, 0, 0, 0)
        m.addLayout(row(label("Macro"), c.macro))
        m.addLayout(row(label("Repeat"), c.mode, c.times))
        m.addWidget(c.note)
        m.addLayout(row(self.use_macro, c.doubt))
        c.macro.setMinimumWidth(200)
        v.addWidget(self.macro_rows)
        v.addStretch(1)
        return scrolled(w)

    # ---- actions
    @property
    def layer(self):
        return LAYERS[self.layers.index][0]

    @property
    def closed(self):
        return self.layer == "fn" and not self.s.fn_open

    def fixed(self, i):
        return self.layer == "fn" and i in core.FN_FIXED

    def bindings(self):
        return getattr(self.s.p, self.layer)

    def slot(self):
        return next(iter(self.board.selected), None)

    def select(self, layer, index):
        self.layers.set([n for n, _ in LAYERS].index(layer))
        self.board.cursor = core.KEY[index]
        self.board.set_selected({index})
        self.refresh()

    def assign(self, code):
        i, layer = self.slot(), self.layer
        if i is None or i == core.FN or self.closed or self.fixed(i):
            return

        def change(p):
            d = getattr(p, layer)
            if code == core.DEFAULT:
                d.pop(i, None)
            else:
                d[i] = code
        self.s.edit(layer, change)

    def _reset_layer(self):
        layer, n = self.layer, dict(LAYERS)[self.layer].lower()
        text = f"Put every key of the “{n}” layer back to its default action?"
        if not self.closed and common.ask(self, "Restore defaults", text, "Restore"):
            self.s.edit(layer, lambda p: getattr(p, layer).clear(), touch=True)

    def _menu(self, key, at):
        code = self.bindings().get(key.index, core.DEFAULT)
        m = QMenu(self)
        can = key.index != core.FN and not self.closed and not self.fixed(key.index)
        for text, on, fn in (("Copy action", True, lambda: setattr(self, "copied", code)),
                             ("Paste action", self.copied is not None and can, lambda: self.assign(self.copied)),
                             ("Disable", can, lambda: self.assign(core.DISABLED)),
                             ("Restore default", can and code != core.DEFAULT, lambda: self.assign(core.DEFAULT))):
            a = m.addAction(text)
            a.setEnabled(on)
            a.triggered.connect(lambda _=0, fn=fn: fn())
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        m.popup(at)

    def _caught(self, mods, hid):
        for m, c in self.mods.items():
            c.setChecked(bool(mods & m))
        self.key.setCurrentIndex(max(0, self.key.findData(hid)))

    def _combo(self):
        mods, key = sum(m for m, c in self.mods.items() if c.isChecked()), self.key.currentData()
        if mods or key:
            self.assign(core.combo(mods, key))
        else:
            self.s.message.emit("Choose at least one key.", True)

    # ---- the list of actions
    def _fill(self):
        text, at = self.search.text().strip().casefold(), self.groups.currentRow()
        self.groups.setEnabled(not text)
        if not text and at >= len(self.names):
            return self.stack.setCurrentIndex(1 + at - len(self.names))
        self.picks.clear()
        if text:
            found = [(n, c, g) for g in [*self.names, "Disable"] for n, c in core.CATEGORIES[g].items()]
            found += [(f"Macro: {m.name}", core.macro_binding(i, 0), "Macros") for i, m in enumerate(self.s.p.macros)]
            found = [f for f in found if text in f[0].casefold() or text in f[2].casefold()]
            found.sort(key=lambda f: (not f[0].casefold().startswith(text), text not in f[0].casefold()))
        else:
            found = [(n, c, self.names[at]) for n, c in core.CATEGORIES[self.names[at]].items()]
        for n, c, g in found:
            it = QListWidgetItem(n)
            it.setData(ROLE, c)
            keys = " + ".join([m for b, m in core.MODS if c[1] & b] + [core.HID.get(c[2], "")])
            it.setToolTip(keys if g == "Shortcuts" else "" if not text else "Keyboard" if g in KEYBOARD else g)
            self.picks.addItem(it)
        if text and not found:
            return self.stack.setCurrentIndex(3)
        self.stack.setCurrentIndex(0)
        self._mark()

    def _first(self):
        if self.search.text().strip() and self.picks.count():
            self.assign(bytes(self.picks.item(0).data(ROLE)))

    def _mark(self):
        """Show which action the key has now."""
        code = self.bindings().get(self.slot()) if self.slot() is not None else None
        hit = next((self.picks.item(i) for i in range(self.picks.count())
                    if bytes(self.picks.item(i).data(ROLE)) == code), None)
        self.picks.setCurrentItem(hit)
        if not hit:
            self.picks.clearSelection()

    def _picked(self):
        self._show_key()
        code = self.bindings().get(self.slot(), core.DEFAULT) if self.slot() is not None else core.DEFAULT
        if code[0] == 6 and code[1] < self.choice.macro.count():
            self.choice.macro.setCurrentIndex(code[1])
            self.choice.show_binding(code)

    # ---- display
    def refresh(self):
        b, macros = self.board, self.s.p.macros
        layer = self.bindings()
        b.tips = {i: f"{key_name(core.KEY[i])}: {core.describe(c, macros)}" for i, c in layer.items()}
        b.notes = {i: "Off" if c == core.DISABLED else f"M{c[1] + 1}" if c[0] == 6 else core.describe(c, macros)
                   for i, c in layer.items()}
        b.marked = set(layer)
        b.locked = {k.index: "Read-only" for k in core.KEYS} if self.closed else {}
        if self.layer == "fn" and not self.closed:
            b.locked = {i: FIXED_WHY for i in core.FN_FIXED}
        b.locked[core.FN] = FN_WHY
        b.update()
        n = len(layer)
        self.count.setText(f"{n} key{'s' * (n != 1)} changed in this layer" if n else "" if self.closed else
                           "No key is changed in this layer")
        self.reset_all.setEnabled(not self.closed)
        self.choice.refresh()
        self.no_macro.setVisible(not macros)
        self.to_macros.setVisible(not macros)
        self.macro_rows.setVisible(bool(macros))
        if self.search.text():
            self._fill()
        self._show_key()

    def _show_key(self):
        i = self.slot()
        ok = i is not None and i != core.FN and not self.closed and not self.fixed(i)
        mouse = ok and self.bindings().get(i, core.DEFAULT)[0] == 1
        self.doubt.setVisible(bool(mouse and "mouse" in common.UNCONFIRMED
                                   or ok and self.layer == "fn" and "fn_layer" in common.UNCONFIRMED))
        self.picker.setEnabled(ok)
        self.off.setEnabled(ok)
        self.reset.setEnabled(ok and i in self.bindings())
        if self.closed:
            self.name.setText(key_name(core.KEY[i]) if i is not None else "Read-only")
            self.now.setText(FN_OFF)
            self.was.hide()
            return
        self.was.setVisible(i is not None)
        if i is None:
            self.name.setText("Choose a key")
            self.now.setText("Click a key above, or type it while the drawing has the focus.")
            return
        k = core.KEY[i]
        self.name.setText(key_name(k))
        code, fn = self.bindings().get(i), self.layer == "fn"
        if i == core.FN:
            self.now.setText(FN_WHY)
            self.was.setText("Without it you could not reach the second layer.")
        elif self.fixed(i):
            self.now.setText(FIXED_WHY)
            self.was.setText("While Fn is held")
        else:
            self.now.setText(core.describe(code, self.s.p.macros) if code else
                             "Built-in shortcut, if it has one" if fn else "Default action")
            self.was.setText("While Fn is held" if fn else f"Default: {key_name(k)}")
        self._mark()
