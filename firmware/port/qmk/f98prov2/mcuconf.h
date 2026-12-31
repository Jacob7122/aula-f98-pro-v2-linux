/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Values from the AK820 Pro port, Copyright 2026 Fernando Birra,
 * GPL-2.0-or-later (github.com/fpb/qmk_firmware). */
#pragma once

#include_next <mcuconf.h>

#undef SN32_SPI_USE_SPI0
#define SN32_SPI_USE_SPI0 TRUE
#undef SN32_SERIAL_USE_UART2
#define SN32_SERIAL_USE_UART2 TRUE

/* The LED columns need PWM timers 0, 1 and 2, so the system tick moves to 5. */
#undef SN32_ST_USE_TIMER
#define SN32_ST_USE_TIMER SN32_TIM_CT16B5
#undef SN32_PWM_USE_CT16B0
#define SN32_PWM_USE_CT16B0 TRUE
#undef SN32_PWM_USE_CT16B1
#define SN32_PWM_USE_CT16B1 TRUE
#undef SN32_PWM_USE_CT16B2
#define SN32_PWM_USE_CT16B2 TRUE

/* A late radio byte is lost; a late LED update is invisible. 1 is most urgent. */
#undef SN32_SERIAL_UART2_PRIORITY
#define SN32_SERIAL_UART2_PRIORITY 1
#undef SN32_PWM_CT16B0_IRQ_PRIORITY
#define SN32_PWM_CT16B0_IRQ_PRIORITY 3
#undef SN32_PWM_CT16B1_IRQ_PRIORITY
#define SN32_PWM_CT16B1_IRQ_PRIORITY 3
#undef SN32_PWM_CT16B2_IRQ_PRIORITY
#define SN32_PWM_CT16B2_IRQ_PRIORITY 3
