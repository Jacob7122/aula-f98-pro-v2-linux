/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Between hook.c, which decides when something of ours may run, and the thing
 * that runs: app_square.c or app_f98os.c. */
#ifndef PATCH_H
#define PATCH_H
#include <stdbool.h>
#include <stdint.h>

enum { KNOB_LEFT, KNOB_RIGHT, KNOB_SHORT, KNOB_LONG };

void app_start(void);
/* A knob action; false = not used, the stock firmware may have it. */
bool app_knob(int what);
/* Called once per main loop pass while the screen is ours. May draw one strip.
 * Returns true if it did something long, so that the keys get a turn first. */
bool app_step(void);
/* true: go back to the stock screen */
bool app_wants_out(void);

/* Closed, but something is still to be written to flash. Optional. */
bool app_waiting(void);
void app_rest(void);
/* F98 OS is about to be closed. Optional. */
void app_closing(void);

uint32_t patch_millis(void);
void lcd_strip(int x, int y, int w, int h, const uint16_t *px, bool one_colour);

/* Kept while the keyboard has power, until the next restart. */
extern uint8_t kept[32];
extern bool kept_valid;

#endif
