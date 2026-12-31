/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Fn layer:
 *   F1-F12   brightness, task view, search, desktop, mail, home, media, volume
 *   ` 1 2 3 4   2.4 GHz, Bluetooth 1-3 (hold 1 s to pair), cable
 *   Up Down Left Right   light brighter, darker, slower, faster
 *   \ ] / .   next effect, previous effect, colour, direction
 *   W E   Windows, Mac layout        left Win   lock the Win key
 *   hold 3 s: Esc = everything to default, Backspace = bootloader
 * The stock shortcuts are only partly documented, so some differ. */
#include QMK_KEYBOARD_H

#define F98_BASE(LEFT2, LEFT3, RIGHT1) LAYOUT( \
    KC_ESC, KC_F1, KC_F2, KC_F3, KC_F4, KC_F5, KC_F6, KC_F7, KC_F8, KC_F9, KC_F10, KC_F11, KC_F12, KC_DEL, F98_KNOB, \
    KC_GRV, KC_1, KC_2, KC_3, KC_4, KC_5, KC_6, KC_7, KC_8, KC_9, KC_0, KC_MINS, KC_EQL, KC_BSPC, KC_NUM, KC_PSLS, KC_PAST, KC_PMNS, \
    KC_TAB, KC_Q, KC_W, KC_E, KC_R, KC_T, KC_Y, KC_U, KC_I, KC_O, KC_P, KC_LBRC, KC_RBRC, KC_BSLS, KC_P7, KC_P8, KC_P9, KC_PPLS, \
    KC_CAPS, KC_A, KC_S, KC_D, KC_F, KC_G, KC_H, KC_J, KC_K, KC_L, KC_SCLN, KC_QUOT, KC_ENT, KC_P4, KC_P5, KC_P6, \
    KC_LSFT, KC_Z, KC_X, KC_C, KC_V, KC_B, KC_N, KC_M, KC_COMM, KC_DOT, KC_SLSH, KC_RSFT, KC_UP, KC_P1, KC_P2, KC_P3, KC_PENT, \
    KC_LCTL, LEFT2, LEFT3, KC_SPC, RIGHT1, MO(F98_FN), KC_RCTL, KC_LEFT, KC_DOWN, KC_RGHT, KC_P0, KC_PDOT)

/* clang-format off */
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [F98_WIN] = F98_BASE(KC_LGUI, KC_LALT, KC_RALT),
    [F98_MAC] = F98_BASE(KC_LALT, KC_LGUI, KC_RGUI),
    [F98_FN] = LAYOUT(
        F98_RESET, KC_BRID, KC_BRIU, LGUI(KC_TAB), KC_WSCH, LGUI(KC_D), KC_MAIL, KC_WHOM, KC_MPRV, KC_MPLY, KC_MNXT, KC_VOLD, KC_VOLU, KC_INS, _______,
        F98_24G, F98_BT1, F98_BT2, F98_BT3, F98_USB, _______, _______, _______, _______, _______, _______, _______, _______, F98_BOOT, _______, _______, _______, _______,
        _______, _______, F98_OS_WIN, F98_OS_MAC, _______, _______, _______, _______, KC_PSCR, KC_SCRL, KC_PAUS, _______, F98_FX_PREV, F98_FX_NEXT, _______, _______, _______, _______,
        _______, _______, _______, _______, _______, _______, _______, _______, _______, _______, _______, _______, _______, _______, _______, _______,
        _______, _______, _______, _______, _______, _______, _______, _______, _______, F98_TURN, F98_COLOR, _______, F98_LIGHT_UP, _______, _______, _______, _______,
        _______, GU_TOGG, _______, _______, _______, _______, _______, F98_SLOWER, F98_LIGHT_DOWN, F98_FASTER, _______, _______),
};
