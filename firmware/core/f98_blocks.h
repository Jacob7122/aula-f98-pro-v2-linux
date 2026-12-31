/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Rules of the falling-block game. Knows nothing about the screen. */
#ifndef F98_BLOCKS_H
#define F98_BLOCKS_H

#include <stdbool.h>
#include <stdint.h>

#define F98_BLOCKS_COLS 10
#define F98_BLOCKS_HIDDEN 2 /* rows above the visible well */
#define F98_BLOCKS_ROWS (20 + F98_BLOCKS_HIDDEN)
#define F98_BLOCKS_MAX_SCORE 999999u
#define F98_BLOCKS_CLEAR_MS 260
#define F98_BLOCKS_LOCK_MS 500
#define F98_BLOCKS_LOCK_MOVES 15

enum { F98_BLOCKS_PLAY, F98_BLOCKS_CLEARING, F98_BLOCKS_OVER };

typedef struct {
    uint8_t cell[F98_BLOCKS_ROWS][F98_BLOCKS_COLS]; /* 0 = empty, 1-7 = kind + 1 */
    uint32_t rng;
    uint32_t score;
    uint32_t full_rows; /* bit per row while clearing */
    uint16_t lines;
    uint16_t revision; /* changes whenever the stack changes */
    int16_t fall_ms, lock_ms, clear_ms;
    int8_t x, y;
    uint8_t kind, rot, next;
    uint8_t bag[7], bag_left;
    uint8_t level;
    uint8_t lock_moves;
    uint8_t state;
    bool soft; /* soft drop key is held */
} f98_blocks_t;

void f98_blocks_init(f98_blocks_t *g, uint32_t seed);
/* 4x4 bit mask of a piece; the top row is in the highest four bits. */
uint16_t f98_blocks_shape(uint8_t kind, uint8_t rot);
bool f98_blocks_fits(const f98_blocks_t *g, uint8_t kind, uint8_t rot, int x, int y);
bool f98_blocks_move(f98_blocks_t *g, int dx);
bool f98_blocks_rotate(f98_blocks_t *g, int dir); /* 1 = clockwise, -1 = back */
void f98_blocks_hard_drop(f98_blocks_t *g);
int f98_blocks_ghost_y(const f98_blocks_t *g);
void f98_blocks_tick(f98_blocks_t *g, uint16_t ms);
uint16_t f98_blocks_fall_time(uint8_t level); /* ms per row */

#endif
