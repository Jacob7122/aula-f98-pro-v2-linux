/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Hardware interface of F98 OS.
 *
 * The core calls the f98_hal_* functions below and nothing else, apart from
 * memcpy, memset and memmove. A port implements them, calls f98_os_init()
 * once, f98_os_tick() from its main loop, and f98_os_event() for input
 * (see f98_os.h).
 */
#ifndef F98_HAL_H
#define F98_HAL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "f98_config.h"

/* ---- Input ------------------------------------------------------------- */
typedef enum {
    F98_IN_KNOB_LEFT,  /* one detent; momentary */
    F98_IN_KNOB_RIGHT, /* one detent; momentary */
    F98_IN_KNOB_PRESS, /* short press, reported on release; momentary */
    F98_IN_KNOB_LONG,  /* held about 600 ms, reported once; momentary */
    F98_IN_UP,         /* the keys below report both press and release */
    F98_IN_DOWN,
    F98_IN_LEFT,
    F98_IN_RIGHT,
    F98_IN_ENTER,
    F98_IN_ESC,
    F98_IN_SPACE,
    F98_IN_COUNT
} f98_input_t;

/* ---- Settings ---------------------------------------------------------- */
/* Every value is an index from 0 into the lists in f98_data.c. */
typedef enum {
    F98_SET_EFFECT,
    F98_SET_BRIGHTNESS,
    F98_SET_SPEED,
    F98_SET_COLOR,
    F98_SET_DIRECTION,
    F98_SET_SLEEP,
    F98_SET_OS_MODE,
    F98_SET_SLOT, /* 0 = clock on the home screen, n = picture or GIF n */
    F98_SET_THEME,
    F98_SET_SCREEN,     /* screen backlight */
    F98_SET_CLOCK,      /* 0 = 24 hour, 1 = 12 hour */
    F98_SET_PONG_LEVEL, /* last Pong mode; used by the core only */
    F98_SET_COUNT
} f98_setting_t;

/* ---- Status ------------------------------------------------------------ */
enum { F98_CONN_USB, F98_CONN_24G, F98_CONN_BT1, F98_CONN_BT2, F98_CONN_BT3, F98_CONN_COUNT };
enum { F98_LOCK_CAPS = 1, F98_LOCK_NUM = 2, F98_LOCK_WIN = 4 };
#define F98_BATTERY_UNKNOWN 255

typedef struct {
    uint16_t year;
    uint8_t month;   /* 1-12 */
    uint8_t day;     /* 1-31 */
    uint8_t weekday; /* 0 = Sunday */
    uint8_t hour;    /* 0-23 */
    uint8_t minute;
    uint8_t second;
    bool time_valid; /* false until a computer has set the clock */
    uint8_t battery; /* 0-100, or F98_BATTERY_UNKNOWN */
    bool charging;
    uint8_t conn;    /* F98_CONN_* */
    uint8_t locks;   /* F98_LOCK_* bits */
} f98_status_t;

/* ---- Functions the port provides --------------------------------------- */

/* Copy w*h RGB565 pixels (native byte order, row by row) to the screen at
 * x, y. The buffer is reused once this returns, so a DMA transfer must have
 * finished, or the pixels must have been copied, by then. */
void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px);

/* Milliseconds since start; may wrap. */
uint32_t f98_hal_millis(void);

/* Any changing number; seeds the games. */
uint32_t f98_hal_entropy(void);

/* Fill in the current status. Called about ten times a second. */
void f98_hal_status(f98_status_t *st);

/* Apply a setting to the keyboard, without storing it. */
void f98_hal_set(f98_setting_t key, uint8_t value);

/* Report a setting as the keyboard has it now, so that changes made with Fn
 * shortcuts or PC software show up. Return `current` if there is nothing to
 * report. */
uint8_t f98_hal_get(f98_setting_t key, uint8_t current);

/* true: arrows, Enter, Esc and Space go to the core and not to the computer.
 * A game left paused gives them back; the knob takes them again.
 * The port must still send releases for keys the computer saw pressed. */
void f98_hal_capture_keys(bool on);

/* Number of picture/GIF slots, 0-8. */
uint8_t f98_hal_slot_count(void);

/* Start showing slot 1..n. The port owns the screen until f98_hal_slot_stop().
 * Return false if the slot is empty; the clock is then shown. */
bool f98_hal_slot_start(uint8_t slot);
void f98_hal_slot_stop(void);

/* Non-volatile storage for one small block (F98_SAVE_SIZE bytes, f98_os.h).
 * The core checks the content itself. Load returns false if nothing is there. */
bool f98_hal_load(uint8_t *data, size_t size);
void f98_hal_save(const uint8_t *data, size_t size);

/* The user confirmed a factory reset. The core has already put its own
 * settings back; clear anything else (key maps, macros, pairing) here. */
void f98_hal_factory_reset(void);

#endif
