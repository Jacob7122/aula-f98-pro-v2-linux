/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * The slot functions of f98_hal.h on top of an SPI flash. A port adds this file
 * instead of its own f98_hal_slot_* functions, and provides f98_flash_* below.
 *
 * F98_SLOTS_START and F98_SLOTS_SIZE say which part of the flash chip is used,
 * in bytes. They have no default on purpose: the stock firmware's data is
 * somewhere on the same chip, and where is not known. Save the whole chip to a
 * file first, then choose a part you can do without.
 */
#include "f98_slots_hal.h"

#include "../core/f98_hal.h"

#if !defined F98_SLOTS_START || !defined F98_SLOTS_SIZE
#error "Set F98_SLOTS_START and F98_SLOTS_SIZE to the part of the flash chip that may be overwritten"
#endif
_Static_assert((F98_SLOTS_START) % F98_SECTOR == 0 && (F98_SLOTS_SIZE) % F98_SECTOR == 0 &&
               (F98_SLOTS_SIZE) >= 3 * F98_SECTOR, "the slots need at least 3 whole sectors of 4096 bytes");

f98_slots_t f98_slots;

void f98_slots_hal_init(void)
{
    static const f98_flash_t flash = {f98_flash_read, f98_flash_program, f98_flash_erase};
    f98_slots_init(&f98_slots, &flash, F98_SLOTS_START, F98_SLOTS_SIZE, F98_W, F98_H);
}

void f98_slots_hal_task(void) { f98_slots_tick(&f98_slots, f98_hal_millis(), f98_hal_push); }

uint8_t f98_slots_hal_get(uint8_t *stored)
{
    if (f98_slots_failed(&f98_slots))
        *stored = 0;
    return *stored;
}

uint8_t f98_hal_slot_count(void) { return F98_SLOTS; }
bool f98_hal_slot_start(uint8_t slot) { return f98_slots_start(&f98_slots, slot, f98_hal_millis()); }
void f98_hal_slot_stop(void) { f98_slots_stop(&f98_slots); }
