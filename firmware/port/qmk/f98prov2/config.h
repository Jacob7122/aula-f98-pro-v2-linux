/* SPDX-License-Identifier: GPL-2.0-or-later */
/* LED, SPI and timer settings follow the AK820 Pro port, Copyright 2026
 * Fernando Birra, GPL-2.0-or-later (github.com/fpb/qmk_firmware). */
#pragma once

/* Stops the build here until the circuit board has been read. */
#include "board_unknowns.h"
/* Made by tools/gen_keyboard.py; build.sh does that. */
#include "f98_generated.h"
/* rules.mk takes F98_BOARD_HASH from board_unknowns.h as it is now. */
#if !defined(F98_BOARD_HASH) || F98_BOARD_HASH != F98_GENERATED_FROM
#error "f98_generated.h was not made from this board_unknowns.h: run build.sh again"
#endif

/* ---- Lighting: QMK's sn32f2xx driver, sharing the columns with the keys ---- */
#define SN32F2XX_RGB_MATRIX_ROW_PINS F98_LED_ROW_PINS
#define SN32F2XX_PWM_CONTROL HARDWARE_PWM
#define SN32F2XX_PWM_DIRECTION COL2ROW
#define SN32F2XX_RGB_MATRIX_ROW_CHANNELS 3
#define SN32F2XX_PWM_MULTI_TIMER
#if F98_LED_COL_ON
#define SN32F2XX_PWM_OUTPUT_ACTIVE_LEVEL SN32F2XX_PWM_OUTPUT_ACTIVE_HIGH
#endif
#if !F98_LED_ROW_ON
#define SN32F2XX_RGB_OUTPUT_ACTIVE_LEVEL SN32F2XX_RGB_OUTPUT_ACTIVE_LOW
#endif
/* A pressed key must not pull its LED column on (AK820 Pro finding). */
#define MATRIX_UNSELECT_DRIVE_HIGH
/* Highest brightness, 0-255. Low until the current has been measured. Do not use
 * RGB_MATRIX_MAXIMUM_BRIGHTNESS for this: in this driver it sets the PWM period. */
#ifndef F98_LIGHT_MAX
#define F98_LIGHT_MAX 120
#endif

/* Turns QMK's key-reactive effects on. */
#define RGB_MATRIX_KEYPRESSES

/* ---- Bus and radio -------------------------------------------------------- */
#define F98_LCD_SPI_DRIVER SPID0
#define F98_RADIO_DRIVER SD2
#define CONNECTION_HOST_DEFAULT CONNECTION_HOST_USB
/* Sleeping in the idle thread lost interrupts on some AK820 Pro boards. */
#define CORTEX_ENABLE_WFI_IDLE FALSE

/* ---- F98 OS ---------------------------------------------------------------- */
#define F98_W F98_LCD_W
#define F98_H F98_LCD_H
/* Settings: 8 bytes for the port, the rest for the core, which may grow into it. */
#define EECONFIG_KB_DATA_SIZE 64
#define EECONFIG_KB_DATA_VERSION 1
