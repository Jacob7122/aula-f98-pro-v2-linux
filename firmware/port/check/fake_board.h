/* SPDX-License-Identifier: GPL-2.0-or-later */
/* INVENTED values, so that the compiler check can get past board_unknowns.h.
 * They describe no keyboard at all: the pins are shuffled on purpose. Only
 * check.sh uses this file, and QMK refuses it. */
#pragma once
#if defined(QMK_KEYBOARD) || defined(PROTOCOL_CHIBIOS) || defined(__SN32F2XX_H__)
#error "fake_board.h must never get into a firmware image"
#endif

#define F98_CHIP F98_CHIP_SN32F299
#define F98_BOOT_PADS_WORK 1
#define F98_STOCK_IMAGE F98_STOCK_IMAGE_GIVEN_UP
#define F98_ROW_PINS { A1, A2, A3, A8, A9, A10 }
#define F98_COL_PINS { C9, C3, A0, C14, A7, C0, C8, A4, C2, C5, A6, C7, C1, A5, C6, C4 }
#define F98_DIODES COL2ROW
#define F98_KEY_PDOT 0, 0
#define F98_KEY_P0 1, 0
#define F98_KEY_RIGHT 2, 0
#define F98_KEY_DOWN 3, 0
#define F98_KEY_LEFT 4, 0
#define F98_KEY_RCTL 5, 0
#define F98_KEY_FN 0, 1
#define F98_KEY_RALT 1, 1
#define F98_KEY_SPC 2, 1
#define F98_KEY_LALT 3, 1
#define F98_KEY_LGUI 4, 1
#define F98_KEY_LCTL 5, 1
#define F98_KEY_PENT 0, 2
#define F98_KEY_P3 1, 2
#define F98_KEY_P2 2, 2
#define F98_KEY_P1 3, 2
#define F98_KEY_UP 4, 2
#define F98_KEY_RSFT 5, 2
#define F98_KEY_SLSH 0, 3
#define F98_KEY_DOT 1, 3
#define F98_KEY_COMM 2, 3
#define F98_KEY_M 3, 3
#define F98_KEY_N 4, 3
#define F98_KEY_B 5, 3
#define F98_KEY_V 0, 4
#define F98_KEY_C 1, 4
#define F98_KEY_X 2, 4
#define F98_KEY_Z 3, 4
#define F98_KEY_LSFT 4, 4
#define F98_KEY_P6 5, 4
#define F98_KEY_P5 0, 5
#define F98_KEY_P4 1, 5
#define F98_KEY_ENT 2, 5
#define F98_KEY_QUOT 3, 5
#define F98_KEY_SCLN 4, 5
#define F98_KEY_L 5, 5
#define F98_KEY_K 0, 6
#define F98_KEY_J 1, 6
#define F98_KEY_H 2, 6
#define F98_KEY_G 3, 6
#define F98_KEY_F 4, 6
#define F98_KEY_D 5, 6
#define F98_KEY_S 0, 7
#define F98_KEY_A 1, 7
#define F98_KEY_CAPS 2, 7
#define F98_KEY_PPLS 3, 7
#define F98_KEY_P9 4, 7
#define F98_KEY_P8 5, 7
#define F98_KEY_P7 0, 8
#define F98_KEY_BSLS 1, 8
#define F98_KEY_RBRC 2, 8
#define F98_KEY_LBRC 3, 8
#define F98_KEY_P 4, 8
#define F98_KEY_O 5, 8
#define F98_KEY_I 0, 9
#define F98_KEY_U 1, 9
#define F98_KEY_Y 2, 9
#define F98_KEY_T 3, 9
#define F98_KEY_R 4, 9
#define F98_KEY_E 5, 9
#define F98_KEY_W 0, 10
#define F98_KEY_Q 1, 10
#define F98_KEY_TAB 2, 10
#define F98_KEY_PMNS 3, 10
#define F98_KEY_PAST 4, 10
#define F98_KEY_PSLS 5, 10
#define F98_KEY_NUM 0, 11
#define F98_KEY_BSPC 1, 11
#define F98_KEY_EQUAL 2, 11
#define F98_KEY_MINUS 3, 11
#define F98_KEY_0 4, 11
#define F98_KEY_9 5, 11
#define F98_KEY_8 0, 12
#define F98_KEY_7 1, 12
#define F98_KEY_6 2, 12
#define F98_KEY_5 3, 12
#define F98_KEY_4 4, 12
#define F98_KEY_3 5, 12
#define F98_KEY_2 0, 13
#define F98_KEY_1 1, 13
#define F98_KEY_GRAVE 2, 13
#define F98_KEY_KNOB 3, 13
#define F98_KEY_DEL 4, 13
#define F98_KEY_F12 5, 13
#define F98_KEY_F11 0, 14
#define F98_KEY_F10 1, 14
#define F98_KEY_F9 2, 14
#define F98_KEY_F8 3, 14
#define F98_KEY_F7 4, 14
#define F98_KEY_F6 5, 14
#define F98_KEY_F5 0, 15
#define F98_KEY_F4 1, 15
#define F98_KEY_F3 2, 15
#define F98_KEY_F2 3, 15
#define F98_KEY_F1 4, 15
#define F98_KEY_ESC 5, 15
#define F98_KNOB_A D0
#define F98_KNOB_B D1
#define F98_KNOB_PULSES 4
#define F98_LED_DRIVER F98_LEDS_ON_MCU
#define F98_LED_ROW_PINS { B0, B1, B2, B4, B5, B6, B7, B8, B9, B10, B11, B12, B13, B14, B15, B16, B17, B18 }
#define F98_COL_PWM_EXTRA { A0, 1, 0, 0x0000 }
#define F98_LED_COL_ON 0
#define F98_LED_ROW_ON 1
#define F98_LED_CELLS_MATCH_KEYS 1
#define F98_SIDE_LEDS 0
#define F98_CAPS_LED NO_PIN
#define F98_WINLOCK_LED D2
#define F98_LCD F98_LCD_ST7789
#define F98_LCD_W 240
#define F98_LCD_H 135
#define F98_LCD_X0 1
#define F98_LCD_Y0 2
#define F98_LCD_MADCTL 0
#define F98_LCD_INVERT 0
#define F98_LCD_SPI 0
#define F98_LCD_SCK_MUX 1
#define F98_LCD_MOSI_MUX 1
#define F98_LCD_CLKDIV 2
#define F98_LCD_CS D3
#define F98_LCD_DC D4
#define F98_LCD_RESET D8
#define F98_LCD_LIGHT D9
#define F98_LCD_LIGHT_ON 1
#define F98_FLASH_CS D10
#define F98_RADIO F98_RADIO_CH582F
#define F98_RADIO_UART 2
#define F98_RADIO_TX_MUX 1
#define F98_RADIO_RX_MUX 1
#define F98_SWITCH_BT D11
#define F98_SWITCH_24G D12
#define F98_BATTERY F98_BATTERY_FROM_RADIO
#define F98_CHARGING_PIN D13
#define F98_CHARGED_PIN D14
#define F98_RTC F98_RTC_PCF8563
#define F98_RTC_SDA D15
#define F98_RTC_SCL D16

#include "../qmk/f98prov2/board_unknowns.h"
