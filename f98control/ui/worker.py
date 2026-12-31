"""The one thread that talks to the keyboard."""
import threading, time
from collections import deque

from PySide6.QtCore import QObject, Signal

POLL = 1.5
MAX_FPS = 16
PATIENCE = 15       # seconds that the other jobs get at the end
STILL_GAP = .12     # seconds between repeats of a still picture; the keyboard drops it after a few hundred ms


class NotReady(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class Worker(QObject):
    """opener() -> an open keyboard, or an exception with a `kind`."""
    connected = Signal(object)           # the keyboard's name
    lost = Signal(str, str)              # kind, text
    progress = Signal(int, int)
    pictured = Signal(object)            # a live frame, for the drawing
    live_changed = Signal(bool, str)     # running, why it stopped
    _done = Signal(object, object, object)

    def __init__(self, opener):
        super().__init__()
        self.opener = opener
        self.cond = threading.Condition()
        self.jobs, self.stopping = deque(), False
        self.engine, self.wanted, self.still, self.fresh = None, None, None, False
        self.sending = False             # set by the upload itself while it runs: it must not be cut off
        self._done.connect(lambda done, value, error: done(value, error))
        self.thread_ = threading.Thread(target=self._run, name="keyboard-io", daemon=True)

    def start(self):
        self.thread_.start()

    def stop(self):
        with self.cond:
            self.stopping, self.wanted = True, None
            self.cond.notify()
        if self.thread_.is_alive():
            end = time.monotonic() + PATIENCE   # lets a running write finish, and an upload however long it takes
            while self.thread_.is_alive() and (self.sending or time.monotonic() < end):
                self.thread_.join(.1)
                if self.sending:
                    end = time.monotonic() + PATIENCE

    def submit(self, fn, done):
        """Run fn(keyboard) on the thread, then done(value, error) on the interface thread."""
        with self.cond:
            self.jobs.append((fn, done))
            self.cond.notify()

    def play(self, engine):
        """Run a live engine; None stops it."""
        with self.cond:
            self.wanted = engine
            self.cond.notify()

    def hold(self, frame):
        """Show {key index: rgb} until the next call; None lets the keyboard go back to its own lighting.
        Call it as often as you like, for example from a game: the newest frame wins, up to MAX_FPS."""
        with self.cond:
            self.fresh = self.fresh or frame != self.still
            self.still = frame
            self.cond.notify()

    # ---- on the thread
    def _run(self):
        kb, state, check, shown, begun = None, None, 0.0, 0.0, 0.0
        while True:
            now = time.monotonic()
            with self.cond:
                if self.engine is not self.wanted:
                    wait = 0
                elif self.engine:
                    wait = shown + 1 / min(MAX_FPS, max(1, self.engine.fps)) - now
                elif self.still is not None and kb is not None:
                    wait = shown + (1 / MAX_FPS if self.fresh else STILL_GAP) - now
                else:
                    wait = check - now
                if not (self.jobs or self.stopping) and wait > 0:
                    self.cond.wait(min(wait, max(.01, check - now)))
                job = self.jobs.popleft() if self.jobs else None
                if self.stopping and not job:
                    break
                wanted, still, gap = self.wanted, self.still, 1 / MAX_FPS if self.fresh else STILL_GAP
            if job:
                try:
                    if kb is None:
                        raise NotReady(state[0] if state else "none")
                    value, error = job[0](kb), None
                except Exception as e:      # whatever it is, the interface must hear of it
                    value, error, check = None, e, 0.0
                self._done.emit(job[1], value, error)
            if wanted is not self.engine:
                begun = self._switch(wanted)
            now = time.monotonic()
            if self.engine and now >= shown + 1 / min(MAX_FPS, max(1, self.engine.fps)) - .002:
                shown = now
                try:
                    frame = self.engine.frame(now - begun)
                except Exception as e:
                    self._drop(str(e) or "The effect stopped.")
                else:
                    self.pictured.emit(frame)
                    if kb is not None:
                        why = self._send(kb, frame)
                        if why is not None:
                            check = 0.0
                            if self._alive(kb):     # pulled out, it goes on once the keyboard is back
                                self._drop(why or "The keyboard stopped taking live colours.")
            elif still is not None and not self.engine and kb is not None and now >= shown + gap - .002:
                shown, self.fresh = now, False
                if self._send(kb, still) is not None:
                    check = 0.0
            if time.monotonic() < check:
                continue
            check = time.monotonic() + POLL
            if kb is not None:
                if self._alive(kb):
                    continue
                self._close(kb)
                kb, state = None, ("unplugged", "")
                self.lost.emit(*state)
                continue
            try:
                kb = self.opener()
                kb.ping()
                self.connected.emit(getattr(kb, "name", "") or "AULA F98 Pro V2")
                state = None
            except Exception as e:
                if kb is not None:
                    self._close(kb)
                    kb = None
                new = (getattr(e, "kind", "io"), str(e))
                # "unplugged" stays until something new happens
                if new != state and not (state and state[0] == "unplugged" and new[0] == "none"):
                    state = new
                    self.lost.emit(*state)
        self._switch(None)
        if kb is not None:
            self._close(kb)

    def _alive(self, kb):
        try:
            return kb.present()
        except Exception:
            return False

    def _send(self, kb, frame):
        """-> None, or why it failed. A skipped frame (live_frame says False, up to 2 s in a row) is not a failure."""
        try:
            kb.live_frame(frame)
        except Exception as e:
            return str(e)

    def _close(self, kb):
        try:
            kb.close()
        except Exception:
            pass

    def _switch(self, engine):
        old, self.engine = self.engine, None
        if old:
            try:
                old.stop()
            except Exception:
                pass
        if engine:
            self.engine = engine
            try:
                engine.start()
                self.live_changed.emit(True, "")
            except Exception as e:
                self._drop(str(e) or "The effect did not start.")
        elif old:
            self.live_changed.emit(False, "")
        return time.monotonic()

    def _drop(self, why):
        with self.cond:
            if self.wanted is self.engine:
                self.wanted = None
        try:
            self.engine.stop()
        except Exception:
            pass
        self.engine = None
        self.live_changed.emit(False, why)
