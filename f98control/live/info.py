"""Engines that show something: system load, the time, a countdown."""
import glob
import math
import os
import time

import numpy as np

from .base import (BRIGHTNESS, COUNT, H, KX, KY, NUMPAD, POS, ROW, W, Engine, LiveError, Option, light, linear, pick,
                   smooth)

# ---------------------------------------------------------------- system monitor
ROWS = (("off", "Off"), ("0", "Function row"), ("1", "Number row"), ("2", "Tab row"), ("3", "Caps Lock row"),
        ("4", "Shift row"), ("5", "Space row"))
HOT = [(255, 150, 0), (255, 20, 0)]


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


class System(Engine):
    id, name = "system", "System monitor"
    description = "Processor, memory and temperature as bars on three key rows."
    options = [Option("cpu", "Processor", "choice", "1", ROWS), Option("cpu_color", "Processor colour", "color", (0, 140, 255)),
               Option("mem", "Memory", "choice", "2", ROWS), Option("mem_color", "Memory colour", "color", (170, 30, 255)),
               Option("temp", "Temperature", "choice", "3", ROWS),
               Option("temp_color", "Temperature colour", "color", (0, 220, 130)),
               Option("warn", "Turn red when high", "toggle", True), BRIGHTNESS]
    EVERY = 1.0

    def __init__(self, seed=0, proc="/proc", sys="/sys", **values):
        super().__init__(seed, **values)
        self.proc, self.sys = proc, sys

    def open(self):
        self.busy, self.due, self.before = None, -math.inf, None
        self.now = {"cpu": 0.0, "mem": 0.0, "temp": None}
        self.shown = {"cpu": 0.0, "mem": 0.0, "temp": 0.0}
        self.sensor = self._sensor()
        self._sample()
        if self.busy is None and self.now["mem"] == 0:
            raise LiveError("The system load cannot be read on this computer.")

    def _sensor(self):
        """The processor's own sensor, else any thermal zone."""
        best = {}
        for d in glob.glob(f"{self.sys}/class/hwmon/hwmon*"):
            best[_read(d + "/name").strip()] = d
        for name in ("k10temp", "zenpower", "coretemp", "cpu_thermal"):
            files = sorted(glob.glob(best[name] + "/temp*_input"), key=lambda f: (len(f), f)) if name in best else []
            if files:
                return files[0]
        zones = sorted(glob.glob(f"{self.sys}/class/thermal/thermal_zone*"),
                       key=lambda z: "pkg" not in _read(z + "/type"))
        return zones[0] + "/temp" if zones else None

    def _sample(self):
        cpu = _read(f"{self.proc}/stat").split("\n", 1)[0].split()[1:9]
        if len(cpu) >= 5:
            n = [int(c) for c in cpu]
            total, idle = sum(n), n[3] + n[4]
            if self.busy and total > self.busy[0]:
                self.now["cpu"] = min(max(1 - (idle - self.busy[1]) / (total - self.busy[0]), 0), 1)
            self.busy = total, idle
        mem = dict(line.split(":", 1) for line in _read(f"{self.proc}/meminfo").splitlines() if ":" in line)
        try:
            self.now["mem"] = 1 - int(mem["MemAvailable"].split()[0]) / int(mem["MemTotal"].split()[0])
        except (KeyError, ValueError, IndexError, ZeroDivisionError):
            pass
        try:
            self.now["temp"] = int(_read(self.sensor)) / 1000 if self.sensor else None
        except ValueError:
            self.now["temp"] = None

    def render(self, t):
        if t >= self.due or t < self.due - 2 * self.EVERY:
            self.due = t + self.EVERY
            self._sample()
        dt, self.before = (0.0 if self.before is None else max(t - self.before, 0)), t
        temp = self.now["temp"]
        self.message = "No temperature sensor was found." if temp is None and self.values["temp"] != "off" else ""
        goal = {**self.now, "temp": 0.0 if temp is None else min(max((temp - 30) / 65, 0), 1)}    # 30..95 C
        rgb = np.zeros((COUNT, 3))
        for k in ("cpu", "mem", "temp"):
            self.shown[k] += (goal[k] - self.shown[k]) * (1 - math.exp(-dt / 0.45))
            if self.values[k] == "off":
                continue
            keys = np.flatnonzero((ROW == int(self.values[k])) & ~NUMPAD & (KX < 15.2))
            keys = keys[np.argsort(KX[keys])]
            v = self.shown[k]
            base = linear(self.values[k + "_color"])
            c = base
            if self.values["warn"]:                         # a smooth change of the whole bar near the top
                hot = float(smooth(0.7, 0.92, v))
                c = base * (1 - hot) + pick(self.lut(colors=HOT), np.array([v * 4 - 3]))[0] * hot
            fill = np.clip(v * len(keys) - np.arange(len(keys)), 0, 1)
            rgb[keys] = np.maximum(c * light(fill)[:, None], base * light(0.2))
        return rgb


# ---------------------------------------------------------------- clock
FONT = {0: "111101101101111", 1: "010110010010111", 2: "111001111100111", 3: "111001111001111", 4: "101101111001001",
        5: "111100111001111", 6: "111100111101111", 7: "111001001010010", 8: "111101111101111", 9: "111101111001111"}
_PAD = [[32, 33, 34], [50, 51, 52], [68, 69, 70], [86, 87, 88], [102, 104, 105]]    # 3 x 5 keys, right side
PAD_GRID = [POS[i] for row in _PAD for i in row]
NUMBER_ROW = [POS[i] for i in (29, 20, 21, 22, 23, 24, 25, 26, 27, 28)]             # keys 0..9
PAD_KEYS = [POS[i] for i in (104, 86, 87, 88, 68, 69, 70, 50, 51, 52)]
F_KEYS = [POS[i] for i in range(2, 14)]
LAMPS = [POS[i] for i in (10, 11, 12, 13)]                                          # F9..F12


class Clock(Engine):
    id, name = "clock", "Clock"
    description = "The time, digit by digit or at a glance. Lamps on F9 to F12 show which digit it is."
    options = [Option("style", "Style", "choice", "big",
                      (("big", "Big digits on the numpad"), ("row", "Number row, digit by digit"),
                       ("pad", "Numpad, digit by digit"), ("glance", "F key, number row and numpad at once"))),
               Option("hours24", "24-hour time", "toggle", True, when=("style", ("big", "row", "pad"))),
               Option("hour_color", "Hours", "color", (0, 170, 255)),
               Option("minute_color", "Minutes", "color", (255, 110, 0)),
               Option("pace", "Time per digit", "range", 10, min=6, max=20, unit=" x 0.1 s",
                      when=("style", ("big", "row", "pad"))),
               Option("back", "Background glow", "color", (20, 20, 60)), BRIGHTNESS]
    PAUSE = 1.4

    def __init__(self, seed=0, now=time.localtime, **values):
        super().__init__(seed, **values)
        self.now = now

    def open(self):
        self.began, self.time = None, None

    def digits(self, tm):
        """[(place 0..3, digit)], without a leading zero for the hour."""
        h = tm.tm_hour if self.values["hours24"] else (tm.tm_hour % 12 or 12)
        d = [h // 10, h % 10, tm.tm_min // 10, tm.tm_min % 10]
        return [(i, n) for i, n in enumerate(d) if i or n]

    def render(self, t):
        v = self.values
        back = linear(v["back"]) * light(0.55)
        rgb = np.tile(back, (COUNT, 1))
        both = linear(v["hour_color"]), linear(v["minute_color"])
        if v["style"] == "glance":
            tm = self.now()
            rgb[F_KEYS[(tm.tm_hour - 1) % 12]] = both[0]
            rgb[NUMBER_ROW[tm.tm_min // 10]] = both[1]
            rgb[PAD_KEYS[tm.tm_min % 10]] = both[1]
            return rgb
        pace = v["pace"] / 10
        if self.began is None or t < self.began:
            self.began, self.time = t, self.digits(self.now())
        while t - self.began >= len(self.time) * pace + self.PAUSE:     # read the clock once per round
            self.began += len(self.time) * pace + self.PAUSE
            if t - self.began > 60:
                self.began = t
            self.time = self.digits(self.now())
        step, part = divmod((t - self.began) / pace, 1)
        for i, _ in self.time:
            rgb[LAMPS[i]] = both[i // 2] * light(0.42)
        keys = PAD_GRID if v["style"] == "big" else NUMBER_ROW if v["style"] == "row" else PAD_KEYS
        if v["style"] != "row":
            rgb[NUMPAD | (KX > 15.2)] = 0                               # a dark field around the digit
        if step < len(self.time):
            place, digit = self.time[int(step)]
            c = both[place // 2]
            on = float(smooth(0, 0.12, part) * (1 - smooth(0.84, 0.98, part)))      # a gap splits equal digits
            rgb[LAMPS[place]] = c
            if v["style"] == "big":
                shape = np.array([ch == "1" for ch in FONT[digit]])
                rgb[np.array(keys)[shape]] = c * on
            else:
                rgb[keys[digit]] = c * on + rgb[keys[digit]] * (1 - on)
        return rgb


# ---------------------------------------------------------------- timer
class Timer(Engine):
    id, name = "timer", "Timer"
    description = "A countdown that drains across the keys."
    options = [Option("minutes", "Minutes", "range", 5, min=0, max=180), Option("seconds", "Seconds", "range", 0, min=0, max=59),
               Option("order", "Drains", "choice", "across",
                      (("across", "Right to left"), ("down", "Top to bottom"), ("rows", "Key by key"))),
               Option("color", "Colour", "color", (0, 210, 120)), Option("end_color", "Colour near the end", "color", (255, 30, 0)),
               Option("flash", "Flash when done", "toggle", True), BRIGHTNESS]
    FLASHES, FLASH_TIME = 8, 0.8        # 1.25 a second, well under the limit of 3

    def open(self):
        self.began, self.finished = None, False
        if not self.length:
            raise LiveError("Set a time longer than zero.")

    @property
    def length(self):
        return self.values["minutes"] * 60 + self.values["seconds"]

    def remaining(self, t):
        """Seconds left; the first frame starts the countdown."""
        return self.length if self.began is None else max(self.length - (t - self.began), 0)

    def render(self, t):
        if self.began is None:
            self.began = t
        v, left = self.values, self.remaining(t)
        self.finished = left <= 0
        end = linear(v["end_color"])
        if self.finished:
            self.message = "Time is up."
            over = t - self.began - self.length
            glow = 0.38
            if v["flash"] and over < self.FLASHES * self.FLASH_TIME:
                glow = max(0.5 + 0.5 * math.cos(math.tau * over / self.FLASH_TIME), 0.12)
            return np.tile(end * light(glow), (COUNT, 1))
        part = left / self.length
        self.message = f"{int(math.ceil(left)) // 60}:{int(math.ceil(left)) % 60:02d} left"
        order = {"across": KX / W, "down": 1 - KY / H, "rows": 1 - (ROW * 100 + KX) / 600}[v["order"]]
        rank = np.empty(COUNT)
        rank[np.argsort(order, kind="stable")] = np.arange(COUNT)
        soft = {"across": 5.0, "down": 9.0, "rows": 1.0}[v["order"]]    # keys that fade at the same time
        fill = np.clip((part * (COUNT + soft) - rank) / soft, 0, 1)
        warm = float(smooth(0.3, 0.05, part))
        c = pick(self.lut(colors=(v["color"], v["end_color"])), np.array([warm]))[0]
        edge = (fill > 0) & (fill < 1)
        rgb = c * light(0.72 * fill + 0.28 * edge * fill)[:, None]
        return np.maximum(rgb, c * light(0.12))
