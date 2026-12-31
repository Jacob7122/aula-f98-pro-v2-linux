/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#include "quantum.h"

#include "f98_hal.h"
#ifdef F98_SLOTS_START
#include "f98_slots_hal.h"
#endif

/* What rules.mk switched on. */
#define F98_HAS_LIGHT (F98_STAGE >= 2)
#define F98_HAS_SCREEN (F98_STAGE >= 4)
#define F98_HAS_RADIO (F98_STAGE >= 5 && F98_RADIO != F98_RADIO_NONE)

enum f98_layers { F98_WIN, F98_MAC, F98_FN };

enum f98_keycodes {
    F98_KNOB = QK_KB_0, /* the knob's push switch */
    F98_FX_NEXT,        /* lighting */
    F98_FX_PREV,
    F98_COLOR,
    F98_LIGHT_UP,
    F98_LIGHT_DOWN,
    F98_FASTER,
    F98_SLOWER,
    F98_TURN, /* direction */
    F98_OS_WIN,
    F98_OS_MAC,
    F98_USB, /* connection; hold a radio key 1 s to pair */
    F98_24G,
    F98_BT1,
    F98_BT2,
    F98_BT3,
    F98_RESET, /* hold 3 s: everything back to default */
    F98_BOOT,  /* hold 3 s: ROM bootloader */
};

/* f98_light.c */
void f98_light_set(const uint8_t *settings); /* indexed by f98_setting_t */
void f98_light_task(void);

/* f98_lcd.c */
void f98_lcd_init(void);
void f98_lcd_light(bool on);
void f98_lcd_sleep(bool sleep);
bool f98_lcd_task(void); /* call often; true while the screen may be drawn on */

/* f98_radio.c */
void f98_radio_select(uint8_t conn); /* F98_CONN_*; F98_CONN_USB = off */
void f98_radio_pair(void);
uint8_t f98_radio_battery(void); /* 0-100 or F98_BATTERY_UNKNOWN */

/* f98_clock.c */
void f98_clock_init(void);
/* year 2000-2099; false if a value is impossible */
bool f98_clock_set(uint16_t year, uint8_t month, uint8_t day, uint8_t hour, uint8_t minute, uint8_t second);
void f98_clock_get(f98_status_t *st);
