/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Lights and sleep through the stock firmware, and a place for F98 OS's own
 * settings that outlives a restart. See NOTES.md. */
#ifndef SETTINGS_H
#define SETTINGS_H
#include "f98_hal.h"

/* Behind f98_hal_load(), _save(), _set(), _get() and _factory_reset(). Nothing
 * here writes to flash at once; settings_step() does, when the keyboard rests. */
bool settings_load(uint8_t *data, size_t size);
void settings_save(const uint8_t *data, size_t size);
void settings_set(f98_setting_t key, uint8_t value);
uint8_t settings_get(f98_setting_t key, uint8_t current);
void settings_reset(void);

/* Before and after f98_os_init(): what that applies must not overrule the
 * lights as the stock firmware has them. */
void settings_begin(void);
void settings_ready(void);

/* Call in every pass that has time for something long, with the reason to wait,
 * if any (`hold`: a value is just being tried out). At most one page is written
 * per call. Returns true if it took long. */
bool settings_step(bool hold);

/* Something still has to be written; also valid after F98 OS was closed, and
 * before it was ever opened (false). */
bool settings_waiting(void);

#endif
