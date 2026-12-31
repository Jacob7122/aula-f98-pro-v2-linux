/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Effects of the stock firmware that QMK has no counterpart for. They were
 * written from the names and descriptions; nobody has compared them with a stock
 * F98 Pro V2 yet. */

RGB_MATRIX_EFFECT(F98_MOVE)
RGB_MATRIX_EFFECT(F98_SINGLE_OFF)

#ifdef RGB_MATRIX_CUSTOM_EFFECT_IMPLS

#include "f98_light.h"

/* Where an LED is on the effect's path, 0-255. The LED field is 224 x 64. */
static uint8_t f98_place(uint8_t led)
{
    uint8_t x = g_led_config.point[led].x, y = g_led_config.point[led].y;
    int16_t dx = x - k_rgb_matrix_center.x, dy = y - k_rgb_matrix_center.y;
    switch (f98_move.kind) {
    case F98_MOVE_Y: return y * 3;
    case F98_MOVE_ANGLE: return atan2_8(dy, dx);
    case F98_MOVE_OUT: return sqrt16(dx * dx + dy * dy) * 2;
    case F98_MOVE_TILT: return x + y;
    case F98_MOVE_SNAKE: {
        uint8_t row = y / 11; /* six rows */
        return row * 42 + (row & 1 ? 223 - x : x) * 3 / 16;
    }
    case F98_MOVE_FALL: return y * 2 + (uint8_t)((x / 13) * 97); /* 97 scatters the columns */
    default: return x;
    }
}

/* Brightness of a point `d` steps behind the front of the wave. */
static uint8_t f98_tail(uint8_t d) { return d < 128 ? 255 - 2 * d : 0; }

bool F98_MOVE(effect_params_t *params)
{
    RGB_MATRIX_USE_LIMITS(led_min, led_max);
    uint8_t now = scale16by8(g_rgb_timer, qadd8(rgb_matrix_config.speed / 4, 1));
    if (f98_move.reverse)
        now = -now;

    for (uint8_t i = led_min; i < led_max; i++) {
        RGB_MATRIX_TEST_LED_FLAGS();
        hsv_t hsv = rgb_matrix_config.hsv;
        uint8_t place = f98_place(i), level;
        switch (f98_move.kind) {
        case F98_MOVE_STILL: level = 255; break;
        case F98_MOVE_SHUTTLE: {
            uint8_t front = triwave8(now), d = place > front ? place - front : front - place;
            level = d < 32 ? 255 - 8 * d : 0;
            break;
        }
        case F98_MOVE_PULSE: level = f98_tail(now * 2); break;
        case F98_MOVE_FALL:
        case F98_MOVE_SNAKE:
            level = f98_tail(f98_move.reverse ? place - now : now - place);
            break;
        default: /* waves: a rainbow, or one colour that swells */
            level = f98_move.rainbow ? 255 : cubicwave8(place - now);
            break;
        }
        if (f98_move.rainbow)
            hsv.h = f98_move.kind == F98_MOVE_STILL ? place : (uint8_t)(place - now);
        hsv.v = scale8(hsv.v, level);
        rgb_t rgb = rgb_matrix_hsv_to_rgb(hsv);
        rgb_matrix_set_color(i, rgb.r, rgb.g, rgb.b);
    }
    return rgb_matrix_check_finished_leds(led_max);
}

/* All on; a pressed key goes dark and comes back. */
static hsv_t f98_single_off(hsv_t hsv, uint16_t offset)
{
    hsv.v = scale8(hsv.v, offset > 255 ? 255 : offset);
    return hsv;
}

bool F98_SINGLE_OFF(effect_params_t *params) { return effect_runner_reactive(params, &f98_single_off); }

#endif
