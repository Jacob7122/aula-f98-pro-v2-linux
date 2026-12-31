"""Profiles: complete setups kept on this computer."""
import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QListWidget

from .. import core
from . import common
from .board import Board
from .common import Page, button, label, panel, row
from .page_light import still


class ProfilesPage(Page):
    title, share = "Profiles", .5

    def __init__(self, session, window):
        super().__init__(session)
        self.window_, self.current = window, None
        left, l = panel()
        self.list = QListWidget()
        self.list.setAccessibleName("Profiles")
        self.list.currentRowChanged.connect(lambda _: self._show())
        self.list.itemActivated.connect(lambda _: self.use())
        self.empty = label("No profiles yet. Save the current setup to make the first one.", "dim", wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.save = button("Save current setup…", self.save_as, "main")
        self.imp = button("Import…", self.import_)
        l.addWidget(self.empty, 1)
        l.addWidget(self.list, 1)
        l.addLayout(row(self.save, self.imp))
        left.setFixedWidth(290)
        right, r = panel()
        self.name = label("", "big")
        self.board = Board(name="Lighting of the profile")
        self.about = label("", "dim", wrap=True)
        self.apply = button("Put on the keyboard", self.use, "main")
        self.edit = button("Open for editing", self.open, tip="Load it here without sending anything yet")
        self.over = button("Update…", self.update_, tip="Replace this profile with the current setup")
        self.ren = button("Rename…", self.rename)
        self.dup = button("Duplicate", self.copy)
        self.exp = button("Export…", self.export)
        self.rem = button("Delete…", self.delete)
        r.addWidget(self.name)
        r.addWidget(self.board)
        r.addWidget(self.about)
        r.addLayout(row(self.apply, self.edit))
        r.addLayout(row(self.over, self.ren, self.dup, self.exp, self.rem))
        r.addStretch(1)
        r.addWidget(label("A profile holds lighting, key colours, keys, macros and keyboard settings. It does not hold "
                          "the picture on the screen.", "note", wrap=True))
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(left)
        h.addWidget(right, 1)
        self.fill()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.board.setFixedHeight(max(150, min(self.board.heightForWidth(self.width() - 330), int(self.height() * .5))))

    @property
    def chosen(self):
        it = self.list.currentItem()
        return it.text() if it else None

    def fill(self, name=None):
        name = name or self.chosen
        names = self.s.store.profiles()
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems(names)
        self.list.setCurrentRow(names.index(name) if name in names else 0 if names else -1)
        self.list.blockSignals(False)
        self.empty.setVisible(not names)
        self.list.setVisible(bool(names))
        self._show()
        self.window_.profiles_changed()

    def _try(self, fn, *args):
        """-> (worked, value); says what went wrong."""
        try:
            return True, fn(*args)
        except (ValueError, OSError) as e:
            self.s.message.emit(getattr(e, "strerror", None) or str(e), True)
            return False, None

    def _show(self):
        name = self.chosen
        self.current = self._try(self.s.store.load_profile, name)[1] if name else None
        p = self.current
        for b in (self.edit, self.over, self.ren, self.dup, self.exp, self.rem):
            b.setEnabled(p is not None)
        self.name.setText(p.name if p else "No profile selected")
        self.board.colors = still(p) if p else {}
        self.board.update()
        if p:
            light = "Key colours" if p.per_key_on else next(e.name for e in core.EFFECTS if e.id == p.lighting.effect)
            parts = [f"Lighting: {light.lower() if p.per_key_on else light}"]
            for n, one, many in ((len(p.base) + (len(p.fn) if self.s.fn_open else 0), "changed key", "changed keys"),
                                 (len(p.macros), "macro", "macros")):
                parts.append(f"{n} {one if n == 1 else many}" if n else f"no {many}")
            self.about.setText(", ".join(parts) + ".")
        else:
            self.about.setText("")
        self.refresh()

    def refresh(self):
        self.apply.setEnabled(self.current is not None and self.s.can_write)

    # ---- actions
    def _named(self, title, text=""):
        """Ask for a name that is free, or that may be replaced."""
        name = common.prompt(self, title, "Name", text)
        if name and name in self.s.store.profiles() and not common.ask(
                self, title, f"Replace the profile “{name}”?", "Replace"):
            return None
        return name

    def _store(self, profile, name):
        p = copy.deepcopy(profile)
        p.name = name
        if self._try(self.s.store.save_profile, p)[0]:
            self.fill(name)
            return True

    def save_as(self):
        name = self._named("Save profile")
        if name and self._store(self.s.p, name):
            self.s.message.emit(f"Saved the profile “{name}”.", False)

    def update_(self):
        if common.ask(self, "Update profile", f"Replace “{self.chosen}” with the current setup?", "Replace"):
            self._store(self.s.p, self.chosen)

    def _load(self, name, every=False):
        """-> the profile, now staged, or None."""
        ok, p = self._try(self.s.store.load_profile, name or self.chosen)
        if not ok or not self.window_.may_replace(p.macros, "Unsent changes" if self.s.changes() else ""):
            return None
        self.s.load(p, every)
        return p

    def open(self, name=None):
        if self._load(name):
            self.s.message.emit("Loaded. Press Apply to send it.", False)

    def use(self, name=None):
        name = name or self.chosen
        p = self._load(name, True) if name and self.s.can_write else None
        if p:           # every part, because the Fn keys may have changed what was sent before
            left_out = " It also has Fn keys, which were not sent." if p.fn and not self.s.fn_open else ""
            self.window_.apply(f"“{name}” is on the keyboard.{left_out}")

    def rename(self):
        old = self.chosen
        new = common.prompt(self, "Rename profile", "Name", old)
        if new and new != old and self._try(self.s.store.rename_profile, old, new)[0]:
            self.fill(new)

    def copy(self):
        names, n = self.s.store.profiles(), 2
        while (name := f"{self.chosen[:54]} {n}") in names:
            n += 1
        self._store(self.current, name)

    def delete(self):
        if common.ask(self, "Delete profile", f"Delete the profile “{self.chosen}”? This cannot be undone.", "Delete"):
            if self._try(self.s.store.delete_profile, self.chosen)[0]:
                self.fill()

    def import_(self, path=None):
        path = path or common.open_file(self, "Import a profile")
        if path:
            ok, p = self._try(self.s.store.import_profile, path)
            if ok:
                self.fill(p.name)
                self.s.message.emit(f"Imported “{p.name}”.", False)

    def export(self, path=None):
        path = path or common.save_file(self, "Export the profile", self.chosen.replace("/", "-") + ".json")
        if path and self._try(self.s.store.export_profile, self.current, path)[0]:
            self.s.message.emit("Profile exported.", False)
