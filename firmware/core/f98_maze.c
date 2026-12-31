/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_maze.h"

#include <string.h>

#define FP 256
#define STEP 6 /* walked in one time step */

static const int8_t way_x[4] = {1, 0, -1, 0}, way_y[4] = {0, 1, 0, -1};

static uint32_t next_random(uint32_t *s)
{
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *s = x;
}

bool f98_maze_wall(const f98_maze_t *g, int x, int y)
{
    return x < 0 || y < 0 || x >= F98_MAZE_BLOCKS || y >= F98_MAZE_BLOCKS || (g->wall[y] >> x & 1);
}

/* A room inside the maze that was not dug yet. */
static bool untouched(const f98_maze_t *g, int x, int y)
{
    return x > 0 && y > 0 && x < 2 * g->cols && y < 2 * g->rows && f98_maze_wall(g, x, y);
}

/* Dig until there is no way on, then go back to the last room that has one.
 * That leaves exactly one way between any two rooms. The exit is the room with
 * the longest way from the start. */
static void dig(f98_maze_t *g)
{
    uint8_t path[F98_MAZE_ROOMS * F98_MAZE_ROOMS];
    int depth = 0, longest = 0, x = 1, y = 1;
    memset(g->wall, 0xFF, sizeof g->wall);
    g->wall[1] &= ~2u;
    for (;;) {
        int d = (int)(next_random(&g->rng) >> 8 & 3), tries = 4;
        while (tries && !untouched(g, x + 2 * way_x[d], y + 2 * way_y[d])) {
            d = (d + 1) & 3;
            tries--;
        }
        if (tries) {
            path[depth++] = (uint8_t)d;
            for (int i = 0; i < 2; i++) {
                x += way_x[d];
                y += way_y[d];
                g->wall[y] &= ~(1ul << x);
            }
            if (depth > longest) {
                longest = depth;
                g->exit_x = (uint8_t)x;
                g->exit_y = (uint8_t)y;
            }
        } else if (depth) {
            d = path[--depth];
            x -= 2 * way_x[d];
            y -= 2 * way_y[d];
        } else {
            return;
        }
    }
}

static bool wall_at(const f98_maze_t *g, int heading)
{
    heading &= 3;
    return f98_maze_wall(g, (g->x >> 8) + way_x[heading], (g->y >> 8) + way_y[heading]);
}

void f98_maze_init(f98_maze_t *g, int level, uint32_t seed)
{
    memset(g, 0, sizeof *g);
    g->rng = seed ? seed : 1;
    g->cols = (uint8_t)(level < 4 ? 4 + level : F98_MAZE_ROOMS);
    g->rows = (uint8_t)(level < 5 ? 3 + level : F98_MAZE_ROOMS);
    dig(g);
    g->x = g->y = FP + FP / 2;
    g->heading = wall_at(g, 0); /* the first room has a way right or down */
    g->angle = (uint8_t)(g->heading * F98_MAZE_QUARTER);
}

void f98_maze_turn(f98_maze_t *g, int quarters)
{
    int t = g->turns + quarters;
    g->turns = (int8_t)(t > 2 ? 2 : t < -2 ? -2 : t);
    g->go = false;
}

void f98_maze_walk(f98_maze_t *g) { g->go = true; }

static void step(f98_maze_t *g)
{
    int goal = g->heading * F98_MAZE_QUARTER;
    if (g->left) { /* between two rooms */
        int d = g->left < STEP ? g->left : STEP;
        g->left = (int16_t)(g->left - d);
        g->x = (int16_t)(g->x + d * way_x[g->heading]);
        g->y = (int16_t)(g->y + d * way_y[g->heading]);
        if (g->left)
            return;
        if (g->x >> 8 == g->exit_x && g->y >> 8 == g->exit_y) {
            g->done = true;
            return;
        }
        /* Nothing to decide here: keep walking. */
        if (!g->turns && wall_at(g, g->heading + 1) && wall_at(g, g->heading + 3))
            g->go = true;
    }
    if (g->angle != goal) {
        int d = (goal - g->angle) & 127;
        g->angle = (uint8_t)((g->angle + (d < 64 ? 1 : 127)) & 127);
    } else if (g->turns) {
        int d = g->turns > 0 ? 1 : -1;
        g->turns = (int8_t)(g->turns - d);
        g->heading = (uint8_t)((g->heading + d) & 3);
    } else if (g->go) {
        g->go = false;
        if (!wall_at(g, g->heading))
            g->left = 2 * FP;
    }
}

void f98_maze_tick(f98_maze_t *g, uint16_t ms)
{
    if (ms > 100)
        ms = 100; /* after a hiccup, go on instead of catching up */
    if (g->done)
        return;
    g->time_ms += ms;
    g->acc_ms = (int16_t)(g->acc_ms + ms);
    while (g->acc_ms >= F98_MAZE_STEP_MS && !g->done) {
        g->acc_ms = (int16_t)(g->acc_ms - F98_MAZE_STEP_MS);
        step(g);
    }
}
