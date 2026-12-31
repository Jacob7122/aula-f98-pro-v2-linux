/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Screens of the two games: input, drawing, pause and result boxes. */
#ifndef F98_PLAY_H
#define F98_PLAY_H

#include "f98_hal.h"

typedef enum { F98_PLAY_NONE, F98_PLAY_BLOCKS, F98_PLAY_PONG } f98_play_t;

void f98_play_start(f98_play_t game, uint8_t mode, uint32_t seed, uint32_t best);
/* Returns false once the player has chosen to leave. */
bool f98_play_event(f98_input_t in, bool down);
void f98_play_tick(uint16_t ms);
void f98_play_paint(void);
/* Best block score, including the running game. */
uint32_t f98_play_best(void);
/* true while a game is running and not paused or finished. */
bool f98_play_active(void);

#ifdef F98_TEST
#include "f98_blocks.h"
#include "f98_pong.h"
f98_blocks_t *f98_play_blocks(void);
f98_pong_t *f98_play_pong(void);
#endif

#endif
