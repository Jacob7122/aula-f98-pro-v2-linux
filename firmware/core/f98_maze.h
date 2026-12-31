/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Rules of the maze: a new one for every game, a walker, and an exit. Knows
 * nothing about the screen. Rooms lie on odd blocks, 2 blocks apart. */
#ifndef F98_MAZE_H
#define F98_MAZE_H

#include <stdbool.h>
#include <stdint.h>

#define F98_MAZE_ROOMS 8 /* at most, each way */
#define F98_MAZE_BLOCKS (2 * F98_MAZE_ROOMS + 1)
#define F98_MAZE_STEP_MS 10
#define F98_MAZE_QUARTER 32 /* angle of a quarter turn */

typedef struct {
    uint32_t wall[F98_MAZE_BLOCKS]; /* bit x of row y = wall */
    uint32_t rng, time_ms;
    int16_t x, y;     /* 24.8 blocks */
    int16_t left;     /* way to the next room, same unit */
    int16_t acc_ms;
    uint8_t cols, rows; /* rooms */
    uint8_t exit_x, exit_y; /* blocks */
    uint8_t heading;  /* quarter turns: 0 = +x, 1 = +y, clockwise on the map */
    uint8_t angle;    /* 0-127, on its way to the heading */
    int8_t turns;     /* quarter turns still to do, positive = right */
    bool go;          /* walk as soon as possible */
    bool done;
} f98_maze_t;

/* level 0 is the smallest maze; they stop growing at 5. */
void f98_maze_init(f98_maze_t *g, int level, uint32_t seed);
bool f98_maze_wall(const f98_maze_t *g, int x, int y);
void f98_maze_turn(f98_maze_t *g, int quarters);
/* Walk on to the next place with a choice. */
void f98_maze_walk(f98_maze_t *g);
void f98_maze_tick(f98_maze_t *g, uint16_t ms);

#endif
