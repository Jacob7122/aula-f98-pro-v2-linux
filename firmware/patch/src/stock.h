/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The few places in the stock firmware (image 59DF of the V2; stock_first.h has those of the first F98 Pro, stock_first120.h those of its 1.20) that the patch uses:
 * addresses and what is there, found by reading. No stock code is in here. */
#ifndef STOCK_H
#define STOCK_H
#include <stdint.h>

#define B8(a) (*(volatile uint8_t *)(a))
#define REG(a) (*(volatile uint32_t *)(a))

#ifdef STOCK_FIRST
#include "stock_first.h"
#else
/* Variables, read only unless noted */
#define ST_TICK B8(0x20000000)       /* 0-3, one step per 0.5 ms SysTick */
#define ST_TICK2 B8(0x2000018E)      /* 0-4, one step per 2 ms */
#define ST_TICK3 B8(0x20000171)      /* 0-2, one step per 0.5 ms */
#define ST_RAW ((volatile uint8_t *)0x2000137A)   /* last scan, 18 columns */
#define ST_SEEN ((volatile uint8_t *)0x2000138C)  /* scan before that */
#define ST_WAIT ((volatile uint8_t *)0x20001368)  /* debounce counters */
#define ST_KEYS ((volatile uint8_t *)0x2000139E)  /* debounced keys, 1 = down */
#ifndef STOCK_FIRST_120
#define ST_MENU B8(0x20000052)       /* 1 while the stock menu has the knob */
#endif
#define ST_PAGE B8(0x20000205)       /* screen page: 1 home, 12 own picture */
#define ST_HOME B8(0x20000207)       /* 9 = the home page is the own picture */
#define ST_DARK B8(0x2000020F)       /* screen light switched off in the menu */
#define ST_UPLOAD B8(0x200000B9)     /* not 0: the computer is storing something */
#define ST_CONN B8(0x200000E6)       /* 0 cable, 1 Bluetooth, 2 2.4 GHz */
#define ST_BT B8(0x200000E7)         /* Bluetooth slot as a bit */
#define ST_LOCKS B8(0x20000180)      /* bit 0 Num, 1 Caps, 3 Win lock */
#define ST_CABLE B8(0x2000005A)      /* charging or plugged in */
#define ST_BATTERY REG(0x200021D0)   /* percent */
#define ST_COPY_DONE B8(0x2000027C)  /* 1: no picture is being copied to the screen */
#define ST_I2C ((volatile uint8_t *)0x2000262C)   /* what st_i2c_read() read */

/* Written by the patch, always in the main loop and only while F98 OS is open */
#define ST_DRAW_IN B8(0x200001EA)    /* list of drawing jobs: next free and next to do */
#define ST_DRAW_OUT B8(0x200001EB)
#define ST_EVENT_IN B8(0x20000201)   /* list of menu events, same */
#define ST_EVENT_OUT B8(0x20000202)
#define ST_MEDIA_SEND B8(0x20000062) /* a media report is waiting to be sent */
#define ST_MEDIA_LO B8(0x2000007B)
#define ST_MEDIA_HI B8(0x2000007C)
#define ST_KNOB_NOW B8(0x2000005C)   /* knob contacts as the stock reader last saw them, */
#define ST_KNOB_LAST B8(0x2000005D)  /* ... their last steady position, */
#define ST_KNOB_WAIT B8(0x2000005E)  /* ... and how often it still wants to see them */
#define ST_MEDIA_UP B8(0x2000005F)   /* ms until the knob's volume key is released */

/* Functions (bit 0 marks Thumb code) and the palette: all that differs in firmware 1.20 of the first F98 Pro */
#ifdef STOCK_FIRST_120
#include "stock_first120.h"
#else
#define st_window ((void (*)(uint32_t x0, uint32_t y0, uint32_t x1, uint32_t y1))0xE2DF)
#define st_draw_home ((void (*)(void))0xF395)
#define st_draw_picture ((void (*)(void))0xF9B5)
#define st_activity ((void (*)(void))0x437D)  /* puts off sleep */
#define st_i2c_read ((void (*)(uint32_t dev, uint32_t reg, uint32_t n))0x130BB)
#define ST_PALETTE ((const uint8_t *)0x13B02) /* r, g, b of colours 0-7 */
#define st_light_bright ((void (*)(void))0xB001)
#define st_light_effect ((void (*)(void))0xD945)
#define st_light_speed ((void (*)(void))0xB10B)
#define st_page_write ((void (*)(uint32_t page, const uint8_t *data, uint32_t offset, uint32_t n))0x1F39)
#define st_erase ((void (*)(uint32_t page))0x12561)
#define st_program ((uint32_t (*)(uint32_t at, uint32_t n, const uint8_t *data))0x125E3) /* 0 = good; whole 8 bytes */
#endif
#define ST_AWAKE (*(volatile uint16_t *)0x20000114) /* set to 200 by every action on the cable */

/* Lights. Written in the main loop only, in the way of the stock routine 0x3B8A,
 * which carries out the USB command 13h. */
#define ST_MODE B8(0x20000154)       /* colour: 0-7 stock palette, 8 rainbow, FF as in ST_LIGHT */
#define ST_LIGHT_STEP B8(0x20000155) /* what the light engine does now; 0: the start animation still runs */
#define ST_EFFECT B8(0x20000156)     /* stock effect number - 1; 14h: off, or the per-key picture */
#define ST_SPEED_NEW B8(0x20000158)  /* 1: st_light_speed() has something to do */
#define ST_BRIGHT B8(0x20000165)     /* 0-5 */
#define ST_SPEED B8(0x20000167)      /* 0-5 */
#define ST_WAY B8(0x20000169)        /* direction, 0 or 1 */
#define ST_LIGHT ((volatile uint8_t *)0x20001438) /* effect (80h picture), r, g, b, 3 unused, rainbow, brightness, speed, direction */
#define ST_SLEEP B8(0x200000F6)      /* 0 never, 1, 5, 30 minutes; read again from flash ten times a second */

/* What the computer is doing, read only */
#define ST_USB_STEP B8(0x200000BE)   /* not 0: between a command and its commit */
#define ST_LIVE_USB B8(0x200000BD)   /* counts down after live colours */
#define ST_LIVE_AIR B8(0x200000BB)   /* same, by radio */

/* Flash. 1 KB pages. st_page_write() copies a page to a buffer of the stock
 * firmware, changes n bytes at `offset`, erases and writes it back; it is what every
 * Fn light key uses. It waits for the watchdog if the chip reports an error.
 * st_erase() and st_program() refuse addresses below 0x8000 and check nothing else. */
#define ST_PAGE_STATE 0x8000u        /* saved by command F0h and the Fn keys, bytes 0-13h; colour for the start 20h-26h */
#define ST_PAGE_OPTIONS 0x9000u      /* command 17h; byte 6 is the sleep time */
#define ST_PAGE_LIGHT 0x9800u        /* command 13h */

#define ST_SAVED_FROM 0x156, 0x154, 0x16A, 0x165, 0x167, 0x192, 0x193, 0x196, 0x194, \
                      0x0E6, 0x0E7, 0x051, 0x207, 0x054, 0x206, 0x052, 0x1CC /* what command F0h saves, in its order */
#define ST_KNOB_READ() ((uint8_t)(P3_DATA >> 5 & 3)) /* contacts in the stock reader's order */
#define KNOB_ORDER(c) (c)            /* ... and in ours: right is 0, 1, 3, 2, 0 */
#endif

/* Chip */
#define SPI0_STAT REG(0x4001C00C)
#define SPI0_DATA REG(0x4001C01C)
#define P0_DATA REG(0x40044000)
#define P1_DATA REG(0x40046000)
#define P3_DATA REG(0x4004A000)      /* bits 5 and 6: knob contacts of the V2 */
#define RSTST REG(0x40060014)        /* why the chip started; write 0 to clear */
#define RST_WATCHDOG 2u
#define RST_POWER 16u
#define P1_SET REG(0x40046024)
#define P1_CLR REG(0x40046028)
#define LCD_CS (1u << 8)
#define SYSTICK_VAL REG(0xE000E018)
#define SCB_AIRCR REG(0xE000ED0C)

#endif
