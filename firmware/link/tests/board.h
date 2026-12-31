/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * A pretend keyboard for the tests: the real core, slots and link, on a flash chip
 * that takes its time. Any access while the chip is busy counts as a fault, and so
 * does more than one erase or program in one pass of the main loop.
 */
#ifndef BOARD_H
#define BOARD_H

#include <stdio.h>
#include <stdlib.h>

#include "../../core/f98_data.h"
#include "../../core/f98_os.h"
#include "../../slots/f98_slots_hal.h"
#include "../../slots/nor.h"
#include "../f98_link.h"

#define REPORTS 4096

static uint8_t settings[F98_SET_COUNT], saved[F98_SAVE_SIZE];
static bool have_saved, no_send;
static f98_status_t clock_now;
static uint32_t us, busy_until, erase_us = 45000, program_us = 700, pass_us = 1000;
static unsigned faults, chip_ops, most_ops, saves, pushes, resets;
static uint8_t sent[REPORTS][F98_LINK_REPORT];
static unsigned sent_count;

/* ---- f98_hal.h ---- */
void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    static volatile uint16_t sink;
    if (x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > F98_W || y + h > F98_H)
        faults++;
    else
        sink = px[w * h - 1];
    (void)sink;
    pushes++;
}
uint32_t f98_hal_millis(void) { return us / 1000; }
uint32_t f98_hal_entropy(void) { return us; }
void f98_hal_status(f98_status_t *st) { *st = clock_now; }
void f98_hal_set(f98_setting_t key, uint8_t value)
{
    if (key >= F98_SET_COUNT || value >= f98_value_count(key))
        faults++;
    else
        settings[key] = value;
}
uint8_t f98_hal_get(f98_setting_t key, uint8_t current)
{
    (void)current;
    return key == F98_SET_SLOT ? f98_slots_hal_get(&settings[key]) : settings[key];
}
void f98_hal_capture_keys(bool on) { (void)on; }
bool f98_hal_load(uint8_t *data, size_t size) { return memcpy(data, saved, size), have_saved; }
void f98_hal_save(const uint8_t *data, size_t size)
{
    memcpy(saved, data, size);
    have_saved = true;
    saves++;
}
void f98_hal_factory_reset(void) { resets++; }

/* ---- f98_link.h ---- */
bool f98_link_send(const uint8_t *data)
{
    if (no_send || sent_count == REPORTS)
        return false;
    if (!nor_off)
        memcpy(sent[sent_count++], data, F98_LINK_REPORT);
    return true;
}
bool f98_link_set_time(uint16_t year, uint8_t month, uint8_t day, uint8_t hour, uint8_t minute, uint8_t second)
{
    if (year < 2000 || year > 2099 || month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 ||
        second > 59)
        faults++;
    clock_now = (f98_status_t){.year = year, .month = month, .day = day, .hour = hour, .minute = minute,
                               .second = second, .time_valid = true, .battery = 77, .conn = F98_CONN_USB};
    return true;
}
bool f98_chip_busy(void) { return (int32_t)(busy_until - us) > 0; }
static void chip(uint32_t time)
{
    if (f98_chip_busy())
        faults++;
    if (time) {
        busy_until = us + time;
        chip_ops++;
    }
}
bool f98_chip_read(uint32_t addr, void *data, uint32_t length)
{
    chip(0);
    return nor_read(addr, data, length);
}
bool f98_chip_program(uint32_t addr, const void *data, uint32_t length)
{
    chip(program_us);
    return nor_program(addr, data, length);
}
bool f98_chip_erase(uint32_t addr)
{
    chip(erase_us);
    return nor_erase(addr);
}

/* ---- Running ---- */
static void power_on(void)
{
    nor_off = false;
    nor_steps = -1;
    busy_until = us;
    sent_count = 0;
    memset(&clock_now, 0, sizeof clock_now);
    clock_now.battery = F98_BATTERY_UNKNOWN;
    memset(&f98_slots, 0, sizeof f98_slots);
    f98_link_init(); /* forgets everything, as RAM does */
    f98_slots_hal_init();
    f98_link_init();
    f98_os_init();
}

static void board_init(void)
{
    nor_reset();
    nor_low = F98_SLOTS_START;
    nor_high = F98_SLOTS_START + F98_SLOTS_SIZE;
    have_saved = false;
    memset(settings, 0, sizeof settings);
    power_on();
}

static void pass(void)
{
    static unsigned n;
    us += pass_us;
    if (nor_off)
        return;
    chip_ops = 0;
    f98_link_task();
    if (chip_ops > most_ops)
        most_ops = chip_ops;
    if (++n % 8 == 0 || f98_os_busy())
        f98_os_tick();
    f98_slots_hal_task();
}

/* What a restart would find, read without the link's help. Returns the size. */
static uint32_t stored_clip(uint8_t slot, uint8_t *data)
{
    static f98_slots_t s;
    bool off = nor_off;
    nor_off = false;
    f98_slots_init(&s, &nor_flash, F98_SLOTS_START, F98_SLOTS_SIZE, F98_W, F98_H);
    uint32_t size = f98_slots_size(&s, slot);
    if (size && f98_slots_start(&s, slot, 0))
        nor_read(s.base, data, size);
    else if (size)
        faults++; /* the directory names a clip that cannot be used */
    nor_off = off;
    return size;
}

#endif
