/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Slot files in the simulator. */
#ifndef SIM_SLOTS_H
#define SIM_SLOTS_H

#include <stdbool.h>
#include <stdint.h>

/* Put slot1.f98a ... slot8.f98a from a folder into a pretend flash, the way a
 * keyboard would. Says what it found; returns false if that is nothing. */
bool sim_slots_load(const char *folder);
bool sim_slots_on(void); /* slot files are loaded, so no demo */
bool sim_slots_start(uint8_t slot);
void sim_slots_stop(void);
void sim_slots_play(void); /* up to the end of a frame, if one is due */
uint8_t sim_slots_get(uint8_t *stored);

#endif
