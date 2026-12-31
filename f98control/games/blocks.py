"""Blocks: falling pieces on their side. They come in at the right (F11 - [ ' Shift) and fall to the left.

Inside, the board is an ordinary upright one, `LANES` wide and `DEPTH` deep: x is the keyboard row and y the
column, with the floor at Esc ` Tab Caps Shift. Seen on the keys, everything is turned a quarter clockwise, and
so are the arrows: Up and Down change the lane, Left speeds up the fall, Right turns the piece.
"""
from .grid import HIGH, PAD, TICKS, WIDE, Game, mix, scale

LANES, DEPTH = HIGH, WIDE
ROOM = DEPTH + 4                # hidden space behind the entrance

COLORS = {"I": (0, 220, 255), "O": (255, 190, 0), "T": (190, 0, 255), "S": (0, 255, 0), "Z": (255, 0, 0),
          "J": (0, 30, 255), "L": (255, 65, 0)}
SIZE = {"I": 4, "O": 2, "T": 3, "S": 3, "Z": 3, "J": 3, "L": 3}
_FIRST = {"I": ((0, 2), (1, 2), (2, 2), (3, 2)), "O": ((0, 0), (1, 0), (0, 1), (1, 1)),
          "T": ((1, 2), (0, 1), (1, 1), (2, 1)), "S": ((1, 2), (2, 2), (0, 1), (1, 1)),
          "Z": ((0, 2), (1, 2), (1, 1), (2, 1)), "J": ((0, 2), (0, 1), (1, 1), (2, 1)),
          "L": ((2, 2), (0, 1), (1, 1), (2, 1))}


def _turns(piece):
    out = [_FIRST[piece]]
    for _ in range(3):
        out.append(out[-1] if piece == "O" else tuple((y, SIZE[piece] - 1 - x) for x, y in out[-1]))
    return out


SHAPES = {p: _turns(p) for p in _FIRST}         # piece -> cells for each of 4 turns, clockwise
# Where to try a turned piece: the well known kicks, written as one offset list per turn. A kick is the
# difference between the lists of the old and the new turn.
_KICKS = (((0, 0),) * 5, ((0, 0), (1, 0), (1, -1), (0, 2), (1, 2)), ((0, 0),) * 5,
          ((0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)))
_KICKS_I = (((0, 0),) * 5, ((0, 0), (2, 0), (-1, 0), (2, 1), (-1, -2)),
            ((0, 0), (3, 0), (-3, 0), (3, -1), (-3, -1)), ((0, 0), (1, 0), (-2, 0), (1, -2), (-2, 1)))


def kicks(piece, old, new):
    if piece == "O":
        return [(0, 0)]
    table = _KICKS_I if piece == "I" else _KICKS
    return [(a[0] - b[0], a[1] - b[1]) for a, b in zip(table[old], table[new])]


POINTS = (0, 100, 300, 500, 800)                # times the level
LINES_A_LEVEL = 10
START = (1, 4, 7)                               # level for easy, normal, hard
CLEAR = 24                                      # ticks a full line takes to go; also keeps flashes under 3 a second
LOCK, LOCK_MOVES = 30, 15                       # ticks on the ground, and how often a move may start them again
REPEAT_AFTER, REPEAT = 11, 4                    # a held lane key
SOFT = 3                                        # ticks a cell while Left is held
CURTAIN = 3                                     # ticks a column at the end


def fall_ticks(level):
    """Ticks for one cell. Slower than in upright games, because the way is only 12 cells long."""
    return max(4.0, .8 * TICKS * .85 ** (level - 1))


class Blocks(Game):
    name = "Blocks"
    actions = {"up": "up", "down": "down", "left": "soft", "right": "turn", "space": "drop", "rctrl": "back",
               "x": "turn", "z": "back", "p": "pause", "num_8": "up", "num_2": "down"}
    lit = ("up", "down", "left", "right", "space", "rctrl")

    def __init__(self, seed=None, difficulty=0):
        super().__init__(seed)
        self.difficulty, self.best = difficulty, 0
        self._clean()

    def _clean(self):
        self.grid = [[None] * LANES for _ in range(ROOM)]
        self.score = self.lines = 0
        self.level = START[self.difficulty]
        self.bag, self.piece, self.next = [], None, None
        self.x = self.y = self.turn = 0
        self.fall = self.ground = self.moves = self.charge = 0
        self.full, self.clearing, self.ended = [], 0, 0

    def start(self):
        self._clean()
        self.state, self.next = "playing", self._draw()
        self._enter()

    # ---- pieces
    def _draw(self):
        if not self.bag:
            self.bag = list("IOTSZJL")
            self.random.shuffle(self.bag)
        return self.bag.pop()

    def cells(self, x=None, y=None, turn=None):
        x, y = self.x if x is None else x, self.y if y is None else y
        return [(x + a, y + b) for a, b in SHAPES[self.piece][self.turn if turn is None else turn]]

    def fits(self, x, y, turn):
        return all(0 <= a < LANES and 0 <= b < ROOM and self.grid[b][a] is None for a, b in self.cells(x, y, turn))

    def _enter(self):
        self.piece, self.next = self.next, self._draw()
        self.turn = self.fall = self.ground = self.moves = 0
        self.x = 0 if self.piece == "I" else 1
        top = DEPTH - 1 - max(b for _, b in SHAPES[self.piece][0])      # whole piece in sight at once
        for y in range(top, top + 3):       # a full board pushes it back out of the entrance
            if self.fits(self.x, y, 0):
                self.y = y
                return
        self.y = top
        self._end()

    def _end(self):
        self.state, self.ended, self.piece = "over", self.ticks, None
        self.best = max(self.best, self.score)

    # ---- input
    def act(self, action):
        if action == "pause":
            self.pause()
        elif self.clearing or self.piece is None:
            self.charge = 0             # a lane key held through a clear starts working after it
        elif action in ("up", "down"):
            self.charge = 0
            self._move(-1 if action == "up" else 1)
        elif action == "turn":
            self.rotate(1)
        elif action == "back":
            self.rotate(-1)
        elif action == "soft":
            self.fall = SOFT
        elif action == "drop":
            y = self.landing()
            self.score += 2 * (self.y - y)
            self.y = y
            self._lock()

    def _moved(self):
        if self.ground and self.moves < LOCK_MOVES:
            self.ground, self.moves = 0, self.moves + 1

    def _move(self, dx):
        if self.fits(self.x + dx, self.y, self.turn):
            self.x += dx
            self._moved()

    def rotate(self, way):
        new = (self.turn + way) % 4
        for dx, dy in kicks(self.piece, self.turn, new):
            if self.fits(self.x + dx, self.y + dy, new):
                self.x, self.y, self.turn = self.x + dx, self.y + dy, new
                self._moved()
                return True
        return False

    def landing(self):
        y = self.y
        while self.fits(self.x, y - 1, self.turn):
            y -= 1
        return y

    # ---- time
    def play(self):
        if self.clearing:
            self.clearing -= 1
            if not self.clearing:
                self._collapse()
            return
        lanes = [a for a in self.held.values() if a in ("up", "down")]
        if lanes:                       # the key pressed last wins
            self.charge += 1
            if self.charge >= REPEAT_AFTER and (self.charge - REPEAT_AFTER) % REPEAT == 0:
                self._move(-1 if lanes[-1] == "up" else 1)
        else:
            self.charge = 0
        soft = "soft" in self.held.values()
        need = min(SOFT, fall_ticks(self.level)) if soft else fall_ticks(self.level)
        if self.fits(self.x, self.y - 1, self.turn):
            self.fall += 1
            if self.fall >= need:
                self.fall = max(0, self.fall - need) if not soft else 0
                self.y -= 1
                self.score += soft
        else:
            self.fall = 0
            self.ground += 1
            if self.ground >= LOCK:
                self._lock()

    def _lock(self):
        for a, b in self.cells():
            self.grid[b][a] = self.piece
        self.piece = None
        self.full = [b for b, line in enumerate(self.grid) if all(line)]
        if self.full:
            self.clearing = CLEAR
            self.score += POINTS[len(self.full)] * self.level
            self.lines += len(self.full)
            self.level = START[self.difficulty] + self.lines // LINES_A_LEVEL
        else:
            self._settled()

    def _collapse(self):
        keep = [line for b, line in enumerate(self.grid) if b not in self.full]
        self.grid = keep + [[None] * LANES for _ in range(ROOM - len(keep))]
        self.full = []
        self._settled()

    def _settled(self):
        if any(any(line) for line in self.grid[DEPTH:]):
            self._end()
        else:
            self._enter()

    # ---- lights
    def paint(self, cells, out):
        gone = (self.ticks - self.ended) / CURTAIN if self.state == "over" else -1
        for y in range(DEPTH):
            for x, piece in enumerate(self.grid[y]):
                if piece:               # resting pieces are darker than the one that moves
                    cells[x][y] = (30, 0, 0) if y < gone else scale(COLORS[piece], .3)
        if self.clearing:               # one white flash, then it fades to nothing
            t = 1 - self.clearing / CLEAR
            for y in self.full:
                if y < DEPTH:
                    for x in range(LANES):
                        cells[x][y] = mix((255, 255, 255), (0, 0, 0), t ** .6)
        if self.piece:
            color = COLORS[self.piece]
            for x, y in self.cells(y=self.landing()):
                if y < DEPTH:
                    cells[x][y] = scale(color, .07)
            for x, y in self.cells():
                if y < DEPTH:
                    cells[x][y] = color
        if self.state == "ready":
            for n, piece in enumerate("LTSJ"):          # a row of pieces to greet the player
                for a, b in SHAPES[piece][0]:
                    cells[1 + a][3 * n - 1 + b] = COLORS[piece]
        if self.next and self.state != "over":      # as it will come in; the I needs all four rows
            low = min(b for _, b in SHAPES[self.next][0])
            for a, b in SHAPES[self.next][0]:
                out[PAD[a][b - low + (self.next != "I")]] = scale(COLORS[self.next], .3 if self.state == "paused" else 1)
