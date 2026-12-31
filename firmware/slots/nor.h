/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * A pretend SPI flash that keeps to the rules of a real one: erasing sets a
 * sector to 0xFF, programming only clears bits, inside one page. Power can be
 * cut in the middle of any erase or program. For the simulator and the tests.
 */
#ifndef F98_NOR_H
#define F98_NOR_H

#include <string.h>

#include "f98_slots.h"

#ifndef NOR_SIZE
#define NOR_SIZE (16u << 20)
#endif

static uint8_t nor[NOR_SIZE];
static uint32_t nor_low, nor_high = NOR_SIZE; /* writing elsewhere is a fault */
static long nor_steps = -1; /* erases and programs until the power fails; -1 = never */
static uint32_t nor_random = 1;
static unsigned nor_faults, nor_writes;
static bool nor_off;

static inline uint32_t nor_rand(void)
{
    nor_random ^= nor_random << 13;
    nor_random ^= nor_random >> 17;
    return nor_random ^= nor_random << 5;
}

static inline void nor_reset(void)
{
    memset(nor, 0xFF, sizeof nor);
    nor_steps = -1;
    nor_off = false;
}

/* True if this step still gets power; false on the step that is cut short. */
static inline bool nor_step(void)
{
    nor_writes++;
    if (nor_steps < 0)
        return true;
    if (nor_steps > 0) {
        nor_steps--;
        return true;
    }
    nor_off = true;
    return false;
}

static bool nor_read(uint32_t addr, void *data, uint32_t length)
{
    if (nor_off)
        return false;
    if (addr > NOR_SIZE || length > NOR_SIZE - addr) {
        nor_faults++;
        return false;
    }
    memcpy(data, nor + addr, length);
    return true;
}

static bool nor_program(uint32_t addr, const void *data, uint32_t length)
{
    const uint8_t *p = data;
    if (nor_off)
        return false;
    if (addr < nor_low || addr >= nor_high || !length || length > F98_PAGE - addr % F98_PAGE) {
        nor_faults++;
        return false;
    }
    bool whole = nor_step();
    for (uint32_t i = 0; i < length; i++) {
        if (p[i] & ~nor[addr + i]) /* needs a bit that was not erased */
            nor_faults++;
        nor[addr + i] &= whole ? p[i] : (uint8_t)(p[i] | nor_rand());
        if (!whole && nor_rand() % length == 0)
            break;
    }
    return whole;
}

static bool nor_erase(uint32_t addr)
{
    if (nor_off)
        return false;
    if (addr < nor_low || addr >= nor_high || addr % F98_SECTOR) {
        nor_faults++;
        return false;
    }
    if (nor_step()) {
        memset(nor + addr, 0xFF, F98_SECTOR);
        return true;
    }
    uint32_t kind = nor_rand() % 3; /* hardly begun, half done, nearly done */
    for (uint32_t i = 0; i < F98_SECTOR; i++)
        nor[addr + i] |= kind == 1 ? (uint8_t)nor_rand() : nor_rand() % 64 == 0 ? 0xFF : kind ? 0xFF : 0;
    if (kind == 2)
        nor[addr + nor_rand() % F98_SECTOR] &= (uint8_t)nor_rand();
    return false;
}

static const f98_flash_t nor_flash = {nor_read, nor_program, nor_erase};

#endif
