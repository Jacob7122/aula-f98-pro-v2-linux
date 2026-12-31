/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * F98 link: the computer sets the time and the settings and fills the picture
 * slots, over QMK's raw HID interface. PROTOCOL.md describes the reports.
 *
 * Everything runs in the main loop in small steps: nothing here waits for the
 * flash or the computer. A step starts at most one erase or one program of up to
 * 256 bytes, or reads up to 256 bytes. Whatever the computer sends is checked.
 *
 * Pictures need f98_slots_hal.c, and so F98_SLOTS_START and F98_SLOTS_SIZE.
 * Without them the rest works and there are no slots.
 */
#ifndef F98_LINK_H
#define F98_LINK_H

#include <stdbool.h>
#include <stdint.h>

#ifdef F98_SLOTS_START
#define F98_LINK_SLOTS 1
#else
#define F98_LINK_SLOTS 0
#endif

#define F98_LINK_REPORT 32
#define F98_LINK_MAGIC 0x98 /* first byte of every report of this protocol */

/* Received data that waits for the flash. A multiple of 256, at least 512. */
#ifndef F98_LINK_RING
#define F98_LINK_RING 512
#endif

/* ---- The port calls, all from the main loop ---- */
void f98_link_init(void); /* after f98_slots_hal_init() */
/* A report from the computer. Anything that is not of this protocol is ignored. */
void f98_link_receive(const uint8_t *data, uint8_t length);
void f98_link_task(void); /* in every pass */

/* ---- The port provides ---- */
/* Send a report of 32 bytes, without waiting. False if that is not possible now;
 * it is then offered again in the next pass. */
bool f98_link_send(const uint8_t *data);
/* The values have been checked. False if the clock cannot be set. */
bool f98_link_set_time(uint16_t year, uint8_t month, uint8_t day, uint8_t hour, uint8_t minute, uint8_t second);

#if F98_LINK_SLOTS
/* The flash chip. Unlike f98_flash_t, program and erase only start the work and
 * return; false if that failed. The link never calls the others while busy() is
 * true. It provides the f98_flash_* functions of f98_slots_hal.h itself. */
bool f98_chip_read(uint32_t addr, void *data, uint32_t length);
bool f98_chip_program(uint32_t addr, const void *data, uint32_t length); /* inside one page */
bool f98_chip_erase(uint32_t addr);                                      /* one sector */
bool f98_chip_busy(void);
#endif

#endif
