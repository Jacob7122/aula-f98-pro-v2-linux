#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn a filled-in board_unknowns.h into what QMK needs.

usage: gen_keyboard.py BOARD.h KEYBOARD.json.in OUTPUT_DIR

Writes OUTPUT_DIR/keyboard.json and OUTPUT_DIR/f98_generated.h, or lists what is
missing or impossible and writes nothing. BOARD.h is only read by the C
preprocessor; nothing in it is run. The header carries a hash of BOARD.h, which
config.h compares, so that a later change to BOARD.h stops the build.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

# SN32F299 column pins with a known PWM output: timer, channel, bits in that timer's
# PFPA register. Chip facts, checked on an AK820 Pro by Fernando Birra
# (github.com/fpb/ajazz-ak820-pro, docs/HARDWARE_PWM.md, GPL-2.0).
PWM = {
    "A4": (1, 4, 0), "A5": (1, 5, 0), "A6": (1, 6, 0), "A7": (1, 7, 0),
    "C0": (1, 8, 0x100), "C4": (1, 9, 0x200), "C7": (1, 10, 0x400), "C9": (1, 11, 0x800),
    "C6": (0, 0, 0x2), "C5": (0, 1, 0x30), "C8": (0, 2, 0x300), "C14": (0, 3, 0x3000),
    "C1": (2, 1, 0), "C2": (2, 2, 0), "C3": (2, 3, 0),
}
CHANNELS = {0: 4, 1: 12, 2: 4}
RESERVED = {"B3": "the BOOT pin", "D5": "SWDIO", "D6": "SWCLK", "D7": "RESET"}
MODIFIERS = {"CAPS", "TAB", "LSFT", "RSFT", "LCTL", "RCTL", "LGUI", "LALT", "RALT", "FN",
             "BSPC", "ENT", "ESC", "PENT", "NUM"}
PIN = re.compile(r"[ABCD]1?\d$")

# Values that must be written exactly like this. The preprocessor alone would take
# any unknown word, such as HIGH or a misspelt name, for 0.
BIT, MUX = ("0", "1"), ("0", "1", "2", "3")
CHOICES = {
    "F98_CHIP": ("F98_CHIP_SN32F299",),
    "F98_BOOT_PADS_WORK": ("1",),
    "F98_STOCK_IMAGE": ("F98_STOCK_IMAGE_SAVED", "F98_STOCK_IMAGE_GIVEN_UP"),
    "F98_KNOB_PULSES": ("1", "2", "4"),
    "F98_LED_DRIVER": ("F98_LEDS_ON_MCU",),
    "F98_LED_COL_ON": BIT,
    "F98_LED_ROW_ON": BIT,
    "F98_LED_CELLS_MATCH_KEYS": ("1",),
    "F98_LCD": ("F98_LCD_ST7789", "F98_LCD_OTHER_DCS"),
    "F98_LCD_INVERT": BIT,
    "F98_LCD_SPI": ("0",),
    "F98_LCD_SCK_MUX": MUX,
    "F98_LCD_MOSI_MUX": MUX,
    "F98_LCD_LIGHT_ON": BIT,
    "F98_RADIO": ("F98_RADIO_NONE", "F98_RADIO_CH582F"),
    "F98_BATTERY": ("F98_BATTERY_NONE", "F98_BATTERY_FROM_RADIO"),
    "F98_RTC": ("F98_RTC_NONE", "F98_RTC_PCF8563"),
}
RADIO_CHOICES = {"F98_RADIO_UART": ("2",), "F98_RADIO_TX_MUX": MUX, "F98_RADIO_RX_MUX": MUX}
NUMBERS = {"F98_LCD_W": 320, "F98_LCD_H": 320, "F98_LCD_X0": 319, "F98_LCD_Y0": 319,
           "F98_LCD_MADCTL": 255, "F98_LCD_CLKDIV": 255, "F98_SIDE_LEDS": 255}  # highest value
NUMBER = re.compile(r"(0x[0-9A-Fa-f]+|0|[1-9]\d*)$")


def fail(lines):
    sys.exit("\n".join(["The board description cannot be used:"] + [f"  - {x}" for x in lines]))


def defines(path):
    """All macros of the file; stops with the file's own #error texts."""
    cc = next((c for c in ("clang", "gcc", "cc") if shutil.which(c)), None)
    if not cc:
        fail(["no C preprocessor found (clang or gcc)"])
    every = ["-ferror-limit=0"] if cc == "clang" else []  # clang stops after 20 errors
    run = subprocess.run([cc, "-E", "-dM", *every, "-x", "c", path], capture_output=True, text=True)
    if run.returncode:
        fail(re.findall(r'error: "?(.+?)"?$', run.stderr, re.M) or [run.stderr.strip()])
    out = {}
    for line in run.stdout.splitlines():
        m = re.match(r"#define (F98_\w+)(?: (.*))?$", line)
        if m:
            out[m[1]] = (m[2] or "").strip()
    return out


def board_hash(path):
    """The first 8 digits of sha256sum, as in rules.mk."""
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:8]


def generate(board, template):
    d = defines(board)
    errors = []

    def pins(name):
        out = re.findall(r"\w+", d[name])
        errors.extend(f"{name}: {p} is not a pin name" for p in out if not PIN.match(p))
        return out

    choices = dict(CHOICES)
    if d["F98_RADIO"] != "F98_RADIO_NONE":
        choices.update(RADIO_CHOICES)
    for name, allowed in choices.items():
        if d[name] not in allowed:
            errors.append(f"{name}: {d[name] or 'nothing'} is not {' or '.join(allowed)}")
    for name, highest in NUMBERS.items():
        if not NUMBER.match(d[name]) or int(d[name], 0) > highest:
            errors.append(f"{name}: {d[name] or 'nothing'} is not a number from 0 to {highest}")

    rows, cols, leds = pins("F98_ROW_PINS"), pins("F98_COL_PINS"), pins("F98_LED_ROW_PINS")
    if len(leds) != 3 * len(rows):
        errors.append(f"F98_LED_ROW_PINS has {len(leds)} pins; {len(rows)} key rows need {3 * len(rows)}")
    if d["F98_DIODES"] != "COL2ROW":
        errors.append("F98_DIODES: the shared key and LED scan is only written for COL2ROW")

    # One job for each pin. The knob's push may share a column, so it is left out.
    used = {}
    jobs = [(p, "F98_ROW_PINS") for p in rows] + [(p, "F98_COL_PINS") for p in cols]
    jobs += [(p, "F98_LED_ROW_PINS") for p in leds]
    single = ["F98_KNOB_A", "F98_KNOB_B", "F98_KNOB_PIN", "F98_CAPS_LED", "F98_WINLOCK_LED",
              "F98_LCD_CS", "F98_LCD_DC", "F98_LCD_RESET", "F98_LCD_LIGHT", "F98_FLASH_CS",
              "F98_SWITCH_BT", "F98_SWITCH_24G", "F98_CHARGING_PIN", "F98_CHARGED_PIN",
              "F98_RTC_SDA", "F98_RTC_SCL"]
    needed = {"F98_KNOB_A", "F98_KNOB_B", "F98_KNOB_PIN", "F98_LCD_CS", "F98_LCD_DC", "F98_LCD_RESET",
              "F98_LCD_LIGHT", "F98_FLASH_CS"}  # the code drives or reads these without asking
    if d["F98_RTC"] != "F98_RTC_NONE":
        needed |= {"F98_RTC_SDA", "F98_RTC_SCL"}
    for name in single:
        if name not in d:
            continue  # the knob's push switch is a matrix cell
        value = d[name]
        if value == "NO_PIN":
            if name in needed:
                errors.append(f"{name}: this pin is needed, NO_PIN is not possible")
            continue
        if PIN.match(value):
            jobs.append((value, name))
        else:
            errors.append(f"{name}: {value} is not a pin name")
    for pin, job in jobs:
        if pin in RESERVED:
            errors.append(f"{job}: {pin} is {RESERVED[pin]}")
        if pin in used:
            errors.append(f"{pin} is used by both {used[pin]} and {job}")
        used[pin] = job

    # PWM output of each column.
    table = dict(PWM)
    for pin, timer, channel, bits in re.findall(
            r"\{\s*(\w+)\s*,\s*(\d)\s*,\s*(\d+)\s*,\s*(\w+)\s*\}", d.get("F98_COL_PWM_EXTRA", "")):
        table[pin] = (int(timer), int(channel), int(bits, 0))
    pfpa, taken, pwm = {0: 0, 1: 0, 2: 0}, {}, []
    for pin in cols:
        if pin not in table:
            errors.append(f"column {pin}: PWM output unknown, add it to F98_COL_PWM_EXTRA")
            continue
        timer, channel, bits = table[pin]
        if channel >= CHANNELS.get(timer, 0):
            errors.append(f"column {pin}: timer {timer} has no usable channel {channel}")
            continue
        if (timer, channel) in taken:
            errors.append(f"columns {taken[timer, channel]} and {pin} share a PWM output")
        taken[timer, channel] = pin
        pfpa[timer] |= bits
        pwm.append(f"{{&PWMD{timer}, {channel}}}")

    # Cells.
    with open(template) as f:
        kb = json.load(f)
    layout = kb["layouts"]["LAYOUT"]["layout"]
    cells = {}
    for key in layout:
        name = key["cell"]
        text = d.get(f"F98_KEY_{name}")
        if text is None:
            continue  # only the knob can get here, when it has its own pin
        m = re.match(r"(\d+)\s*,\s*(\d+)$", text)
        if not m:
            errors.append(f"F98_KEY_{name}: write it as row, column")
            continue
        cell = int(m[1]), int(m[2])
        if cell[0] >= len(rows) or cell[1] >= len(cols):
            errors.append(f"F98_KEY_{name}: {cell[0]}, {cell[1]} is outside the matrix")
        if cell in cells:
            errors.append(f"F98_KEY_{name} and F98_KEY_{cells[cell]} are the same cell")
        cells[cell] = name
    where = {name: cell for cell, name in cells.items()}
    if "KNOB" not in where:
        # The layout has a place for the knob, so give it a cell that never closes.
        free = [(r, c) for r in range(len(rows)) for c in range(len(cols)) if (r, c) not in cells]
        if free:
            where["KNOB"] = free[-1]
        else:
            errors.append("no free matrix cell to stand for the knob")
    if errors:
        fail(errors)

    kb["diode_direction"] = d["F98_DIODES"]
    kb["matrix_pins"] = {"rows": rows, "cols": cols}
    kb["encoder"] = {"rotary": [{"pin_a": d["F98_KNOB_A"], "pin_b": d["F98_KNOB_B"],
                                 "resolution": int(d["F98_KNOB_PULSES"], 0)}]}
    kb["bootmagic"] = {"matrix": list(where["ESC"])}  # Esc while plugging in: bootloader
    if d["F98_CAPS_LED"] != "NO_PIN":
        kb["indicators"] = {"caps_lock": d["F98_CAPS_LED"], "on_state": 1}
    right = max(k["x"] + k.get("w", 1) for k in layout)
    bottom = max(k["y"] + k.get("h", 1) for k in layout)
    lights = []
    for key in layout:
        name = key.pop("cell")
        key["matrix"] = list(where[name])
        if name != "KNOB":
            lights.append({"flags": 1 if name in MODIFIERS else 4, "matrix": key["matrix"],
                           "x": round((key["x"] + key.get("w", 1) / 2) / right * 224),
                           "y": round((key["y"] + key.get("h", 1) / 2) / bottom * 64)})
    kb["rgb_matrix"]["layout"] = lights

    header = "\n".join([
        "/* Made by tools/gen_keyboard.py from board_unknowns.h. Do not edit. */",
        "#pragma once",
        f"#define F98_GENERATED_FROM 0x{board_hash(board)}",
        f"#define F98_COLS {len(cols)}",
        f"#define SN32F2XX_PWM_COL_MAP {{ {', '.join(pwm)} }}",
        f"#define SN32F2XX_PWM_PFPA_CT16B0 0x{pfpa[0]:04X}",
        f"#define SN32F2XX_PWM_PFPA_CT16B1 0x{pfpa[1]:04X}",
        f"#define SN32F2XX_PWM_PFPA_CT16B2 0x{pfpa[2]:04X}", ""])
    return json.dumps(kb, indent=4) + "\n", header


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    text, header = generate(sys.argv[1], sys.argv[2])
    with open(os.path.join(sys.argv[3], "keyboard.json"), "w") as f:
        f.write(text)
    with open(os.path.join(sys.argv[3], "f98_generated.h"), "w") as f:
        f.write(header)


if __name__ == "__main__":
    main()
