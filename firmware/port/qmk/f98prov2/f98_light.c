/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The stock firmware's effect names on QMK's RGB matrix. Nothing here writes to
 * flash: the core stores the settings. */
#include "f98_light.h"

#include "f98_data.h"
#include "f98prov2.h"

#if F98_HAS_LIGHT

f98_move_state_t f98_move;

#define STEPS 5 /* brightness and speed run from 0 to 5 */

/* Indexed by the stock effect number, f98_effects[].id. */
static const struct {
    uint8_t mode;
    uint8_t move;
} effects[] = {
    [0] = {0, 0},                                            /* Off */
    [1] = {RGB_MATRIX_SOLID_COLOR, 0},                       /* Static */
    [2] = {RGB_MATRIX_SOLID_REACTIVE_SIMPLE, 0},             /* Single On */
    [3] = {RGB_MATRIX_CUSTOM_F98_SINGLE_OFF, 0},             /* Single Off */
    [4] = {RGB_MATRIX_STARLIGHT, 0},                         /* Glittering */
    [5] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_FALL},       /* Falling */
    [6] = {RGB_MATRIX_JELLYBEAN_RAINDROPS, 0},               /* Colourful */
    [7] = {RGB_MATRIX_BREATHING, 0},                         /* Breath */
    [8] = {RGB_MATRIX_CYCLE_ALL, 0},                         /* Spectrum */
    [9] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_OUT},        /* Outward */
    [10] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_X},         /* Scrolling */
    [11] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_Y},         /* Rolling */
    [12] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_ANGLE},     /* Rotating */
    [13] = {RGB_MATRIX_SOLID_REACTIVE_MULTIWIDE, 0},         /* Explode */
    [14] = {RGB_MATRIX_SOLID_REACTIVE_MULTICROSS, 0},        /* Launch */
    [15] = {RGB_MATRIX_SOLID_MULTISPLASH, 0},                /* Ripples */
    [16] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_SNAKE},     /* Flowing */
    [17] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_PULSE},     /* Pulsating */
    [18] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_TILT},      /* Tilt */
    [19] = {RGB_MATRIX_CUSTOM_F98_MOVE, F98_MOVE_SHUTTLE},   /* Shuttle */
};

static bool turn_hue; /* rainbow on an effect that has one colour at a time */
static uint8_t hue, sat, val;

/* Hue and saturation in QMK's 0-255 scale; brightness is set separately. */
static void hue_sat(const f98_color_t *c)
{
    int max = MAX(c->r, MAX(c->g, c->b)), min = MIN(c->r, MIN(c->g, c->b)), span = max - min, h;
    if (span == 0) {
        hue = sat = 0;
        return;
    }
    if (max == c->r)
        h = 43 * (c->g - c->b) / span;
    else if (max == c->g)
        h = 85 + 43 * (c->b - c->r) / span;
    else
        h = 171 + 43 * (c->r - c->g) / span;
    hue = (uint8_t)h;
    sat = 255 * span / max;
}

void f98_light_set(const uint8_t *settings)
{
    uint8_t effect = settings[F98_SET_EFFECT], id = effect < f98_effect_count ? f98_effects[effect].id : 0;
    uint8_t color = settings[F98_SET_COLOR];
    if (id >= sizeof effects / sizeof effects[0] || effects[id].mode == 0) {
        rgb_matrix_disable_noeeprom();
        return;
    }
    const f98_color_t *c = &f98_colors[color < f98_color_count ? color : 0];
    uint8_t mode = effects[id].mode;

    f98_move.kind = effects[id].move;
    f98_move.reverse = settings[F98_SET_DIRECTION] != 0;
    f98_move.rainbow = c->rainbow;
    if (mode == RGB_MATRIX_SOLID_COLOR && c->rainbow) {
        mode = RGB_MATRIX_CUSTOM_F98_MOVE;
        f98_move.kind = F98_MOVE_STILL;
    }
    turn_hue = c->rainbow && mode != RGB_MATRIX_CUSTOM_F98_MOVE;
    if (c->rainbow)
        sat = 255;
    else
        hue_sat(c);
    val = F98_LIGHT_MAX * MIN(settings[F98_SET_BRIGHTNESS], STEPS) / STEPS;

    rgb_matrix_enable_noeeprom();
    if (rgb_matrix_get_mode() != mode)
        rgb_matrix_mode_noeeprom(mode);
    rgb_matrix_set_speed_noeeprom(20 + 47 * MIN(settings[F98_SET_SPEED], STEPS));
    rgb_matrix_sethsv_noeeprom(hue, sat, val);
}

void f98_light_task(void)
{
    static uint32_t last;
    if (turn_hue && timer_elapsed32(last) >= 40) { /* once round in ten seconds */
        last = timer_read32();
        rgb_matrix_sethsv_noeeprom(++hue, sat, val);
    }
}

#else

void f98_light_set(const uint8_t *settings) {}
void f98_light_task(void) {}

#endif
