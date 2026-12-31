/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The same places as in stock.h in the firmware of the first F98 Pro (USB name
 * AULA-F98Pro, version 1.07, image sum CAFE). Included by stock.h with STOCK_FIRST. */
/* Variables, read only unless noted */
#define ST_TICK B8(0x20000000)       /* 0-3, one step per 0.5 ms SysTick */
#define ST_TICK2 B8(0x2000017E)      /* 0-4, one step per 2 ms */
#define ST_TICK3 B8(0x20000161)      /* 0-2, one step per 0.5 ms */
#define ST_RAW ((volatile uint8_t *)0x2000135E)   /* last scan, 18 columns */
#define ST_SEEN ((volatile uint8_t *)0x20001370)  /* scan before that */
#define ST_WAIT ((volatile uint8_t *)0x2000134C)  /* debounce counters */
#define ST_KEYS ((volatile uint8_t *)0x20001382)  /* debounced keys, 1 = down */
#define ST_MENU B8(0x2000004E)       /* 1 while the stock menu has the knob */
#define ST_PAGE B8(0x200001E9)       /* screen page: 1 home, 12 own picture */
#define ST_HOME B8(0x200001EB)       /* 9 = the home page is the own picture */
#define ST_DARK B8(0x200001F3)       /* screen light switched off in the menu */
#define ST_UPLOAD B8(0x200000B1)     /* not 0: the computer is storing something */
#define ST_CONN B8(0x200000DA)       /* 0 cable, 1 Bluetooth, 2 2.4 GHz */
#define ST_BT B8(0x200000DB)         /* Bluetooth slot as a bit */
#define ST_LOCKS B8(0x20000170)      /* bit 0 Num, 1 Caps, 3 Win lock */
#define ST_CABLE B8(0x20000056)      /* charging or plugged in */
#define ST_BATTERY REG(0x20001F58)   /* percent */
#define ST_COPY_DONE B8(0x20000260)  /* 1: no picture is being copied to the screen */
#define ST_I2C ((volatile uint8_t *)0x200023B0)   /* what st_i2c_read() read */

/* Written by the patch, always in the main loop and only while F98 OS is open */
#define ST_DRAW_IN B8(0x200001CE)    /* list of drawing jobs: next free and next to do */
#define ST_DRAW_OUT B8(0x200001CF)
#define ST_EVENT_IN B8(0x200001E5)   /* list of menu events, same */
#define ST_EVENT_OUT B8(0x200001E6)
#define ST_MEDIA_SEND B8(0x2000005E) /* a media report is waiting to be sent */
#define ST_MEDIA_LO B8(0x20000073)
#define ST_MEDIA_HI B8(0x20000074)
#define ST_KNOB_NOW B8(0x20000058)   /* knob contacts as the stock reader last saw them, */
#define ST_KNOB_LAST B8(0x20000059)  /* ... their last steady position, */
#define ST_KNOB_WAIT B8(0x2000005A)  /* ... and how often it still wants to see them */
#define ST_MEDIA_UP B8(0x2000005B)   /* ms until the knob's volume key is released */

/* Functions (bit 0 marks Thumb code) */
#define st_window ((void (*)(uint32_t x0, uint32_t y0, uint32_t x1, uint32_t y1))0x696F)
#define st_draw_home ((void (*)(void))0xEEE9)
#define st_draw_picture ((void (*)(void))0xF509)
#define st_activity ((void (*)(void))0x412D)  /* puts off sleep */
#define ST_AWAKE (*(volatile uint16_t *)0x20000104) /* set to 200 by every action on the cable */
#define st_i2c_read ((void (*)(uint32_t dev, uint32_t reg, uint32_t n))0x12103)

/* Lights. Written in the main loop only, in the way of the stock routine 0x397A,
 * which carries out the USB command 13h. */
#define ST_MODE B8(0x20000144)       /* colour: 0-7 stock palette, 8 rainbow, FF as in ST_LIGHT */
#define ST_LIGHT_STEP B8(0x20000145) /* what the light engine does now; 0: the start animation still runs */
#define ST_EFFECT B8(0x20000146)     /* stock effect number - 1; 14h: off, or the per-key picture */
#define ST_SPEED_NEW B8(0x20000148)  /* 1: st_light_speed() has something to do */
#define ST_BRIGHT B8(0x20000155)     /* 0-5 */
#define ST_SPEED B8(0x20000157)      /* 0-5 */
#define ST_WAY B8(0x20000159)        /* direction, 0 or 1 */
#define ST_LIGHT ((volatile uint8_t *)0x2000141C) /* effect (80h picture), r, g, b, 3 unused, rainbow, brightness, speed, direction */
#define ST_SLEEP B8(0x200000EA)      /* 0 never, 1, 5, 30 minutes; read again from flash ten times a second */
#define ST_PALETTE ((const uint8_t *)0x12A2E) /* r, g, b of colours 0-7 */
#define st_light_bright ((void (*)(void))0xB001)
#define st_light_effect ((void (*)(void))0xD947)
#define st_light_speed ((void (*)(void))0xB101)

/* What the computer is doing, read only */
#define ST_USB_STEP B8(0x200000B6)   /* not 0: between a command and its commit */
#define ST_LIVE_USB B8(0x200000B5)   /* counts down after live colours */
#define ST_LIVE_AIR B8(0x200000B3)   /* same, by radio */

/* Flash. 1 KB pages. st_page_write() copies a page to a buffer of the stock
 * firmware, changes n bytes at `offset`, erases and writes it back; it is what every
 * Fn light key uses. It waits for the watchdog if the chip reports an error.
 * st_erase() and st_program() refuse addresses below 0x8000 and check nothing else. */
#define st_page_write ((void (*)(uint32_t page, const uint8_t *data, uint32_t offset, uint32_t n))0x1DAF)
#define st_erase ((void (*)(uint32_t page))0x8C01)
#define st_program ((uint32_t (*)(uint32_t at, uint32_t n, const uint8_t *data))0x8C77) /* 0 = good; whole 8 bytes */
#define ST_PAGE_STATE 0x8000u        /* saved by command F0h and the Fn keys, bytes 0-13h; colour for the start 20h-26h */
#define ST_PAGE_OPTIONS 0x9000u      /* command 17h; byte 6 is the sleep time */
#define ST_PAGE_LIGHT 0x9800u        /* command 13h */

#define ST_SAVED_FROM 0x146, 0x144, 0x15A, 0x155, 0x157, 0x182, 0x183, 0x186, 0x184, \
                      0x0DA, 0x0DB, 0x04D, 0x1EB, 0x050, 0x1EA, 0x04E, 0x1BC /* what command F0h saves, in its order */
#define ST_KNOB_READ() ((uint8_t)((P1_DATA >> 2 & 1) | (P0_DATA >> 9 & 2))) /* contacts P1.2 and P0.10 */
#define KNOB_ORDER(c) ((uint8_t)((c) >> 1 | ((c) & 1) << 1))
#define KNOB_ANY_REST /* its stock reader counts at the other end of a click, so the resting positions are not known */
