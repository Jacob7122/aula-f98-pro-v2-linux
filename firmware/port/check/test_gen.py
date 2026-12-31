# SPDX-License-Identifier: GPL-2.0-or-later
"""Checks the generated keyboard.json and prints the LAYOUT macro QMK would make."""
import json
import os
import re
import subprocess
import sys

out = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
port = os.path.dirname(here)
kb = json.load(open(os.path.join(out, "keyboard.json")))
keys = kb["layouts"]["LAYOUT"]["layout"]
cells = [tuple(k["matrix"]) for k in keys]
lights = kb["rgb_matrix"]["layout"]
assert len(keys) == 96 and len(set(cells)) == 96
assert len(lights) == 95 and {tuple(l["matrix"]) for l in lights} < set(cells)
assert all(0 <= l["x"] <= 224 and 0 <= l["y"] <= 64 for l in lights)
boxes = [(k["x"], k["y"], k["x"] + k.get("w", 1), k["y"] + k.get("h", 1), k["label"]) for k in keys]
for i, a in enumerate(boxes):
    for b in boxes[:i]:
        assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a[4], b[4])


def refused(change, message):
    """The generator must stop, with this message, on a changed board file."""
    text = change(open(os.path.join(here, "fake_board.h")).read())
    bad = os.path.join(out, "bad.h")
    open(bad, "w").write(text.replace("../qmk", os.path.join(port, "qmk")))
    run = subprocess.run([sys.executable, os.path.join(port, "tools/gen_keyboard.py"), bad,
                          os.path.join(port, "qmk/f98prov2/keyboard.json.in"), out],
                         capture_output=True, text=True)
    assert run.returncode and message in run.stderr, (message, run.stderr)


refused(lambda t: t.replace("{ A1, A2", "{ B3, A2"), "B3 is the BOOT pin")
refused(lambda t: t.replace("{ A1, A2", "{ D0, A2"), "D0 is used by both")
refused(lambda t: t.replace("F98_DIODES COL2ROW", "F98_DIODES ROW2COL"), "only written for COL2ROW")
refused(lambda t: t.replace("#define F98_COL_PWM_EXTRA", "//"), "column A0: PWM output unknown")
refused(lambda t: t.replace("{ A0, 1, 0,", "{ A0, 1, 4,"), "share a PWM output")
refused(lambda t: re.sub(r"F98_KEY_A .*", "F98_KEY_A 0, 0", t), "same cell")
refused(lambda t: re.sub(r"F98_KEY_A .*", "F98_KEY_A 6, 0", t), "outside the matrix")
refused(lambda t: re.sub(r"#define F98_KEY_A .*", "", t), "matrix cells of row 3")

# Values the preprocessor would take for something else.
def value(name, text, message):
    refused(lambda t: re.sub(rf"#define {name} .*", f"#define {name} {text}", t), message)


value("F98_STOCK_IMAGE", "...", "")
value("F98_STOCK_IMAGE", "F98_STOCK_IMAGE_SAVD", "F98_STOCK_IMAGE is ")
value("F98_STOCK_IMAGE", "F98_CHIP_SN32F299", "F98_STOCK_IMAGE: F98_CHIP_SN32F299 is not")
value("F98_LED_COL_ON", "HIGH", "F98_LED_COL_ON and F98_LED_ROW_ON are 0")
value("F98_LED_ROW_ON", "LOW", "F98_LED_COL_ON and F98_LED_ROW_ON are 0")
value("F98_LED_ROW_ON", "", "F98_LED_COL_ON and F98_LED_ROW_ON are 0")
value("F98_LCD", "F98_LCD_ST7735", "F98_LCD is ")
value("F98_LCD", "F98_LEDS_ON_MCU", "F98_LCD: F98_LEDS_ON_MCU is not")
value("F98_LCD_INVERT", "on", "F98_LCD_INVERT is 0 or 1")
value("F98_LCD_LIGHT_ON", "HIGH", "F98_LCD_LIGHT_ON is 0")
value("F98_LCD_SPI", "SPI1", "written for SPI unit 0")
value("F98_LCD_SCK_MUX", "4", "are 0 to 3")
value("F98_RADIO", "F98_RADIO_CH582", "F98_RADIO is ")
value("F98_RADIO_TX_MUX", "P17", "are 0 to 3")
value("F98_BATTERY", "F98_BATTERY_RADIO", "F98_BATTERY is ")
value("F98_RTC", "PCF8563", "F98_RTC is ")
value("F98_KNOB_PULSES", "3", "F98_KNOB_PULSES is 1, 2 or 4")
value("F98_LCD_MADCTL", "0x1A0", "F98_LCD_MADCTL: 0x1A0 is not a number from 0 to 255")
value("F98_LCD_X0", "...", "F98_LCD_X0: ... is not a number")
value("F98_FLASH_CS", "A20", "A20 is not a pin name")
for needed in ("F98_LCD_CS", "F98_FLASH_CS", "F98_LCD_DC", "F98_LCD_RESET", "F98_LCD_LIGHT",
               "F98_KNOB_A", "F98_RTC_SDA"):
    value(needed, "NO_PIN", f"{needed}: this pin is needed")

names = [f"k{i}" for i in range(len(keys))]
grid = [["KC_TRNS"] * len(kb["matrix_pins"]["cols"]) for _ in kb["matrix_pins"]["rows"]]
for name, (r, c) in zip(names, cells):
    grid[r][c] = name
print('#include "f98prov2.h"')
print(f"#define LAYOUT({', '.join(names)}) {{ " + ", ".join("{" + ", ".join(r) + "}" for r in grid) + " }")
