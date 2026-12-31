/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "sim_slots.h"

#include <stdio.h>

#include "../sim/sim_hal.h"
#include "nor.h"

#define START 0x100000u /* anywhere in the pretend flash */

static f98_slots_t slots;
static bool on;

static void push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    if (x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > F98_W || y + h > F98_H) {
        sim.faults++;
        return;
    }
    for (int r = 0; r < h; r++)
        memcpy(&sim.fb[(y + r) * F98_W + x], px + r * w, (size_t)w * 2);
    sim.pixels += (unsigned long)w * (unsigned long)h;
    sim.pushes++;
}

static f98_slots_err_t load(uint8_t slot, FILE *f)
{
    uint8_t part[1000];
    size_t n;
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    rewind(f);
    f98_slots_err_t e = f98_slots_begin(&slots, slot, size > 0 && size < (long)NOR_SIZE ? (uint32_t)size : NOR_SIZE);
    while (!e && (n = fread(part, 1, sizeof part, f)) > 0)
        e = f98_slots_write(&slots, part, (uint32_t)n);
    if (!e)
        while ((e = f98_slots_finish(&slots)) == F98_SLOTS_BUSY)
            ;
    f98_slots_abort(&slots);
    return e;
}

bool sim_slots_load(const char *folder)
{
    static const char *const why[] = {"ok", "", "not a slot file", "no room left", "flash error",
                                      "damaged, or made for another screen size"};
    char path[1024];
    nor_reset();
    nor_low = START;
    f98_slots_init(&slots, &nor_flash, START, NOR_SIZE - START, F98_W, F98_H);
    for (uint8_t i = 1; i <= F98_SLOTS; i++) {
        snprintf(path, sizeof path, "%s/slot%d.f98a", folder, i);
        FILE *f = fopen(path, "rb");
        if (!f)
            continue;
        f98_slots_err_t e = load(i, f);
        fclose(f);
        fprintf(stderr, "%s: %s\n", path, why[e]);
        on |= !e;
    }
    if (!on)
        fprintf(stderr, "%s: no usable slot1.f98a to slot8.f98a\n", folder);
    return on;
}

bool sim_slots_on(void) { return on; }
bool sim_slots_start(uint8_t slot) { return f98_slots_start(&slots, slot, sim.ms); }
void sim_slots_stop(void) { f98_slots_stop(&slots); }
void sim_slots_play(void)
{
    while (f98_slots_tick(&slots, sim.ms, push))
        ;
}
uint8_t sim_slots_get(uint8_t *stored)
{
    if (f98_slots_failed(&slots))
        *stored = 0;
    return *stored;
}
