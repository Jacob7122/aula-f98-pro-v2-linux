/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The first F98 Pro with firmware 1.20 (USB name AULA-F98Pro, image sum 4ACA). Included by
 * stock.h with STOCK_FIRST_120. Its variables, its knob and the hook lie where they do in the
 * V2; only these functions, one table and the meaning of ST_KNOB_MODE do not. Found by
 * comparing it with 1.07. */
#define ST_KNOB_MODE B8(0x20000052)  /* 1: the knob is the volume, else (as delivered) it turns the
                                      * stock menu; Fn + knob switches. Written by take_knob(). */
#define ST_MENU (ST_KNOB_MODE != 1)
#define st_window ((void (*)(uint32_t x0, uint32_t y0, uint32_t x1, uint32_t y1))0xE287)
#define st_draw_home ((void (*)(void))0xF351)
#define st_draw_picture ((void (*)(void))0xF9B5)
#define st_activity ((void (*)(void))0x4381)  /* puts off sleep */
#define st_i2c_read ((void (*)(uint32_t dev, uint32_t reg, uint32_t n))0x130F7)
#define ST_PALETTE ((const uint8_t *)0x13AFA) /* r, g, b of colours 0-7 */
#define st_light_bright ((void (*)(void))0xB001)
#define st_light_effect ((void (*)(void))0xD941)
#define st_light_speed ((void (*)(void))0xB10B)
#define st_page_write ((void (*)(uint32_t page, const uint8_t *data, uint32_t offset, uint32_t n))0x1F3D)
#define st_erase ((void (*)(uint32_t page))0x1259D)
#define st_program ((uint32_t (*)(uint32_t at, uint32_t n, const uint8_t *data))0x1261F) /* 0 = good; whole 8 bytes */
