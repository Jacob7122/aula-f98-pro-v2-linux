/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Stand-in for the parts of QMK and ChibiOS that the port uses, for check.sh
 * only. Names and signatures were copied by hand from QMK at the commit named in
 * build.sh; check.sh therefore finds mistakes in the port, not in this list. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "config.h"

#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define PROGMEM
#define _______ KC_TRNS
#define LGUI(kc) (0x0800 | (kc))
#define MO(layer) (0x5220 | (layer))
#define MATRIX_ROWS 6
#define MATRIX_COLS F98_COLS

/* pins */
typedef uint32_t pin_t;
#define NO_PIN (~(pin_t)0)
#define PORT(n) \
    A##n = n, B##n = 32 + n, C##n = 64 + n, D##n = 96 + n
enum {
    PORT(0), PORT(1), PORT(2), PORT(3), PORT(4), PORT(5), PORT(6), PORT(7), PORT(8), PORT(9),
    PORT(10), PORT(11), PORT(12), PORT(13), PORT(14), PORT(15), PORT(16), PORT(17), PORT(18), PORT(19),
};
void gpio_set_pin_input(pin_t pin);
void gpio_set_pin_input_high(pin_t pin);
void gpio_set_pin_output(pin_t pin);
void gpio_write_pin(pin_t pin, bool level);
#define gpio_write_pin_high(pin) gpio_write_pin(pin, true)
#define gpio_write_pin_low(pin) gpio_write_pin(pin, false)
bool gpio_read_pin(pin_t pin);

typedef struct {
    struct {
        unsigned SCK0 : 2, MOSI0 : 2;
    } SPI_b;
    struct {
        unsigned UTXD2 : 2, URXD2 : 2;
    } UART_b;
} fake_pfpa_t;
extern fake_pfpa_t fake_pfpa;
#define SN_PFPA (&fake_pfpa)
typedef struct {
    uint32_t VAL;
} fake_systick_t;
extern fake_systick_t fake_systick;
#define SysTick (&fake_systick)

/* time */
uint32_t timer_read32(void);
uint32_t timer_elapsed32(uint32_t last);
void wait_ms(uint32_t ms);
void wait_us(uint32_t us);

/* keys */
typedef uint32_t layer_state_t;
typedef struct {
    struct {
        bool pressed;
    } event;
} keyrecord_t;
typedef union {
    uint8_t raw;
    struct {
        bool num_lock : 1, caps_lock : 1;
    };
} led_t;
typedef union {
    uint16_t raw;
    struct {
        bool no_gui : 1, nkro : 1;
    };
} keymap_config_t;
extern keymap_config_t keymap_config;
#define QK_KB_0 0x7E00
enum {
    KC_TRNS = 1, KC_A = 4, KC_B, KC_C, KC_D, KC_E, KC_F, KC_G, KC_H, KC_I, KC_J, KC_K, KC_L, KC_M, KC_N, KC_O, KC_P,
    KC_Q, KC_R, KC_S, KC_T, KC_U, KC_V, KC_W, KC_X, KC_Y, KC_Z, KC_1, KC_2, KC_3, KC_4, KC_5, KC_6, KC_7, KC_8, KC_9,
    KC_0, KC_ENTER, KC_ESCAPE, KC_BSPC, KC_TAB, KC_SPACE, KC_MINS, KC_EQL, KC_LBRC, KC_RBRC, KC_BSLS, KC_SCLN,
    KC_QUOT, KC_GRV, KC_COMM, KC_DOT, KC_SLSH, KC_CAPS, KC_F1, KC_F2, KC_F3, KC_F4, KC_F5, KC_F6, KC_F7, KC_F8, KC_F9,
    KC_F10, KC_F11, KC_F12, KC_PSCR, KC_SCRL, KC_PAUS, KC_INS, KC_DEL, KC_RIGHT, KC_LEFT, KC_DOWN, KC_UP, KC_NUM,
    KC_PSLS, KC_PAST, KC_PMNS, KC_PPLS, KC_PENT, KC_P1, KC_P2, KC_P3, KC_P4, KC_P5, KC_P6, KC_P7, KC_P8, KC_P9, KC_P0,
    KC_PDOT, KC_MUTE, KC_VOLU, KC_VOLD, KC_MNXT, KC_MPRV, KC_MPLY, KC_MAIL, KC_WSCH, KC_WHOM, KC_BRIU, KC_BRID,
    KC_LCTL, KC_LSFT, KC_LALT, KC_LGUI, KC_RCTL, KC_RSFT, KC_RALT, KC_RGUI, GU_TOGG = 0x7000,
    KC_ENT = KC_ENTER, KC_ESC = KC_ESCAPE, KC_SPC = KC_SPACE, KC_RGHT = KC_RIGHT,
};
void tap_code(uint8_t code);
void clear_keyboard(void);
led_t host_keyboard_led_state(void);
void default_layer_set(layer_state_t state);
uint32_t last_input_activity_elapsed(void);
void reset_keyboard(void);
void soft_reset_keyboard(void);
bool process_record_kb(uint16_t keycode, keyrecord_t *record);
bool process_record_user(uint16_t keycode, keyrecord_t *record);
bool encoder_update_kb(uint8_t index, bool clockwise);
bool encoder_update_user(uint8_t index, bool clockwise);
void keyboard_post_init_kb(void);
void keyboard_post_init_user(void);
void housekeeping_task_kb(void);
void housekeeping_task_user(void);
void early_hardware_init_post(void);
void suspend_wakeup_init_kb(void);
void suspend_wakeup_init_user(void);

/* lighting */
typedef struct {
    uint8_t h, s, v;
} hsv_t;
typedef struct {
    uint8_t r, g, b;
} rgb_t;
enum {
    RGB_MATRIX_NONE, RGB_MATRIX_SOLID_COLOR, RGB_MATRIX_BREATHING, RGB_MATRIX_CYCLE_ALL,
    RGB_MATRIX_JELLYBEAN_RAINDROPS, RGB_MATRIX_STARLIGHT, RGB_MATRIX_SOLID_REACTIVE_SIMPLE,
    RGB_MATRIX_SOLID_REACTIVE_MULTIWIDE, RGB_MATRIX_SOLID_REACTIVE_MULTICROSS, RGB_MATRIX_SOLID_MULTISPLASH,
    RGB_MATRIX_CUSTOM_F98_MOVE, RGB_MATRIX_CUSTOM_F98_SINGLE_OFF,
};
void rgb_matrix_enable_noeeprom(void);
void rgb_matrix_disable_noeeprom(void);
void rgb_matrix_mode_noeeprom(uint8_t mode);
uint8_t rgb_matrix_get_mode(void);
void rgb_matrix_set_speed_noeeprom(uint8_t speed);
void rgb_matrix_sethsv_noeeprom(uint16_t hue, uint8_t sat, uint8_t val);
void rgb_matrix_set_suspend_state(bool state);
