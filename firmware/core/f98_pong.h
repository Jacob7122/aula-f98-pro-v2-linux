/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Rules of the paddle game, in 24.8 fixed point. Knows nothing about the
 * screen except the size of its playing field. */
#ifndef F98_PONG_H
#define F98_PONG_H

#include <stdbool.h>
#include <stdint.h>

#define F98_PONG_GOAL 7      /* points to win */
#define F98_PONG_STEP_MS 16  /* time per physics step */
#define F98_PONG_SERVE_MS 900

enum { F98_PONG_EASY, F98_PONG_NORMAL, F98_PONG_HARD, F98_PONG_TWO }; /* mode */
enum { F98_PONG_SERVE, F98_PONG_PLAY, F98_PONG_OVER };                 /* state */

typedef struct {
    int32_t x, y, vx, vy;   /* ball, top left corner */
    int32_t paddle[2];      /* top edge; 0 = left, 1 = right */
    int32_t push[2];        /* distance still to go from knob turns */
    int32_t speed;
    uint32_t rng;
    int16_t w, h;           /* field in pixels */
    int16_t ball, pad_w, pad_h, pad_x; /* sizes; pad_x = gap to the edge */
    int16_t serve_ms, acc_ms;
    int16_t aim;            /* error of the computer player, pixels */
    int16_t react;          /* steps until it notices where the ball goes */
    int8_t dir[2];          /* keys held: -1 up, 1 down */
    uint8_t score[2];
    uint8_t mode, state;
    int8_t serve_to;        /* -1 left, 1 right */
} f98_pong_t;

void f98_pong_init(f98_pong_t *g, uint8_t mode, int w, int h, int ball, uint32_t seed);
/* Turn of the knob for a player: n detents, positive = down. */
void f98_pong_nudge(f98_pong_t *g, int player, int n);
void f98_pong_tick(f98_pong_t *g, uint16_t ms);
/* One physics step; tick() calls it as often as needed. */
void f98_pong_step(f98_pong_t *g);

#endif
