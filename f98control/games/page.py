"""The Games page of the app."""
import json
import time

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QGridLayout

from ..live.base import to_screen
from ..store import write_atomic
from ..ui.board import BY_USAGE, Board
from ..ui.common import Page, Segments, button, label, panel, row
from ..ui.keymap import hid_of
from .blocks import Blocks
from .grid import EMPTY, scale
from .pong import Pong

FPS = 15                        # what the key lights get
SCREEN_GAP = 1 / 30             # the drawing on the page
FILE = "games.json"
FAINT, FREE = (EMPTY, scale(EMPTY, .3)), (52, 58, 84)       # free cells; drawn true they vanish between the caps
# Only for key events without a scan code (tests, remote desktops)
K = Qt.Key
NAMES = {K.Key_Up: "up", K.Key_Down: "down", K.Key_Left: "left", K.Key_Right: "right", K.Key_Space: "space",
         K.Key_Return: "enter", K.Key_Enter: "num_enter", K.Key_Tab: "tab", K.Key_Backtab: "tab",
         K.Key_QuoteLeft: "grave", K.Key_Control: "rctrl", K.Key_Escape: "esc",
         K.Key_W: "w", K.Key_S: "s", K.Key_X: "x", K.Key_Z: "z", K.Key_P: "p"}
HELP = (("Up and Down", "Change the lane"), ("Left", "Fall faster"), ("Right or X", "Turn"),
        ("Right Ctrl or Z", "Turn back"), ("Space", "Drop"), ("Enter", "Pause, carry on, or play again"))
HELP_PONG = (("Up and Down, or W and S", "Move your paddle"), ("Enter", "Pause, carry on, or play again"))
HELP_TWO = (("` and Tab, or W and S", "Left player"), ("Up and Down", "Right player"),
            ("Enter", "Pause, carry on, or play again"))


def key_of(event):
    """The id of the key in core.KEYS, or None."""
    key = BY_USAGE.get(hid_of(event))
    return key.id if key else NAMES.get(event.key()) if event.nativeScanCode() <= 8 else None


class Feed:
    """What the worker plays as a live effect: always the newest picture of the game."""
    name, fps, options = "Game", FPS, []

    def __init__(self):
        self.picture = {}

    def start(self):
        pass

    def frame(self, _t):
        return self.picture

    def stop(self):
        pass


class Stage(Board):
    """The drawn keyboard. While a game runs it takes the playing keys, Tab and shortcuts included, but only
    from ordinary key events, so only while the window and this widget have the focus."""
    key = Signal(str, bool)
    left = Signal()
    clicked = Signal()

    def __init__(self):
        super().__init__(name="Game on the drawn keyboard. Press Enter to play.")
        self.wants = lambda key: False
        self.text = ""
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def event(self, e):
        kinds = QEvent.Type
        if e.type() in (kinds.ShortcutOverride, kinds.KeyPress, kinds.KeyRelease):
            name = key_of(e)
            if name and self.wants(name):
                if e.type() != kinds.ShortcutOverride and not e.isAutoRepeat():
                    self.key.emit(name, e.type() == kinds.KeyPress)
                e.accept()
                return True
        return super().event(e)

    def mousePressEvent(self, e):
        self.setFocus()
        self.clicked.emit()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.left.emit()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(17)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        w = p.fontMetrics().horizontalAdvance(self.text) + 44
        box = QRectF(0, 0, w, 42)
        box.moveCenter(self.place(QRectF(0, 86, 513, 31)).center())     # middle of the field
        p.setPen(QColor("#f2b35d"))
        p.setBrush(QColor(12, 13, 16, 235))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor("#ebe9e4"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.text)
        p.end()


class GamesPage(Page):
    """Blocks and Pong on the key lights, with the same picture on the page.

    To add it: `from ..games import GamesPage`, then `GamesPage(session, window)` goes into the page stack like any
    other page. It uses `session.worker` (`play`, `wanted`, `live_changed`), `session.status` with
    `status_changed`, and `session.store.root` for its own file, games.json.
    The lights are taken when a game starts and given back, with the live effect that ran before, as soon as the
    page is hidden or the drawing loses the focus. That also pauses the game.
    """
    title = "Games"

    def __init__(self, session, _window=None):
        super().__init__(session)
        self.worker = session.worker
        self.feed, self.before, self.why = Feed(), None, ""
        self.saved = self._load()
        self.board = Stage()
        self.board.wants = self._wants
        self.board.key.connect(self._key)
        self.board.left.connect(self.leave)
        self.board.clicked.connect(self._clicked)
        self.which = Segments(["Blocks", "Pong"], "Game")
        self.hard = Segments(["Easy", "Normal", "Hard"], "Difficulty")
        self.players = Segments(["Against the computer", "Two players"], "Players")
        self.which.set(self.saved["game"])
        self.hard.set(self.saved["difficulty"])
        self.players.set(self.saved["players"] - 1)
        for s in (self.which, self.hard, self.players):
            s.changed.connect(self._chosen)
        self.main = button("Play", self._main, "main")
        self.again = button("New game", self._new, tip="Start again from the beginning")
        self.note, self.later = label("", "note", wrap=True), label("", "note", wrap=True)

        left, v = panel("Score")
        self.score, self.more = label("", "title"), label("", "dim", wrap=True)
        v.addWidget(self.score)
        v.addWidget(self.more)
        v.addStretch(1)
        v.addLayout(row(self.main, self.again))
        mid, v = panel("Controls")
        self.help = QGridLayout()
        self.help.setHorizontalSpacing(16)
        self.help.setVerticalSpacing(4)
        v.addLayout(self.help)
        v.addStretch(1)
        right, v = panel("Game")
        v.addLayout(row(self.which))
        v.addWidget(label("Difficulty", "head"))
        v.addLayout(row(self.hard))
        self.players_row = label("Players", "head")
        v.addWidget(self.players_row)
        v.addLayout(row(self.players))
        v.addWidget(self.later)
        v.addStretch(1)
        v.addWidget(self.note)
        column = self.column()
        column.addWidget(self.board)
        line = row(left, mid, right, stretch=False)
        for i, n in enumerate((3, 4, 4)):
            line.setStretch(i, n)
        column.addLayout(line, 1)

        self.timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.last = self.drawn = 0.0
        self.shown = None
        session.status_changed.connect(self._status)
        self.worker.live_changed.connect(self._live)
        self._make()

    # ---- file
    def _load(self):
        out = {"game": 0, "difficulty": 0, "players": 1, "best": [0, 0, 0]}
        try:
            d = json.loads((self.s.store.root / FILE).read_text("utf-8"))
        except (OSError, ValueError):
            return out
        ok = lambda v, high: type(v) is int and 0 <= v <= high
        if isinstance(d, dict):
            if ok(d.get("game"), 1):
                out["game"] = d["game"]
            if ok(d.get("difficulty"), 2):
                out["difficulty"] = d["difficulty"]
            if d.get("players") in (1, 2):
                out["players"] = int(d["players"])
            best = d.get("best")
            if isinstance(best, list) and len(best) == 3 and all(ok(b, 10 ** 9) for b in best):
                out["best"] = best
        return out

    def _save(self):
        try:
            write_atomic(self.s.store.root / FILE, json.dumps(self.saved).encode())
        except OSError as e:
            self.s.message.emit(f"Could not save the games: {e.strerror}", True)

    # ---- the game
    def _make(self):
        """A new game with the chosen options, not started."""
        d = self.hard.index
        if self.which.index == 0:
            self.game = Blocks(None, d)
            self.game.best = self.saved["best"][d]
        else:
            self.game = Pong(None, d, self.players.index + 1)
        self._controls()
        self._draw()

    def _chosen(self, _):
        self.saved.update(game=self.which.index, difficulty=self.hard.index, players=self.players.index + 1)
        self._save()
        switched = isinstance(self.game, Pong) != bool(self.which.index)
        if switched or self.game.state in ("ready", "over"):
            self._make()
        else:
            self._draw()

    def _fits(self):
        """Is the running game the one the switches say?"""
        g = self.game
        return g.difficulty == self.hard.index and (isinstance(g, Blocks) or g.players == self.players.index + 1)

    def _main(self):
        """The big button."""
        self.board.setFocus()
        self.game.go()
        self._after()

    def _new(self):
        self._make()
        self._main()

    def _clicked(self):
        if self.game.state != "playing":
            self._main()

    def _wants(self, key):
        """While a game runs it gets all its keys; otherwise only Enter, so Tab still walks through the page."""
        if self.game.state == "playing":
            return key == "esc" or self.game.uses(key)
        return key in ("enter", "num_enter")

    def _key(self, key, down):
        if not down:
            self.game.release(key)
            return
        if key == "esc":
            self.game.pause()
        else:
            self.game.press(key)
        self._after()

    def _after(self):
        if self.game.state == "playing":
            self._take()
        self._draw()

    def _tick(self):
        now = time.monotonic()
        was = self.game.state
        self.game.update(now - self.last)
        self.last = now
        if self.game.state == "over" and was == "playing" and isinstance(self.game, Blocks):
            d = self.game.difficulty
            if self.game.score > self.saved["best"][d]:
                self.saved["best"][d] = self.game.score
                self._save()
        if now - self.drawn >= SCREEN_GAP - .004 or self.game.state != was:
            self._draw()

    # ---- the lights
    def _take(self):
        if self.worker.wanted is not self.feed:
            self.before, self.why = self.worker.wanted, ""
            self.worker.play(self.feed)

    def leave(self):
        """Pause, and give the lights back to whatever had them."""
        self.game.pause()
        self.game.held.clear()
        if self.worker.wanted is self.feed:
            self.worker.play(self.before)
        self.before = None
        self._draw()

    def _live(self, on, why):
        if not on and why and self.board.hasFocus():
            self.why = why
            self._status()

    def _status(self):
        ready = self.s.status == "ready"
        self.note.setText(self.why or ("" if ready else
                          "The keyboard is not connected, so the game shows only here. It starts on the keys as soon "
                          "as the keyboard is back."))

    # ---- display
    def _controls(self):
        while self.help.count():
            old = self.help.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        pong = isinstance(self.game, Pong)
        for n, (keys, what) in enumerate(HELP if not pong else HELP_TWO if self.game.players == 2 else HELP_PONG):
            self.help.addWidget(label(keys), n, 0)
            self.help.addWidget(label(what, "dim", wrap=True), n, 1)
        self.help.setColumnStretch(1, 1)
        self.players_row.setVisible(pong)
        self.players.setVisible(pong)
        two = pong and self.game.players == 2
        self.hard.setToolTip("Also sets how fast the ball is" if two else "")

    def _texts(self):
        g = self.game
        if isinstance(g, Blocks):
            end = "New best score" if g.score and g.score == g.best else "Game over"
            return f"{g.score:,}", f"Best {g.best:,}\nLevel {g.level}, lines {g.lines}", end
        names = ("Left", "Right") if g.players == 2 else ("Computer", "You")
        end = "" if g.winner is None else "You win" if names[g.winner] == "You" else f"{names[g.winner]} wins"
        return f"{names[0]} {g.points[0]} : {g.points[1]} {names[1]}", "First to 5 points", end

    def _draw(self):
        self.drawn = time.monotonic()
        g = self.game
        frame = g.render()
        self.feed.picture = frame
        score, more, end = self._texts()
        press = "Press Enter" if self.board.hasFocus() else "Click here"     # keys only arrive with the focus
        text = {"ready": f"{press} to play", "playing": "", "paused": f"Paused. {press} to carry on",
                "over": f"{end}. {press} to play again"}[g.state]
        if g.state == "over" and g.ticks - g.ended < 60:
            text = end                  # lets the last picture be seen first
        shown = (frame, score, more, text, g.state, self._fits())
        if shown == self.shown:
            return
        self.shown = shown
        self.board.colors = {i: FREE if frame[i] in FAINT else rgb for i, rgb in to_screen(frame).items()}
        self.board.text = text
        self.board.update()
        self.score.setText(score)
        self.more.setText(more)
        self.main.setText({"ready": "Play", "playing": "Pause", "paused": "Carry on", "over": "Play again"}[g.state])
        self.again.setVisible(g.state == "paused")
        self.later.setText("" if self._fits() else "Counts from the next game.")

    def showEvent(self, e):
        super().showEvent(e)
        self.last = time.monotonic()
        self.timer.start()
        self._status()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.leave()
        self.timer.stop()

    def refresh(self):
        self._status()
