/* SPDX-License-Identifier: GPL-2.0-or-later */
/* F98 OS: home screen, menu, settings and games. */
#ifndef F98_OS_H
#define F98_OS_H

#include "f98_hal.h"

/* Size of the block given to f98_hal_save() and f98_hal_load(). */
#define F98_SAVE_SIZE (4 + F98_SET_COUNT + 4 + 2)

/* Load the settings, apply them and draw the home screen. */
void f98_os_init(void);

/* Call every 5 to 20 ms, and at once again while f98_os_busy(). Draws only what
 * has changed, and at most one strip (F98_STRIP_ROWS) per call, or in the 3D maze F98_GFX_PAIRS
 * pairs of equal rows. */
void f98_os_tick(void);
bool f98_os_busy(void); /* more to draw */

/* Report input. Returns true if F98 OS used it; if not, the keyboard should
 * treat it as usual. On the home screen only F98_IN_KNOB_LONG (opens the
 * menu) is used, so the knob keeps its normal job there. Knob events are
 * momentary: call once with down = true. */
bool f98_os_event(f98_input_t in, bool down);

/* true while the menu or a game is open. */
bool f98_os_is_open(void);

uint8_t f98_os_setting(f98_setting_t key);

/* Settings as stored; unpack returns false if the block is damaged. */
void f98_os_pack(uint8_t *data, const uint8_t *settings, uint32_t best);
bool f98_os_unpack(const uint8_t *data, uint8_t *settings, uint32_t *best);

/* Screens, as returned by f98_os_screen(). */
enum {
    F98_SCR_HOME,
    F98_SCR_MENU,
    F98_SCR_EDIT,
    F98_SCR_GAMES,
    F98_SCR_PONG_MODE,
    F98_SCR_ABOUT,
    F98_SCR_PLAY
};
int f98_os_screen(void);

#ifdef F98_TEST
int f98_os_selected(void);
bool f98_os_moving(void); /* a transition is running */
void f98_os_repaint(void);
#endif

#endif
