/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Draws the maze as the walker sees it. */
#ifndef F98_MAZEVIEW_H
#define F98_MAZEVIEW_H

#include "f98_hal.h"
#include "f98_maze.h"

#define F98_MAZEVIEW_COLS (F98_W / 2) /* a column is 2 pixels wide */

/* One picture. The screen is sent in many strips, so all of them must show the
 * same moment: f98_mazeview_look() takes it, f98_mazeview_paint() draws it. */
typedef struct {
    uint16_t step[F98_MAZEVIEW_COLS]; /* wall texture per pixel downwards; grows with distance */
    uint8_t u[F98_MAZEVIEW_COLS];     /* place on the wall, 0-255 across a block */
    uint8_t shade[F98_MAZEVIEW_COLS];
    int16_t x, y;                     /* the walker this was made for */
    int16_t exit_mid;                 /* pixels from the left */
    uint16_t exit_step;               /* like step; 0 = not in view */
    uint8_t angle;
} f98_mazeview_t;

void f98_mazeview_look(f98_mazeview_t *v, const f98_maze_t *g);
/* Has the walker moved since? */
bool f98_mazeview_old(const f98_mazeview_t *v, const f98_maze_t *g);
/* Rows come in equal pairs, counted from the top. Over the whole width, rows top to top + h - 1; only inside `paint`. */
void f98_mazeview_paint(const f98_mazeview_t *v, int top, int h);

#endif
