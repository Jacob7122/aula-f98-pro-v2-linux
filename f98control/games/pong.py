"""Pong on 5 rows of 11 columns, F1 1 Q A Z to F11 - [ ' Shift. Column Esc ` Tab stays free for the left player's
keys. Places are counted in cells: the ball's centre is (x, y), x from 0 to 10 and y from 0 to 4, so at a whole
number it sits exactly on one key.
"""
import math

from .grid import HIGH, PAD, TICKS, WIDE, Game, mix, scale

SPAN = WIDE - 1                         # columns
LAST, FLOOR = SPAN - 1, HIGH - 1        # the columns of the paddles are 0 and LAST
LONG = 2                                # rows a paddle covers
REACH = .75                             # how far past the middle of its end key a paddle still hits
WIN = 5                                 # as many as the number pad has rows
COLORS = ((255, 60, 0), (0, 150, 255))  # left, right
BALL = (255, 255, 255)
REPEAT_AFTER, REPEAT = 9, 4
COUNT = 36                              # ticks for each of 3, 2, 1
SHOW = 54                               # ticks the point is shown before that
FASTEST = 15.0
# cells a second at the serve, growth with each hit; then the computer: ticks for a step, ticks to notice,
# and how far its guess is off, in rows
LEVELS = ({"speed": 4.5, "grow": 1.04, "step": 17, "notice": 26, "off": 1.15},
          {"speed": 5.5, "grow": 1.05, "step": 11, "notice": 16, "off": .8},
          {"speed": 6.5, "grow": 1.06, "step": 7, "notice": 8, "off": .5})
DIGITS = {1: (".#.", "##.", ".#.", ".#.", "###"), 2: ("##.", "..#", ".#.", "#..", "###"),
          3: ("###", "..#", ".##", "..#", "###")}


def fold(y):
    """A straight way, reflected at the walls 0 and FLOOR."""
    y %= 2 * FLOOR
    return 2 * FLOOR - y if y > FLOOR else y


class Pong(Game):
    name = "Pong"
    actions = {"grave": "left up", "tab": "left down", "w": "left up", "s": "left down", "up": "right up",
               "down": "right down", "p": "pause"}

    def __init__(self, seed=None, difficulty=0, players=1):
        super().__init__(seed)
        self.difficulty, self.players = difficulty, players
        self.lit = ("up", "down", "grave", "tab") if players == 2 else ("up", "down")
        self._clean()

    def _clean(self):
        self.points = [0, 0]
        self.paddles = [1, 2]           # top row
        self.charge, self.struck = [0, 0], [-99, -99]
        self.scorer, self.ended = None, 0
        self.trail = []
        self._center(0)

    def _center(self, wait):
        self.x, self.y = LAST / 2, FLOOR / 2
        self.vx = self.vy = 0.0
        self.past = False               # it got by a paddle and is on its way out
        self.wait = wait                # ticks until the serve
        self.goal, self.noticed, self.steps = None, 0, 0
        self.trail = []

    def start(self):
        self._clean()
        self.state, self.wait = "playing", 3 * COUNT
        self.toward = self.random.choice((-1, 1))

    @property
    def winner(self):
        return self.scorer if self.state == "over" else None

    # ---- paddles
    def act(self, action):
        if action == "pause":
            self.pause()
            return
        side = self._side(action)
        self.charge[side] = 0
        self._move(side, -1 if action.endswith("up") else 1)

    def _side(self, action):
        return 1 if self.players == 1 or action.startswith("right") else 0      # alone, all keys are yours

    def _move(self, side, dy):
        self.paddles[side] = max(0, min(HIGH - LONG, self.paddles[side] + dy))

    def _hold(self):
        for side in (0, 1):
            keys = [a for a in self.held.values() if a not in ("go", "pause") and self._side(a) == side]
            self.charge[side] = self.charge[side] + 1 if keys else 0
            c = self.charge[side] - REPEAT_AFTER
            if keys and c >= 0 and c % REPEAT == 0:
                self._move(side, -1 if keys[-1].endswith("up") else 1)

    def _computer(self):
        """Sees the ball coming a moment late, guesses where it will arrive, and walks there step by step."""
        level = LEVELS[self.difficulty]
        self.steps += 1
        if self.wait or self.vx > 0:
            self.goal, self.noticed = None, 0
            target = 1.5                # drift back to the middle
            if self.steps < 2 * level["step"]:
                return
        else:
            self.noticed += 1
            if self.noticed < level["notice"]:
                return
            if self.goal is None:
                arrive = fold(self.y + self.vy * (self.x - 1) / -self.vx) if self.x > 1 else self.y
                # faster balls are harder to judge
                off = level["off"] * (.6 + .4 * abs(self.vx) / level["speed"])
                self.goal = arrive + self.random.gauss(0, off) - (LONG - 1) / 2
            target = self.goal
            if self.steps < level["step"]:
                return
        gap = target - self.paddles[0]
        if abs(gap) > .5:
            self._move(0, 1 if gap > 0 else -1)
            self.steps = 0

    # ---- ball
    def play(self):
        self._hold()
        if self.players == 1:
            self._computer()
        if self.wait:
            self.wait -= 1
            if not self.wait:
                speed = LEVELS[self.difficulty]["speed"]
                self.vx = self.toward * speed
                self.vy = self.random.choice((-1, 1)) * self.random.uniform(.15, .5) * speed
            return
        cell = (round(self.x), round(self.y))
        if not self.trail or self.trail[-1] != cell:
            self.trail = [*self.trail[-2:], cell]
        self._fly(1 / TICKS)

    def _fly(self, time):
        """Goes from one event to the next (wall, paddle, out), so no speed can carry the ball past a paddle."""
        for _ in range(1000):
            if time <= 0:
                return
            out = 1.5 if self.past else 0       # from the column in front of the paddle to the end
            edge = LAST - 1 + out if self.vx > 0 else 1 - out
            t_edge = max(0.0, (edge - self.x) / self.vx)
            t_wall = math.inf
            if self.vy:
                t_wall = max(0.0, ((FLOOR if self.vy > 0 else 0) - self.y) / self.vy)
            t = min(time, t_edge, t_wall)
            self.x += self.vx * t
            self.y = max(0.0, min(float(FLOOR), self.y + self.vy * t))
            time -= t
            if t == t_wall:
                self.vy = -self.vy
            if t == t_edge:
                self.x = float(edge)
                side = int(self.vx > 0)
                if self.past:
                    self._point(1 - side)
                    return
                self.past = not self._bounce(side)

    def _bounce(self, side):
        middle = self.paddles[side] + (LONG - 1) / 2
        off = self.y - middle
        if abs(off) > (LONG - 1) / 2 + REACH:
            return False
        speed = min(FASTEST, max(abs(self.vx) * LEVELS[self.difficulty]["grow"], 1))
        self.vx = speed if side == 0 else -speed
        # the end of a paddle sends the ball off steeper; the touch of chance ends rallies that go round and round
        self.vy = max(-.8, min(.8, off * .5 + self.random.uniform(-.12, .12))) * speed
        self.struck[side] = self.ticks
        return True

    def _point(self, side):
        self.points[side] += 1
        self.scorer, self.ended = side, self.ticks
        self.toward = 1 if side == 0 else -1            # the serve goes to the one who lost the point
        if self.points[side] >= WIN:
            self.state = "over"
            self.trail = []
        else:
            self._center(SHOW + 3 * COUNT)

    # ---- lights
    def paint(self, cells, out):
        for line in cells:
            line[0] = (0, 0, 0)
        since = self.ticks - self.ended
        for r in range(HIGH):
            cells[r][1 + SPAN // 2] = (9, 9, 14)        # the net
        if self.scorer is not None and self.state in ("playing", "over"):
            self._wave(cells, since)
        if self.state == "over":
            level = .16 + .08 * math.cos(since * math.pi / TICKS)
            for line in cells:
                for c in range(1, WIDE):
                    line[c] = mix(line[c], scale(COLORS[self.scorer], level), since / 60)
        else:
            self._ball(cells)
        for side, top in enumerate(self.paddles):
            hit = max(0.0, 1 - (self.ticks - self.struck[side]) / 12)
            for r in range(top, top + LONG):
                cells[r][1 + (LAST if side else 0)] = mix(COLORS[side], (255, 255, 255), .6 * hit)
        self._pad(out, since)

    def _wave(self, cells, since):
        """After a point one wave runs in from the side where the ball went out."""
        front = since / 3
        for c in range(SPAN):
            behind = front - (c if self.scorer else LAST - c)
            if 0 <= behind < 5:
                for line in cells:
                    line[1 + c] = mix(line[1 + c], COLORS[self.scorer], .6 * (1 - behind / 5))

    def _ball(self, cells):
        if self.wait > 3 * COUNT:
            return
        for n, (x, y) in enumerate(self.trail[:-1]):
            if 0 <= x < SPAN:
                cells[y][1 + x] = scale(BALL, .02 + .03 * n)
        x, y = max(0.0, min(float(LAST), self.x)), self.y
        near = {}
        for c in {math.floor(x), math.ceil(x)}:
            for r in {math.floor(y), math.ceil(y)}:
                near[r, c] = (1 - abs(x - c)) * (1 - abs(y - r))
        top = max(near.values())
        for (r, c), share in near.items():      # the nearest key is always fully lit, its neighbours far less
            light = (share / top) ** 3.5
            if light > .04:
                cells[r][1 + c] = mix(cells[r][1 + c], BALL, light)

    def _pad(self, out, since):
        """The countdown, else the points: left player in the left column, right player in the right one."""
        dim = .3 if self.state in ("ready", "paused") else 1
        if self.state == "playing" and 0 < self.wait <= 3 * COUNT:
            for keys, dots in zip(PAD, DIGITS[-(-self.wait // COUNT)]):
                for key, dot in zip(keys, dots):
                    out[key] = (200, 200, 200) if dot == "#" else (0, 0, 0)
            return
        for side, color in enumerate(COLORS):
            for n in range(WIN):
                key = PAD[HIGH - 1 - n][2 * side]
                out[key] = scale(color, dim) if n < self.points[side] else scale(color, .02)
                if side == self.scorer and n == self.points[side] - 1 and self.state != "paused":
                    out[key] = mix((255, 255, 255), color, since / 40)
