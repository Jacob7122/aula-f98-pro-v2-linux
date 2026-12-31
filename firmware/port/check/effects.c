/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Compiles rgb_matrix_kb.inc the way QMK's rgb_matrix.c includes it. */
#include "quantum.h"

#define LEDS 95
typedef struct {
    uint8_t iter, flags;
    bool init;
} effect_params_t;
typedef struct {
    uint8_t x, y;
} led_point_t;
extern struct {
    led_point_t point[LEDS];
    uint8_t flags[LEDS];
} g_led_config;
extern struct {
    hsv_t hsv;
    uint8_t speed;
} rgb_matrix_config;
extern const led_point_t k_rgb_matrix_center;
extern uint32_t g_rgb_timer;
typedef hsv_t (*reactive_f)(hsv_t hsv, uint16_t offset);
bool effect_runner_reactive(effect_params_t *params, reactive_f effect_func);
uint8_t atan2_8(int16_t dy, int16_t dx);
uint8_t sqrt16(uint16_t x);
uint8_t scale8(uint8_t i, uint8_t scale);
uint16_t scale16by8(uint16_t i, uint8_t scale);
uint8_t qadd8(uint8_t i, uint8_t j);
uint8_t triwave8(uint8_t in);
uint8_t cubicwave8(uint8_t in);
rgb_t rgb_matrix_hsv_to_rgb(hsv_t hsv);
void rgb_matrix_set_color(int index, uint8_t r, uint8_t g, uint8_t b);
bool rgb_matrix_check_finished_leds(uint8_t led);
#define RGB_MATRIX_USE_LIMITS(min, max) uint8_t min = 0, max = LEDS
#define RGB_MATRIX_TEST_LED_FLAGS() if (!(g_led_config.flags[i] & params->flags)) continue

#define RGB_MATRIX_EFFECT(name) bool name(effect_params_t *params);
#define RGB_MATRIX_CUSTOM_EFFECT_IMPLS
#include "../qmk/f98prov2/rgb_matrix_kb.inc"
