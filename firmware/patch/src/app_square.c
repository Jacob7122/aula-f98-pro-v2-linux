/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Step 5 of the flashing plan: one coloured square, and a knob turn removes it. */
#include "patch.h"

#define SIZE 64
#define ROWS 4
static uint8_t row;
static bool out;

void app_start(void)
{
    row = 0;
    out = false;
}

bool app_knob(int what)
{
    if (what == KNOB_LEFT || what == KNOB_RIGHT) {
        out = true;
        return true;
    }
    return false;
}

bool app_wants_out(void) { return out; }

bool app_step(void)
{
    static const uint16_t orange = 0xFC00;
    if (row >= SIZE)
        return false;
    lcd_strip((240 - SIZE) / 2, (135 - SIZE) / 2 + row, SIZE, ROWS, &orange, true);
    row = (uint8_t)(row + ROWS);
    return true;
}
