"""The playing field, its keys, and what both games share: the clock, held keys and the frame.

Why the field is 5 rows of 12 keys, and not all 6 rows:
- Rows 1 to 5 (F keys down to the Shift row) hold exactly one key for every cell. Each column is one "finger
  column" of the keyboard, such as F1 1 Q A Z, so it leans to the right the way the keys do. No cell is ever a
  gap, two cells never share a key, and Tab, Caps and Shift are simply wide cells.
- The bottom row cannot join in. Six columns would share the one space bar: a single block there would light a
  bar six cells wide, and nobody could see which of those cells are really full.
- The number pad stands apart, has no top row, and + and Enter are two rows tall. It shows the next piece or the
  score instead.
That leaves the space bar, the arrows and Enter free as playing keys, lit all the time.
"""
import math
import random

from ..core import KEY_ID, RGB

ROWS = [[KEY_ID[n].index for n in names.split()] for names in (
    "esc f1 f2 f3 f4 f5 f6 f7 f8 f9 f10 f11",
    "grave 1 2 3 4 5 6 7 8 9 0 minus",
    "tab q w e r t y u i o p lbracket",
    "caps a s d f g h j k l semicolon quote",
    "lshift z x c v b n m comma period slash rshift")]
# Three by five, for digits. The Right arrow stands just left of the 0, where the pad has no key.
PAD = [[KEY_ID[n].index for n in names.split()] for names in (
    "numlock num_divide num_multiply", "num_7 num_8 num_9", "num_4 num_5 num_6", "num_1 num_2 num_3",
    "right num_0 num_period")]
HIGH, WIDE = len(ROWS), len(ROWS[0])

TICKS = 60                      # fixed steps a second
STEP = 1 / TICKS
LONGEST = .25                   # after a longer pause of the program the game does not try to catch up
EMPTY = (2, 3, 9)               # a free cell: just enough to see the field
CONTROL, PRESSED = (70, 70, 70), (255, 255, 255)
WAIT = (255, 255, 255)          # Enter, while the game waits for it


def scale(rgb, by) -> RGB:
    return tuple(max(0, min(255, round(c * by))) for c in rgb)


def mix(a, b, t) -> RGB:
    t = max(0.0, min(1.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class Game:
    """States: ready, playing, paused, over. Colours are LED values, so linear: halving one halves the light."""
    name = ""
    actions: dict[str, str] = {}        # key id -> action
    lit: tuple[str, ...] = ()           # playing keys that lie outside the field

    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.state = "ready"
        self.ticks, self.rest = 0, 0.0
        self.held: dict[str, str] = {}  # key id -> action

    # ---- clock
    def update(self, seconds):
        """Real time passed. The game itself moves in fixed steps only."""
        self.rest += max(0.0, min(LONGEST, seconds))
        while self.rest >= STEP - 1e-9:
            self.rest -= STEP
            self.tick()

    def tick(self):
        self.ticks += 1
        if self.state == "playing":
            self.play()

    def play(self):
        raise NotImplementedError

    # ---- input
    def press(self, key):
        """A key went down, by its id in core.KEYS. True if the game uses this key."""
        if key in ("enter", "num_enter"):
            if key not in self.held:
                self.held[key] = "go"
                self.go()
            return True
        action = self.actions.get(key)
        if action is None:
            return False
        if key not in self.held:        # else the system's own key repeat
            self.held[key] = action
            if self.state == "playing":
                self.act(action)
        return True

    def release(self, key):
        self.held.pop(key, None)

    def act(self, action):
        raise NotImplementedError

    def uses(self, key):
        return key in self.actions or key in ("enter", "num_enter")

    def go(self):
        """Enter: start, pause, carry on, or play again."""
        if self.state == "playing":
            self.pause()
        elif self.state == "paused":
            self.state = "playing"
        else:
            self.start()

    def start(self):
        raise NotImplementedError

    def pause(self):
        """Also lets go of every key: once the window lost the focus, no release arrives."""
        if self.state == "playing":
            self.state = "paused"
        self.held = {}

    # ---- lights
    def render(self) -> dict[int, RGB]:
        cells = [[EMPTY] * WIDE for _ in range(HIGH)]
        out = {}
        self.paint(cells, out)
        if self.state in ("ready", "paused"):
            cells = [[scale(c, .3) for c in line] for line in cells]
        for keys, line in zip(ROWS, cells):
            out.update(zip(keys, line))
        down = set(self.held)
        for name in self.lit:
            out[KEY_ID[name].index] = PRESSED if name in down else CONTROL
        glow = CONTROL
        if self.state != "playing":     # one slow breath every 2 seconds
            glow = scale(WAIT, .55 - .45 * math.cos(self.ticks * math.pi / TICKS))
        out[KEY_ID["enter"].index] = glow
        return out

    def paint(self, cells, out):
        """Fill cells[row][column]; keys outside the field go straight into out[index]."""
        raise NotImplementedError
