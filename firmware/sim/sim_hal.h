/* SPDX-License-Identifier: GPL-2.0-or-later */
/* A pretend keyboard: the hardware side of F98 OS on a computer. */
#ifndef SIM_HAL_H
#define SIM_HAL_H

#include "../core/f98_os.h"

#define SIM_SLOTS 3 /* 1 and 2 hold a demo animation, 3 is empty */

typedef struct {
    uint16_t fb[F98_W * F98_H];
    f98_status_t status;
    uint8_t set[F98_SET_COUNT]; /* what the "keyboard" was told */
    uint8_t save[F98_SAVE_SIZE];
    bool has_save;
    bool capture;
    uint8_t slot; /* being shown, or 0 */
    uint32_t ms;
    uint32_t entropy;
    unsigned saves, resets, faults;
    unsigned long pixels, pushes;
} sim_t;

extern sim_t sim;

void sim_reset(void);           /* power-on state, nothing saved */
void sim_draw_slot(void);       /* next frame of the demo animation */
void sim_tick(uint32_t ms);     /* let time pass and run F98 OS */
void sim_tap(f98_input_t in);   /* press and release */

/* Write the screen as a PNG, enlarged; returns false on failure. */
bool sim_write_png(const char *path, const uint16_t *px, int w, int h, int scale);

#endif
