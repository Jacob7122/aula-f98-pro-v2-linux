/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Rules of the brick game, in 24.8 fixed point. Knows nothing about the
 * screen except the size of its playing field. */
#ifndef F98_BREAKOUT_H
#define F98_BREAKOUT_H

#include <stdbool.h>
#include <stdint.h>

#define F98_BREAKOUT_COLS 10
#define F98_BREAKOUT_ROWS 6
#define F98_BREAKOUT_LIVES 3
#define F98_BREAKOUT_STEP_MS 16 /* time per physics step */
#define F98_BREAKOUT_MAX_SCORE 999999

enum { F98_BREAKOUT_SERVE, F98_BREAKOUT_PLAY, F98_BREAKOUT_OVER }; /* state */

typedef struct {
    int32_t x, y, vx, vy;   /* ball, top left corner */
    int32_t paddle;         /* left edge */
    int32_t push;           /* distance still to go from knob turns */
    int32_t speed;
    uint32_t rng, score;
    uint16_t bricks[F98_BREAKOUT_ROWS]; /* bit x = brick in column x */
    int16_t w, h;           /* field in pixels */
    int16_t ball, pad_w, pad_h, pad_y;
    int16_t brick_x, brick_y, brick_w, brick_h; /* first brick; sizes with the gap */
    int16_t acc_ms;
    int8_t dir;             /* keys held: -1 left, 1 right */
    uint8_t lives, level, state;
} f98_breakout_t;

void f98_breakout_init(f98_breakout_t *g, int w, int h, int ball, uint32_t seed);
/* Turn of the knob: n detents, positive = right. */
void f98_breakout_nudge(f98_breakout_t *g, int n);
/* Send off the ball that waits on the paddle. */
void f98_breakout_launch(f98_breakout_t *g);
void f98_breakout_tick(f98_breakout_t *g, uint16_t ms);
/* One physics step; tick() calls it as often as needed. */
void f98_breakout_step(f98_breakout_t *g);

#endif
