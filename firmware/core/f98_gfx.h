/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Drawing in strips, without a framebuffer. */
#ifndef F98_GFX_H
#define F98_GFX_H

#include "f98_font.h"
#include "f98_hal.h"

#define F98_RGB(r, g, b) ((uint16_t)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3)))

/* Mark an area for redrawing. */
void f98_gfx_dirty(int x, int y, int w, int h);
void f98_gfx_dirty_all(void);
void f98_gfx_dirty_none(void); /* forget the marked areas */
bool f98_gfx_is_dirty(void);
/* Redraw one strip of the marked areas, so that keys and radio never wait for a
 * whole screen. `paint` draws the whole screen from the current state; everything
 * outside the strip is clipped. */
void f98_gfx_flush(void (*paint)(void));
/* The same for a picture whose rows from `top` on come in equal pairs: paints
 * only one row of a pair, and up to F98_GFX_PAIRS pairs per call; only one pair
 * when an area begins, as the caller has just spent time on making it. */
#define F98_GFX_PAIRS 5
void f98_gfx_flush_pairs(void (*paint)(void), int top);

/* Drawing functions; only valid inside `paint`. */
bool f98_gfx_visible(int x, int y, int w, int h);
void f98_gfx_clip_rows(int *y0, int *y1); /* rows being painted: y0 <= y < y1 */
/* In rows y..y+h-1, fill `len` pixels every `step` pixels, starting at x. */
void f98_gfx_comb(int x, int y, int h, int step, int len, uint16_t c);
void f98_gfx_fill(int x, int y, int w, int h, uint16_t c);
/* The pixels of row y, which must be one of those being painted: x0 <= x < x1 */
uint16_t *f98_gfx_row(int y, int *x0, int *x1);
void f98_gfx_row4(int y, const uint16_t c[4]); /* a full row of a 4-pixel pattern */
void f98_gfx_pixel(int x, int y, uint16_t c);
void f98_gfx_box(int x, int y, int w, int h, int t, uint16_t c);   /* outline */
void f98_gfx_round(int x, int y, int w, int h, int r, uint16_t c); /* filled, r 0-5 */
int f98_gfx_glyph(int x, int y, char ch, uint8_t font, uint8_t scale, uint16_t c);
int f98_gfx_text(int x, int y, const char *s, uint8_t font, uint16_t c); /* returns end x */
/* As above, shortened with ".." when wider than max_w. */
void f98_gfx_text_fit(int x, int y, int max_w, const char *s, uint8_t font, uint16_t c);
int f98_gfx_text_w(const char *s, uint8_t font);
int f98_gfx_text_h(uint8_t font); /* capital height */
void f98_gfx_icon(int x, int y, int icon, uint8_t font, uint16_t c); /* 8*F98_S square */
void f98_gfx_digit(int x, int y, int digit, int bold, uint16_t top, uint16_t bottom);

/* Let a colour shine over w pixels of a row that are already drawn, t = 0-255. */
void f98_gfx_tint(int x, int y, int w, uint16_t c, int t);

/* Light on what is already there, one pixel wide and h high: opacity a (0-65280)
 * at the top, growing by `step` with every pixel down. */
void f98_gfx_light(int x, int y, int h, uint16_t c, int a, int step);

/* Mix two colours; t = 0 gives a, t = 255 gives b. */
uint16_t f98_mix(uint16_t a, uint16_t b, int t);

/* Decimal text of v into out (at least 11 bytes); returns the length. */
int f98_utoa(uint32_t v, char *out);

#ifdef F98_TEST
extern unsigned f98_gfx_truncated; /* how often text_fit had to shorten */
#endif

#endif
