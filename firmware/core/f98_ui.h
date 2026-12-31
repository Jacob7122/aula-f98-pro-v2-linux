/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Themed building blocks shared by all screens. */
#ifndef F98_UI_H
#define F98_UI_H

#include "f98_gfx.h"
#include "f98_icons.h"
#include "f98_theme.h"

#define F98_TITLE_H (F98_S == 2 ? 22 : 14)
#define F98_ROW_H (F98_S == 2 ? 22 : 14)
#define F98_ICON (8 * F98_S)

extern const f98_theme_t *f98_th; /* current theme */

/* The blades take room at both sides. */
#define F98_BLADES (f98_th->background == F98_BG_BLADES)
#define F98_EDGE ((F98_BLADES ? 14 : 4) * F98_S) /* text on the home screen */

/* One theme's home screen: a shelf with a curved edge, and a round button in
 * each lower corner. */
#define F98_SHELF (f98_th->background == F98_BG_SHELF)
#define F98_SHELF_Y (F98_H - (F98_WIDE ? 25 * F98_S : 44 * F98_S)) /* edge at the sides */
#define F98_SHELF_DIP (4 * F98_S)                                  /* lower in the middle */
#define F98_BUTTON_R (F98_WIDE ? 10 * F98_S + 1 : 15 * F98_S)
#define F98_BUTTON_X (F98_BUTTON_R + F98_S + 1) /* from the nearest side */
#define F98_BUTTON_Y (F98_H - F98_BUTTON_X)
void f98_ui_button(int x);
void f98_ui_rule(int y); /* line across the screen, as on the shelf */

/* These backgrounds have bright artwork behind the text. Where it is small, the
 * panel colour covers the artwork: over whole rows, t = 0-255. */
#define F98_ARTWORK (f98_th->background == F98_BG_TOWERS || f98_th->background == F98_BG_WAVE)
#define F98_SHADE (f98_th->background == F98_BG_TOWERS ? 180 : 160)
void f98_ui_shade(int y, int h, int t);

void f98_ui_background(void);
void f98_ui_panel(int x, int y, int w, int h);
/* A row of icons with entry `lit` in front, its name beside it. */
void f98_ui_categories(int lit, const char *name, const char *right);
void f98_ui_title(const char *title, const char *right);

typedef struct {
    const char *label;
    const char *value;  /* or 0 */
    uint8_t icon;       /* or 0 */
    uint8_t value_icon; /* or 0; drawn at the right */
    bool selected;
    bool faded;
    const uint16_t *swatch; /* 4 colours, side by side */
} f98_row_t;
void f98_ui_row(int y, int w, const f98_row_t *row);
void f98_ui_scrollbar(int y, int h, int top, int shown, int count);

/* Large digit in the theme's style: 0-9, -1 for blank, -2 for "not known". */
void f98_ui_digit(int x, int y, int d);

#define F98_COLON_W (F98_DIGIT_W * 2 / 5)
#define F98_DIGIT_GAP (F98_S * 2)
#define F98_CLOCK_W (4 * F98_DIGIT_W + F98_COLON_W + 4 * F98_DIGIT_GAP)
void f98_ui_clock(int x, int y, const int8_t digit[4], bool colon);

#define F98_BATTERY_W (13 * F98_S)
void f98_ui_battery(int x, int y, uint8_t percent, bool charging);
/* Small round motion tracker, an ornament; x, y is its centre. */
void f98_ui_tracker(int x, int y, int r);
/* Ribbed conduits as frames: upright, 7 pixels wide, and lying down, 5 high. */
void f98_ui_conduit(int x);
void f98_ui_conduit_across(int y);
/* Clock face without a second hand; tick numbers are minutes. hour < 0: no hands. */
void f98_ui_dial(int x, int y, int r, int hour, int minute);
/* From the centre to `len` pixels away in the direction of a tick, 0-59. */
void f98_ui_hand(int tick, int len, int *dx, int *dy);
/* Month as a table that starts on Sunday; first: weekday of day 1. */
#define F98_CAL_COL (F98_S == 2 ? 15 : 10)
#define F98_CAL_ROW (F98_S == 2 ? 8 : 7)
#define F98_CAL_W (7 * F98_CAL_COL + 5)
#define F98_CAL_H (7 * F98_CAL_ROW + 3)
void f98_ui_calendar(int x, int y, int first, int days, int today);
/* Text with a dark backing where a theme's artwork may cross it. */
void f98_ui_label(int x, int y, const char *s, uint8_t font, uint16_t c);
void f98_ui_chip(int x, int y, int w, int h, const char *text, bool on);
/* Row of colour cells imitating the lighting effect. */
void f98_ui_preview(int x, int y, int w, int h, const uint8_t *settings, uint16_t t);
void f98_ui_slider(int x, int y, int w, int h, int value, int steps);

/* Centred box with a heading, an optional line, and stacked choices. */
typedef struct {
    const char *title;
    const char *line; /* or 0 */
    const char *options[3];
    uint8_t count;
    uint8_t sel;
} f98_dialog_t;
void f98_ui_dialog(const f98_dialog_t *d);
void f98_ui_dialog_dirty(const f98_dialog_t *d);

void f98_ui_toast(const char *text);
void f98_ui_toast_dirty(void);

void f98_ui_text_center(int x, int w, int y, const char *s, uint8_t font, uint16_t c);

#endif
