"""State shared by the pages: the staged settings, what was last sent, undo, and the files."""
import copy, json, time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .. import core, device
from ..store import MAX_IMPORT, Store, write_atomic

PARTS = ("lighting", "base", "fn", "macros", "settings")
NAMES = {"lighting": "lighting", "base": "keys", "fn": "Fn keys", "macros": "macros", "settings": "keyboard settings"}
RECORD = {"lighting": ("lighting", "per_key", "per_key_on")}      # part -> its names in the stored profile
ASK = ("base", "fn", "macros", "settings")          # replaces things that cannot be read back
MACRO_FORMAT = "f98-control-macros"
ROOM = core.MACRO_ROOM           # macro steps and macros together that the keyboard holds
UNDO_STEPS = 200
CLOCK_EVERY = 30 * 60 * 1000
LOOK_EVERY = 2000           # for what the command line sent
RETRY = 10 * 1000
UNSAVED = {"macros": "the macros", "sent": "what was sent to the keyboard"}
DEFAULTS = {"swatches": [], "close_to_tray": True, "tray_hint": True, "animate": True, "auto_clock": False,
            "asked": [], "welcome": True, "live": "aurora", "live_options": {}, "live_auto": False,
            "live_picture": "", "last_screen": ""}
TROUBLE = {"none": "The keyboard is not connected.", "unplugged": "The keyboard is not connected.",
           "noperm": "This app may not open the keyboard yet.", "busy": "Another program is using the keyboard."}


def part_value(p, part):
    """What the keyboard gets for this part, for comparing."""
    if part == "lighting":
        if p.per_key_on:
            return True, p.lighting.brightness, {i: tuple(c) for i, c in p.per_key.items() if any(c)}
        return False, p.lighting if p.lighting.effect else 0
    if part in ("base", "fn"):
        return {i: b for i, b in getattr(p, part).items() if b != core.DEFAULT}
    return getattr(p, part)


def copy_part(a, b, part):
    """Make this part of b the same as in a."""
    for n in RECORD.get(part, (part,)):
        setattr(b, n, copy.deepcopy(getattr(a, n)))


def stored(parts):
    """Their names in the stored profile."""
    return [x for n in parts for x in RECORD.get(n, (n,))]


def used(macros):
    return len(macros) + sum(len(m.events) for m in macros)


def read_json(path):
    try:
        if Path(path).stat().st_size > MAX_IMPORT:
            raise ValueError("The file is too large.")
        return json.loads(Path(path).read_text("utf-8-sig"))
    except OSError as e:
        raise ValueError(f"Cannot read the file: {e.strerror}") from e
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
        raise ValueError("This is not a file from this app.") from e


class Session(QObject):
    changed = Signal()            # the staged settings, or what was sent
    status_changed = Signal()
    message = Signal(str, bool)   # text, is an error
    uploaded = Signal(bool)       # a screen upload ended

    def __init__(self, worker, root=None):
        super().__init__()
        self.worker, self.store = worker, Store(root)
        self.status, self.detail, self.name = "searching", "", "AULA F98 Pro V2"
        self.busy, self.uploading, self.last_error = "", False, ""
        self.settings = copy.deepcopy(DEFAULTS)
        saved = self.store.settings()
        for k, v in DEFAULTS.items():
            if type(saved.get(k)) is type(v):
                self.settings[k] = saved[k]
        self.settings["swatches"] = [c for c in self.settings["swatches"] if isinstance(c, list) and len(c) == 3
                                     and all(type(v) is int and 0 <= v <= 255 for v in c)][:10]
        self._read_sent()
        self.p = copy.deepcopy(self.sent)
        self.p.macros = self.store.macros()
        self._adopt()
        self.touched = set()        # chosen by hand although it equals what this app assumed
        self._undo, self._redo, self._merge, self._merged_at = [], [], None, 0.0
        self.unsaved, self.owed, self.keep = {}, set(), False      # what a full disk did not take; see _save
        self.saver = QTimer(self, singleShot=True, interval=500)
        self.saver.timeout.connect(self._save_macros)
        self.retry = QTimer(self, singleShot=True, interval=RETRY)
        self.retry.timeout.connect(self._again)
        self.settings_saver = QTimer(self, singleShot=True, interval=500)
        self.settings_saver.timeout.connect(self._save_settings)
        self.clock = QTimer(self, interval=CLOCK_EVERY)
        self.clock.timeout.connect(lambda: self.settings["auto_clock"] and self.sync_clock(quiet=True))
        self.clock.start()
        self.looker = QTimer(self, interval=LOOK_EVERY)
        self.looker.timeout.connect(self._look)
        self.looker.start()
        worker.connected.connect(self._connected)
        worker.lost.connect(self._lost)

    def _read_sent(self):
        self.stamp = self.store.sent_stamp()
        self.sent, sent, unsure = self.store.last_state()
        self.unsure = {p for p in PARTS if unsure & set(stored([p]))}       # may not have arrived; outside undo
        self.known = {p for p in PARTS if sent >= set(stored([p]))}
        self.tried = copy.deepcopy(self.sent)       # what was on its way, for the unsure parts

    def _adopt(self, layers=("base", "fn")):
        """The macros being edited are kept apart from the sent ones, so layers that were sent may need new numbers."""
        mine, to = self.p.macros, {}
        if not mine:
            self.p.macros = copy.deepcopy(self.sent.macros)
            return
        for n, m in enumerate(self.sent.macros):
            at = next((i for i, x in enumerate(mine) if x.name == m.name), None)
            needed = any(layer in layers for layer, _ in self._players(self.p, n))
            if at is None and needed and len(mine) < core.MAX_MACROS:
                mine.append(copy.deepcopy(m))
                at = len(mine) - 1
            to[n] = at
        self._renumber(self.p, to, layers)

    def _look(self):
        """The command line may have sent something. Show it, but leave alone what is being changed here."""
        stamp = self.store.sent_stamp()
        if self.busy or self.owed or stamp in (None, self.stamp):
            return
        self.stamp = stamp
        if not self.store.last_sent():      # damaged just now
            return
        old, was, macros = self.sent, self.unsure, copy.deepcopy(self.p.macros)
        staged = {n for n in PARTS if n in self.touched or part_value(self.p, n) != part_value(old, n)}
        self._read_sent()
        for n in was & self.unsure:
            copy_part(old, self.sent, n)
        fresh = {n for n in PARTS if n not in self.unsure and part_value(self.sent, n) != part_value(old, n)}
        if not fresh and was == self.unsure:
            return
        if "macros" in fresh:               # the numbers of the macros on the keys mean something else now
            fresh |= {"base", "fn"}
        for n in fresh - staged - {"macros"}:
            copy_part(self.sent, self.p, n)
        self._adopt([n for n in ("base", "fn") if n in fresh - staged])
        if self.p.macros != macros:
            self.save_macros()
        self.changed.emit()
        self.message.emit("Another program sent something to the keyboard. This window shows it now.", False)

    # ---- files
    def save_settings(self):
        self.settings_saver.start()

    def _save_settings(self):
        self._guard(self.store.save_settings, self.settings)

    def save_macros(self):
        self.saver.start()

    def _save_macros(self):
        def write():
            self.store.save_macros(self.p.macros, self.keep)
            self.keep = False
        self.saver.stop()
        return self._save("macros", write)

    def _save_sent(self):
        for record, profile, parts in ((self.store.record_sent, self.sent, self.owed - self.unsure),
                                       (self.store.record_unsure, self.tried, self.owed & self.unsure)):
            if parts:
                record(profile, *stored(parts))
        self.owed = set()

    def _save(self, what, write, say=True):
        """Try again until it works."""
        try:
            write()
        except (OSError, ValueError) as e:
            if say and what not in self.unsaved:
                self.message.emit(f"Could not save {UNSAVED[what]}: {getattr(e, 'strerror', None) or e}. This app keeps "
                                  "trying.", True)
            self.unsaved[what] = write
            self.retry.start()
            return False
        if self.unsaved.pop(what, None) and not self.unsaved:
            self.message.emit("Everything is saved now.", False)
        return True

    def _again(self):
        for what, write in list(self.unsaved.items()):
            if what == "sent" and self.busy:        # the worker writes that file now
                self.retry.start()
            else:
                self._save(what, write)

    def flush(self):
        for t in (self.saver, self.settings_saver):
            if t.isActive():
                t.stop()
                t.timeout.emit()
        self._again()

    def _guard(self, fn, *args):
        try:
            fn(*args)
            return True
        except (OSError, ValueError) as e:
            self.message.emit(f"Could not save: {getattr(e, 'strerror', None) or e}", True)
            return False

    def write_file(self, path, value):
        """Export JSON to a place the user chose."""
        if self._guard(write_atomic, Path(path), json.dumps(value, indent=1, ensure_ascii=False).encode()):
            self.message.emit(f"Saved {Path(path).name}.", False)

    def read_macros(self, path):
        d = read_json(path)
        if isinstance(d, dict) and d.get("format") == core.PROFILE_FORMAT:
            return core.Profile.from_dict(d).macros
        if not isinstance(d, dict) or d.get("format") != MACRO_FORMAT or not isinstance(d.get("macros"), list):
            raise ValueError("This is not a macro file from this app.")
        macros = [core.Macro.from_dict(m) for m in d["macros"]]
        if used(macros) > ROOM:
            raise ValueError(f"This file holds {used(macros)} steps and macros, and the keyboard has room for {ROOM}.")
        return macros

    def write_macros(self, path, macros):
        self.write_file(path, {"format": MACRO_FORMAT, "version": 1, "macros": [m.to_dict() for m in macros]})

    # ---- connection
    @property
    def fn_open(self):
        """False also for a first F98 Pro, once it is connected."""
        return bool(device.FN_LAYER_PROVEN) and not self.first

    @property
    def first(self):
        """The first F98 Pro, where less is allowed"""
        return self.name == device.MODELS[device.FIRST]

    @property
    def can_write(self):
        return self.status == "ready" and not self.busy

    def _connected(self, name):
        self.status, self.detail, self.name = "ready", "", name
        self.status_changed.emit()
        if self.settings["auto_clock"]:
            self.sync_clock(quiet=True)
        kept = copy.deepcopy(self.sent.settings)
        if "settings" in self.known and (kept.alt_tab_lock or kept.alt_f4_lock):    # it forgets these when it restarts
            self.worker.submit(lambda kb: kb.set_settings(kept),
                               lambda _, e: e and self.message.emit("The key locks could not be set again. " + self.explain(e), True))

    def _lost(self, kind, text):
        self.status, self.detail = kind, text
        self.last_error = f"{kind}: {text}" if text else kind
        self.status_changed.emit()

    def explain(self, error):
        return TROUBLE.get(str(error)) or str(error) or type(error).__name__

    # ---- edits
    def changes(self):
        """The parts that Apply would send."""
        return [n for n in PARTS if (n != "fn" or self.fn_open) and (
            n in self.touched or n in self.unsure or part_value(self.p, n) != part_value(self.sent, n))]

    def edit(self, part, change, merge=None, touch=False):
        """Change the staged settings. Edits with the same `merge` shortly after each other are one undo step."""
        if part not in PARTS:
            raise ValueError(f"unknown part {part!r}")
        before = copy.deepcopy(self.p), set(self.touched)
        change(self.p)
        if touch or part not in self.known:
            self.touched.add(part)
        if (self.p, self.touched) == before:
            return
        now = time.monotonic()
        if not (merge and (part, merge) == self._merge and now - self._merged_at < 1.2 and self._undo):
            self._undo = [*self._undo[-UNDO_STEPS:], before]
        self._merge, self._merged_at = (part, merge), now
        self._redo = []
        self._after(before[0])

    def _after(self, old):
        if old.macros != self.p.macros:
            self.save_macros()
        self.changed.emit()

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def _step(self, a, b):
        if a:
            old = self.p
            b.append((self.p, self.touched))
            self.p, self.touched = a.pop()
            self._merge = None
            self._after(old)

    def undo(self):
        self._step(self._undo, self._redo)

    def redo(self):
        self._step(self._redo, self._undo)

    def _replace(self, change):
        """A change to several parts at once, as one undo step."""
        before = copy.deepcopy(self.p), set(self.touched)
        change()
        if (self.p, self.touched) != before:
            self._undo = [*self._undo[-UNDO_STEPS:], before]
            self._redo, self._merge = [], None
            self._after(before[0])

    def lost(self, macros):
        """How many of the saved macros go or change if these take their place."""
        return sum(m not in macros for m in self.p.macros)

    def _keep_macros(self, macros):
        """The old file stays as a copy, with the latest edits in it."""
        if self.lost(macros):
            if self.saver.isActive():
                self._save_macros()
            self.keep = True

    def revert(self):
        """Back to what was last sent."""
        self._keep_macros(self.sent.macros)

        def change():
            for n in PARTS:
                copy_part(self.sent, self.p, n)
            self.touched = set()
        self._replace(change)

    def load(self, profile, every=False):
        """Take over a profile as staged settings. `every`: all parts are to be sent, also those sent before."""
        self._keep_macros(profile.macros)

        def change():
            for n in PARTS:
                copy_part(profile, self.p, n)
            self.touched |= {n for n in PARTS if every or n not in self.known}
        self._replace(change)

    def touch_all(self):
        self._replace(lambda: self.touched.update(PARTS))

    # ---- macros and the keys that play them
    @staticmethod
    def _players(p, number):
        return [(n, i) for n in ("base", "fn") for i, b in getattr(p, n).items() if b[0] == 6 and b[1] == number]

    def macro_users(self, number):
        return self._players(self.p, number)

    @staticmethod
    def _renumber(p, to, layers=("base", "fn")):
        for layer in (getattr(p, n) for n in layers):
            for i, b in list(layer.items()):
                if b[0] == 6:
                    n = to.get(b[1])
                    if n is None:
                        del layer[i]
                    else:
                        layer[i] = bytes((6, n, *b[2:]))

    def reorder_macros(self, order):
        """order = old numbers in their new order; numbers left out are deleted."""
        def change():
            self._renumber(self.p, {n: order.index(n) if n in order else None for n in range(len(self.p.macros))})
            self.p.macros = [self.p.macros[n] for n in order]
        self._replace(change)

    # ---- writing
    def _start(self, text, job, done):
        self.busy = text
        self.status_changed.emit()

        def finish(value, error):
            self.busy = ""
            if error:
                self.last_error = f"{getattr(error, 'kind', type(error).__name__)}: {self.explain(error)}"
                self.message.emit(self.explain(error), True)
            done(value, error)
            self.status_changed.emit()
        self.worker.submit(job, finish)

    def to_confirm(self, parts=None):
        """The parts whose first write replaces something this app cannot read."""
        return [p for p in parts or self.changes() if p in ASK and p not in self.settings["asked"]]

    def confirmed(self, parts):
        self.settings["asked"] = sorted({*self.settings["asked"], *parts})
        self.save_settings()

    def apply(self, text="Sent to the keyboard."):
        parts = self.changes()
        if not self.can_write or not parts:
            return
        want = copy.deepcopy(self.p)
        want.name = "Last sent"
        if "macros" in parts or any(b[0] == 6 for b in want.base.values()) and "macros" not in self.known:
            parts = list(dict.fromkeys([*parts, "macros"]))
        if not self.fn_open:
            want.fn = {}
        try:
            want.check()
            if want.missing_macros():
                keys = ", ".join(core.KEY[i].label for i in want.missing_macros())
                raise ValueError(f"These keys play a macro that is empty or does not exist: {keys}. Add steps to it, or "
                                 "give the keys something else.")
        except ValueError as e:
            return self.message.emit(str(e), True)
        begun, sent = [], []

        def job(kb):
            begun.append(True)
            try:            # should the app die halfway, it still knows next time
                self.store.record_unsure(want, *stored(parts))
            except OSError:
                pass        # done() says so
            kb.apply_profile(want, tuple(parts), sent.append)

        def done(_, error):
            left = set(parts) - set(sent) if begun else set()
            for n in sent:
                copy_part(want, self.sent, n)
                self.touched.discard(n)
            for n in left:       # nobody knows how much of these arrived
                copy_part(want, self.tried, n)
            self.known = (self.known | set(sent)) - left
            self.unsure = (self.unsure - set(sent)) | left
            self.owed |= set(sent) | left
            saved = not begun or self._save("sent", self._save_sent, say=not error)
            if saved and not error:
                self.message.emit(text, False)
            self.changed.emit()
        self._start("Sending to the keyboard…", job, done)

    def sync_clock(self, quiet=False):
        if self.status != "ready" or self.uploading:
            return

        def done(_, error):
            if error and not quiet:
                self.message.emit(self.explain(error), True)
            elif not error and not quiet:
                self.message.emit("The keyboard's clock is set.", False)
        self.worker.submit(lambda kb: kb.set_clock(datetime.now()), done)

    def upload(self, frames, delays, name=""):
        """Send a picture or animation to the screen. It cannot be stopped."""
        if not self.can_write:
            return False
        if self.first:
            self.message.emit(device.SCREEN_BLOCKED, True)
            return False
        self.uploading = True

        def job(kb):            # other jobs may come first, so only the upload itself says that it runs
            self.worker.sending = True
            try:
                kb.upload_screen(frames, delays, self.worker.progress.emit)
            finally:
                self.worker.sending = False

        def done(_, error):
            self.uploading = False
            if not error:
                self.settings["last_screen"] = name
                self.save_settings()
                self.message.emit("The picture is on the keyboard.", False)
            self.uploaded.emit(not error)
        self._start("Sending the picture. Do not unplug the keyboard.", job, done)
        return True
