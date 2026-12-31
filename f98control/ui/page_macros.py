"""Macro editor."""
import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QHeaderView, QListWidget, QMenu,
                               QProgressBar, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import core
from . import common
from .common import Page, button, icon_button, label, panel, restyle, row, scrolled
from .keymap import MAX_DELAY, MIN_DELAY, Recorder
from .page_keys import LAYERS, MacroChoice, key_name
from .session import ROOM, used

WAITS = ["Real waits", "Shortest waits", "Fixed wait"]


def stuck(events):
    """Names of keys that go down and never up again."""
    down = {}
    for e in events:
        down[e.kind, e.code] = e if e.press else None
    return [e.label().removesuffix(" down") for e in down.values() if e]


def seconds(ms):
    return f"{ms / 1000:.2f} s" if ms < 10000 else f"{ms / 1000:.0f} s"


class MacrosPage(Page):
    title = "Macros"

    def __init__(self, session, window):
        super().__init__(session)
        self.window_, self.index, self.shown = window, -1, -1
        left, l = panel()
        self.list = QListWidget()
        self.list.setAccessibleName("Macros")
        self.list.currentRowChanged.connect(self._picked)
        self.list.itemDoubleClicked.connect(lambda _: self.rename())
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(lambda p: self._menu().popup(self.list.mapToGlobal(p)))
        self.empty = label("No macros yet. Press Record and type to make the first one.", "dim", wrap=True)
        self.new = button("New", self.new_macro, tip="New macro")
        self.up = icon_button("up", "Move macro up", lambda: self.move(-1))
        self.down = icon_button("down", "Move macro down", lambda: self.move(1))
        self.more = button("More…")
        menu = QMenu(self.more)
        menu.aboutToShow.connect(lambda: self._menu(menu))
        self.more.setMenu(menu)
        self.bar = QProgressBar()
        self.bar.setRange(0, ROOM)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setAccessibleName("Macro memory used")
        self.used = label("", "dim", wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop)
        l.addWidget(self.empty, 1)
        l.addWidget(self.list, 1)
        l.addLayout(row(self.new, self.up, self.down, self.more))
        l.addWidget(self.bar)
        l.addWidget(self.used)
        left.setFixedWidth(248)

        mid, m = panel()
        self.name, self.length = label("", "head"), label("", "dim")
        self.table = QTableWidget(0, 2)
        self.table.setAccessibleName("Steps of the macro")
        self.table.setHorizontalHeaderLabels(["Step", "Then wait"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.setColumnWidth(1, 92)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.verticalHeader().setMinimumWidth(30)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setTabKeyNavigation(False)
        self.table.itemSelectionChanged.connect(self._event_picked)
        self.table.itemChanged.connect(self._delay_typed)
        self.ev_up = icon_button("up", "Move step up", lambda: self.move_event(-1))
        self.ev_down = icon_button("down", "Move step down", lambda: self.move_event(1))
        self.ev_del = button("Delete", self.delete_events, tip="Delete the selected steps")
        self.waits = button("Waits…", tip="Change all waits, or those of the selected steps")
        w = QMenu(self.waits)
        w.addAction("Set to…", self.set_waits)
        w.addAction("As short as possible", lambda: self.set_waits(MIN_DELAY))
        w.addAction("Twice as fast", lambda: self.scale_waits(.5))
        w.addAction("Half as fast", lambda: self.scale_waits(2))
        self.waits.setMenu(w)
        self.warn = label("", "warn", wrap=True)
        m.addLayout(row(self.name, self.length))
        m.addWidget(self.table, 1)
        m.addWidget(self.warn)
        m.addLayout(row(self.ev_up, self.ev_down, self.ev_del, self.waits))

        rec, r = panel("Record")
        self.recorder = Recorder()
        self.frame = QFrame()
        self.frame.setProperty("role", "record")
        f = QVBoxLayout(self.frame)
        f.addWidget(self.recorder)
        self.frame.setMinimumHeight(86)
        self.rec = button("Record", self.toggle_record, "main")
        self.rec.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.what, self.waiting, self.fixed = QComboBox(), QComboBox(), QSpinBox()
        self.what.setAccessibleName("What to record")
        self.what.addItems(["Keys and mouse buttons", "Keys only", "Mouse buttons only"])
        self.waiting.setAccessibleName("Waits while recording")
        self.waiting.addItems(WAITS)
        self.fixed.setRange(MIN_DELAY, MAX_DELAY)
        self.fixed.setValue(50)
        self.fixed.setSuffix(" ms")
        self.fixed.setAccessibleName("Fixed wait")
        self.waiting.currentIndexChanged.connect(lambda i: self.fixed.setVisible(i == 2))
        self.fixed.hide()
        self.recorder.stopped.connect(self._recorded)
        self.recorder.progress.connect(lambda n: self.recorder.setText(
            f"Recording: {n} step{'s' * (n != 1)}.\nMouse buttons count inside this box."))
        r.addWidget(self.frame, 1)
        r.addWidget(self.what)
        r.addLayout(row(self.waiting, self.fixed, stretch=False))
        r.addLayout(row(self.rec))

        ed, e = panel("Add or change a step")
        self.kind, self.code, self.action, self.delay = QComboBox(), QComboBox(), QComboBox(), QSpinBox()
        self.kind.setAccessibleName("Kind of step")
        self.code.setAccessibleName("Key or button")
        self.action.setAccessibleName("Press or release")
        self.kind.addItem("Key", "key")
        self.kind.addItem("Mouse", "mouse")
        for n, d in (("Press and release", 2), ("Press only", 1), ("Release only", 0)):
            self.action.addItem(n, d)
        self.delay.setRange(MIN_DELAY, MAX_DELAY)
        self.delay.setPrefix("then wait ")
        self.delay.setSuffix(" ms")
        self.delay.setAccessibleName("Wait after the step")
        self.kind.currentIndexChanged.connect(lambda _: self._kind())
        self.insert = button("Insert", self.insert_event)
        self.replace = button("Change selected", self.replace_event)
        two = row(self.kind, self.code, stretch=False)
        two.setStretch(1, 1)
        e.addLayout(two)
        for x in (self.action, self.delay):
            e.addWidget(x)
        e.addLayout(row(self.insert, self.replace))

        put, k = panel("Put on a key")
        self.choice = c = MacroChoice(session)
        self.key, self.layer = QComboBox(), QComboBox()
        self.key.setAccessibleName("Key for the macro")
        self.layer.setAccessibleName("Layer")
        for x in core.KEYS:
            if x.index != core.FN:
                self.key.addItem(key_name(x), x.index)
        for n, text in LAYERS:
            if n == "base" or session.fn_open:
                self.layer.addItem(text, n)
        self.layer.setVisible(session.fn_open)
        self.put = button("Assign", self.assign, tip="Assign the macro to this key")
        two = row(self.key, self.layer, stretch=False)
        two.setStretch(0, 1)
        k.addLayout(two)
        k.addLayout(row(c.mode, c.times, stretch=False))
        k.addWidget(c.note)
        k.addWidget(c.doubt)
        self.users = label("", "dim", wrap=True)
        k.addWidget(self.users)
        k.addLayout(row(self.put))

        side = QWidget()
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        for x in (rec, ed, put):
            s.addWidget(x)
        s.addStretch(1)
        self.side = scrolled(side)
        self.side.setFixedWidth(276)
        self._kind()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(left)
        h.addWidget(mid, 1)
        h.addWidget(self.side)

    # ---- the list
    @property
    def macro(self):
        return self.s.p.macros[self.index] if 0 <= self.index < len(self.s.p.macros) else None

    def _menu(self, menu=None):
        menu = menu or QMenu(self)
        menu.clear()
        has = self.macro is not None
        for text, fn, on in (("Rename…", self.rename, has), ("Duplicate", self.copy, has), ("Delete…", self.delete, has),
                             (None, 0, 0), ("Import…", self.import_, True),
                             ("Export this macro…", lambda: self.export(False), has),
                             ("Export all…", lambda: self.export(True), bool(self.s.p.macros))):
            if text is None:
                menu.addSeparator()
            else:
                a = menu.addAction(text)
                a.setEnabled(on)
                a.triggered.connect(lambda _=0, fn=fn: fn())
        return menu

    def _picked(self, i):
        self.recorder.stop()
        self.index = i
        self._show()

    def select(self, index):
        self.index = index
        self.refresh()

    def _name(self, name, skip=None):
        name = "".join(c for c in name if c.isprintable()).strip()[:56] or "Macro"
        taken = {m.name for i, m in enumerate(self.s.p.macros) if i != skip}
        out, n = name, 2
        while out in taken:
            out, n = f"{name} {n}", n + 1
        return out

    def _add(self, macros):
        self.s.edit("macros", lambda p: p.macros.extend(macros))
        self.select(len(self.s.p.macros) - 1)

    def new_macro(self):
        if len(self.s.p.macros) >= core.MAX_MACROS:
            return self.s.message.emit(f"The keyboard holds {core.MAX_MACROS} macros at most.", True)
        n = len(self.s.p.macros) + 1
        while f"Macro {n}" in {m.name for m in self.s.p.macros}:
            n += 1
        self._add([core.Macro(f"Macro {n}")])

    def rename(self):
        name = self.macro and common.prompt(self, "Rename macro", "Name", self.macro.name)
        if name:
            i, name = self.index, self._name(name, self.index)
            self.s.edit("macros", lambda p: setattr(p.macros[i], "name", name))

    def copy(self):
        self._add([core.Macro(self._name(self.macro.name), copy.deepcopy(self.macro.events))])

    def delete(self):
        users = self.s.macro_users(self.index)
        text = f"Delete the macro “{self.macro.name}”?"
        if users:
            text += f"\n\n{len(users)} key{'s use' if len(users) > 1 else ' uses'} it and will go back to the default."
        if common.ask(self, "Delete macro", text, "Delete"):
            gone = self.index
            self.s.reorder_macros([i for i in range(len(self.s.p.macros)) if i != gone])
            self.select(min(gone, len(self.s.p.macros) - 1))

    def move(self, step):
        a, b = self.index, self.index + step
        if 0 <= a and 0 <= b < len(self.s.p.macros):
            order = list(range(len(self.s.p.macros)))
            order[a], order[b] = order[b], order[a]
            self.index = b
            self.s.reorder_macros(order)

    def import_(self, path=None):
        path = path or common.open_file(self, "Import macros")
        if not path:
            return
        try:
            new = self.s.read_macros(path)
        except ValueError as e:
            return self.s.message.emit(str(e), True)
        room = core.MAX_MACROS - len(self.s.p.macros)
        if len(new) > room:
            return self.s.message.emit(f"There is room for {room} more macros, and the file holds {len(new)}.", True)
        taken = {m.name for m in self.s.p.macros}
        for m in new:
            base, n = m.name, 2
            while m.name in taken:
                m.name, n = f"{base[:55]} {n}", n + 1
            taken.add(m.name)
        self._add(new)
        self.s.message.emit(f"Imported {len(new)} macro{'s' * (len(new) != 1)}.", False)

    def export(self, everything, path=None):
        ms = self.s.p.macros if everything else [self.macro]
        name = "macros" if everything else self.macro.name.replace("/", "-")
        path = path or common.save_file(self, "Export macros", name + ".json")
        if path:
            self.s.write_macros(path, ms)

    def assign(self):
        i, layer, code = self.key.currentData(), self.layer.currentData(), self.choice.binding(self.index)
        self.s.edit(layer, lambda p: getattr(p, layer).__setitem__(i, code))

    # ---- steps
    def _put(self, events, select=()):
        i = self.index
        self.s.edit("macros", lambda p: setattr(p.macros[i], "events", events))
        self.table.clearSelection()
        mode = self.table.selectionMode()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for r in select:
            self.table.selectRow(r)
        self.table.setSelectionMode(mode)

    def _rows(self):
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _events(self):
        return copy.deepcopy(self.macro.events)

    def _kind(self):
        self.code.clear()
        for c, n in (core.HID if self.kind.currentData() == "key" else core.BUTTONS).items():
            self.code.addItem(n, c)

    def _made(self):
        kind, code, act, d = self.kind.currentData(), self.code.currentData(), self.action.currentData(), self.delay.value()
        return [core.Event(kind, code, press, d) for press in ((True, False) if act == 2 else (bool(act),))]

    def insert_event(self):
        rows, ev, new = self._rows(), self._events(), self._made()
        at, action = rows[-1] + 1 if rows else len(ev), self.action.currentIndex()
        ev[at:at] = new
        self._put(ev, range(at, at + len(new)))
        self.action.setCurrentIndex(action)     # selecting rows changed it; the next key wants the same

    def replace_event(self):
        rows, ev = self._rows(), self._events()
        if len(rows) == 1:
            new = self._made()
            ev[rows[0]:rows[0] + 1] = new
            self._put(ev, range(rows[0], rows[0] + len(new)))

    def delete_events(self):
        rows = self._rows()
        if rows:
            ev = [e for i, e in enumerate(self._events()) if i not in rows]
            self._put(ev, [min(rows[0], len(ev) - 1)] if ev else [])

    def move_event(self, step):
        rows, ev = self._rows(), self._events()
        if not rows or rows[0] + step < 0 or rows[-1] + step >= len(ev):
            return
        for i in rows if step < 0 else reversed(rows):
            ev[i], ev[i + step] = ev[i + step], ev[i]
        self._put(ev, [i + step for i in rows])

    def set_waits(self, ms=None):
        if ms is None:
            text = common.prompt(self, "Set waits", f"Wait after each step, {MIN_DELAY} to {MAX_DELAY} ms", "50")
            if text is None:
                return
            if not (text.isascii() and text.isdigit()):
                return self.s.message.emit("Type a whole number of milliseconds.", True)
            ms = int(text)
        self._each_wait(lambda _: ms)

    def scale_waits(self, by):
        self._each_wait(lambda d: round(d * by))

    def _each_wait(self, fn):
        rows, ev = self._rows(), self._events()
        for i, e in enumerate(ev):
            if not rows or i in rows:
                e.delay = min(MAX_DELAY, max(MIN_DELAY, fn(e.delay)))
        self._put(ev, rows)

    def _event_picked(self):
        rows = self._rows()
        for b in (self.ev_up, self.ev_down, self.ev_del):
            b.setEnabled(bool(rows))
        self.replace.setEnabled(len(rows) == 1)
        if len(rows) == 1 and self.macro and rows[0] < len(self.macro.events):
            e = self.macro.events[rows[0]]
            self.kind.setCurrentIndex(self.kind.findData(e.kind))
            if self.code.findData(e.code) < 0:      # from a file, not in our list
                self.code.addItem(e.label().rpartition(" ")[0], e.code)
            self.code.setCurrentIndex(self.code.findData(e.code))
            self.action.setCurrentIndex(1 if e.press else 2)
            self.delay.setValue(e.delay)

    def _delay_typed(self, it):
        if it.column() != 1:
            return
        ev, r, text = self._events(), it.row(), it.text().lower().removesuffix("ms").strip()
        if text.isascii() and text.isdigit():
            ev[r].delay = min(MAX_DELAY, max(MIN_DELAY, int(text)))
            self._put(ev, [r])
        self._show()

    # ---- recording
    def toggle_record(self):
        if self.recorder.on:
            return self.recorder.stop()
        if not self.macro:
            self.new_macro()
        i = self.what.currentIndex()
        self.recorder.keys, self.recorder.mouse = i != 2, i != 1
        self.recorder.fixed = [None, MIN_DELAY, self.fixed.value()][self.waiting.currentIndex()]
        self.recorder.setText("Recording. Type now.\nMouse buttons count inside this box.")
        self.rec.setText("Stop")
        restyle(self.frame, on="true")
        self.recorder.start()

    def _recorded(self):
        self.rec.setText("Record")
        restyle(self.frame, on="false")
        if self.macro and self.recorder.events:
            self._put(self._events() + self.recorder.events)
            self.table.scrollToBottom()
        self._idle()

    def _idle(self):
        self.recorder.setText("Press Record, then type."
                              + ("\nNew steps go to the end." if self.macro and self.macro.events else ""))

    def hideEvent(self, e):
        self.recorder.stop()
        super().hideEvent(e)

    # ---- display
    def refresh(self):
        macros = self.s.p.macros
        if self.index >= len(macros):
            self.index = len(macros) - 1
        if self.index < 0 and macros:
            self.index = 0
        self.list.blockSignals(True)
        self.list.clear()
        for i, m in enumerate(macros):
            n = len(self.s.macro_users(i))
            self.list.addItem(f"{i + 1}. {m.name}" + (f"  ({n} key{'s' * (n > 1)})" if n else ""))
        self.list.setCurrentRow(self.index)
        self.list.blockSignals(False)
        self.empty.setVisible(not macros)
        self.list.setVisible(bool(macros))
        n = used(macros)
        self.bar.setValue(min(n, ROOM))
        self.used.setText(f"{n} of {ROOM} steps used" + (". Too many for the keyboard." if n > ROOM else ""))
        restyle(self.used, role="bad" if n > ROOM else "dim")
        self._show()

    def _show(self):
        m = self.macro
        self.name.setText(m.name if m else "No macro selected")
        self.length.setText(seconds(sum(e.delay for e in m.events)) if m and m.events else "")
        for w in (self.table, self.insert, self.put, self.key, self.layer, self.choice.mode, self.choice.times):
            w.setEnabled(m is not None)
        self.up.setEnabled(self.index > 0)
        self.down.setEnabled(0 <= self.index < len(self.s.p.macros) - 1)
        events = m.events if m else []
        self.waits.setEnabled(bool(events))
        if self.index != self.shown:        # rows chosen in another macro
            self.shown = self.index
            self.table.clearSelection()
        keep = self._rows()
        self.table.blockSignals(True)
        self.table.setRowCount(len(events))
        for i, e in enumerate(events):
            a, b = QTableWidgetItem(e.label()), QTableWidgetItem(f"{max(MIN_DELAY, e.delay)} ms")
            a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(i, 0, a)
            self.table.setItem(i, 1, b)
        self.table.blockSignals(False)
        if any(r >= len(events) for r in keep):
            self.table.clearSelection()
        bad = stuck(events)
        self.warn.setText(f"Never released: {', '.join(bad)}. Add a release step." if bad else "")
        self.warn.setVisible(bool(bad))
        users = [key_name(core.KEY[i]) + (" (with Fn)" if n == "fn" else "") for n, i in self.s.macro_users(self.index)] \
            if m else []
        self.users.setText("On: " + ", ".join(users) if users else "Not on any key yet." if m else "")
        self._event_picked()
        if not self.recorder.on:
            self._idle()
