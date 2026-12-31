/* SPDX-License-Identifier: GPL-2.0-or-later */
/* What a port calls and provides to use f98_slots_hal.c. */
#ifndef F98_SLOTS_HAL_H
#define F98_SLOTS_HAL_H

#include "f98_slots.h"

/* For writing slots with f98_slots_begin() and so on. */
extern f98_slots_t f98_slots;

/* ---- The port calls ---- */
void f98_slots_hal_init(void); /* before f98_os_init() */
void f98_slots_hal_task(void); /* in the main loop, after f98_os_tick() */

/* f98_hal_get(F98_SET_SLOT) must return f98_slots_hal_get(&the stored value).
 * Once a clip turns out to be damaged this sets it to 0, and F98 OS shows the
 * clock. */
uint8_t f98_slots_hal_get(uint8_t *stored);

/* ---- The port provides ---- see f98_flash_t */
bool f98_flash_read(uint32_t addr, void *data, uint32_t length);
bool f98_flash_program(uint32_t addr, const void *data, uint32_t length);
bool f98_flash_erase(uint32_t addr);

#endif
