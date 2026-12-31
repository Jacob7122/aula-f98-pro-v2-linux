/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Lists the menu offers: effects, colours and the values of each setting. */
#ifndef F98_DATA_H
#define F98_DATA_H

#include "f98_hal.h"

/* What a lighting effect lets the user change. */
enum {
    F98_FX_BRIGHT = 1,
    F98_FX_SPEED = 2,
    F98_FX_COLOR = 4,
    F98_FX_DIR_LR = 8,
    F98_FX_DIR_UD = 16,
};

/* How the small preview strip on the screen imitates an effect. */
typedef enum {
    F98_PV_OFF,
    F98_PV_SOLID,
    F98_PV_BREATHE,
    F98_PV_CYCLE,
    F98_PV_PATCHES,
    F98_PV_WAVE,
    F98_PV_SPLIT, /* wave from the middle outwards */
    F98_PV_RIPPLE,
    F98_PV_TWINKLE,
    F98_PV_TOUCH, /* single keys flash */
    F98_PV_TOUCH_OFF,
    F98_PV_FALL,
    F98_PV_SNAKE,
    F98_PV_SHUTTLE,
} f98_preview_t;

typedef struct {
    const char *name;
    uint8_t id; /* number the stock firmware uses */
    uint8_t flags;
    uint8_t preview;
} f98_effect_t;

typedef struct {
    const char *name;
    uint8_t r, g, b;
    bool rainbow;
} f98_color_t;

typedef struct {
    const char *label;
    uint8_t icon;
    uint8_t count; /* number of values; 0 = ask f98_value_count() */
    uint8_t initial;
    bool slider;
} f98_setting_info_t;

extern const f98_effect_t f98_effects[];
extern const uint8_t f98_effect_count;
extern const f98_color_t f98_colors[];
extern const uint8_t f98_color_count;
extern const f98_setting_info_t f98_settings[F98_SET_COUNT];

uint8_t f98_value_count(f98_setting_t key);
/* Text for a value; may use buf (12 bytes). `effect` decides the names of the
 * directions. */
const char *f98_value_name(f98_setting_t key, uint8_t value, uint8_t effect, char *buf);
/* false if the effect ignores this setting. */
bool f98_effect_uses(uint8_t effect, f98_setting_t key);

/* Days in a month (1-12), and the weekday (0 = Sunday) of its first day, given
 * the weekday of another day (0-255) in it. */
int f98_month_days(int year, int month);
int f98_month_start(int weekday, int day);

/* Colour of cell i of n in the preview strip at phase t. */
uint16_t f98_preview_cell(const uint8_t *settings, int i, int n, uint16_t t);
/* A colour of the list; t runs through the rainbow (0-255). */
uint16_t f98_color_rgb(uint8_t color, uint8_t t);

#endif
