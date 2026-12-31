/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_breakout.h"

#include <string.h>

#define FP 256
#define ALL ((1u << F98_BREAKOUT_COLS) - 1)

static uint32_t next_random(uint32_t *s)
{
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *s = x;
}

static int32_t clamp(int32_t v, int32_t lo, int32_t hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

static uint32_t isqrt(uint32_t v)
{
    uint32_t r = 0;
    for (uint32_t bit = 1ul << 30; bit; bit >>= 2) {
        if (v >= r + bit) {
            v -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
    }
    return r;
}

/* Upwards; slope -256..256 maps to about -50..50 degrees from upright, so the
 * ball always gets back down. */
static void send_up(f98_breakout_t *g, int32_t slope)
{
    g->vx = g->speed * slope / 256 * 196 / 256;
    g->vy = -(int32_t)isqrt((uint32_t)(g->speed * g->speed - g->vx * g->vx));
}

static int32_t start_speed(const f98_breakout_t *g)
{
    int faster = g->level < 10 ? g->level : 10;
    return (int32_t)g->h * FP * (100 + 6 * faster) / 100 / 72;
}

static void rest_on_paddle(f98_breakout_t *g)
{
    g->x = g->paddle + (int32_t)(g->pad_w - g->ball) * FP / 2;
    g->y = (int32_t)(g->pad_y - g->ball) * FP;
}

static void serve(f98_breakout_t *g)
{
    g->state = F98_BREAKOUT_SERVE;
    g->speed = start_speed(g);
    g->vx = g->vy = 0;
    rest_on_paddle(g);
}

static void fill(f98_breakout_t *g)
{
    static const uint16_t wall[4][F98_BREAKOUT_ROWS] = {
        {ALL, ALL, ALL, ALL, 0, 0},
        {0x155, 0x2AA, 0x155, 0x2AA, 0x155, 0x2AA}, /* chequered */
        {0x030, 0x078, 0x0FC, 0x1FE, ALL, 0},       /* pyramid */
        {0x333, 0x333, 0x333, 0x333, 0x333, 0x333}, /* columns */
    };
    memcpy(g->bricks, wall[(g->level - 1) & 3], sizeof g->bricks);
}

void f98_breakout_init(f98_breakout_t *g, int w, int h, int ball, uint32_t seed)
{
    memset(g, 0, sizeof *g);
    g->rng = seed ? seed : 1;
    g->w = (int16_t)w;
    g->h = (int16_t)h;
    g->ball = (int16_t)ball;
    g->pad_w = (int16_t)(w / 6);
    g->pad_h = (int16_t)(ball * 2 / 3);
    g->pad_y = (int16_t)(h - g->pad_h - ball / 2);
    g->brick_w = (int16_t)(w / F98_BREAKOUT_COLS);
    g->brick_h = (int16_t)(ball + 2);
    g->brick_x = (int16_t)((w - F98_BREAKOUT_COLS * g->brick_w + 1) / 2);
    g->brick_y = (int16_t)(ball + 2);
    g->paddle = (int32_t)(w - g->pad_w) * FP / 2;
    g->lives = F98_BREAKOUT_LIVES;
    g->level = 1;
    fill(g);
    serve(g);
}

void f98_breakout_nudge(f98_breakout_t *g, int n)
{
    int32_t limit = (int32_t)g->w * FP;
    if ((n < 0) != (g->push < 0))
        g->push = 0; /* the other way: at once */
    g->push = clamp(g->push + n * ((int32_t)g->w * FP / 14), -limit, limit);
}

void f98_breakout_launch(f98_breakout_t *g)
{
    if (g->state != F98_BREAKOUT_SERVE)
        return;
    g->state = F98_BREAKOUT_PLAY;
    send_up(g, (int32_t)((next_random(&g->rng) >> 8) % 257) - 128);
}

static void move_paddle(f98_breakout_t *g)
{
    int32_t max = (int32_t)g->w * FP / 24;
    int32_t d = clamp(g->push, -max, max);
    g->push -= d;
    g->paddle = clamp(g->paddle + d + g->dir * ((int32_t)g->w * FP / 60), 0,
                      (int32_t)(g->w - g->pad_w) * FP);
}

/* Take away the brick at a point of the field, if there is one. */
static bool break_brick(f98_breakout_t *g, int32_t x, int32_t y)
{
    int px = (int)(x >> 8) - g->brick_x, py = (int)(y >> 8) - g->brick_y;
    if (px < 0 || py < 0 || py >= F98_BREAKOUT_ROWS * g->brick_h)
        return false;
    int col = px / g->brick_w, row = py / g->brick_h;
    if (col >= F98_BREAKOUT_COLS || !(g->bricks[row] & (1u << col)))
        return false;
    g->bricks[row] = (uint16_t)(g->bricks[row] & ~(1u << col));
    g->score += (uint32_t)(F98_BREAKOUT_ROWS - row) * 10; /* the upper ones are worth more */
    if (g->score > F98_BREAKOUT_MAX_SCORE)
        g->score = F98_BREAKOUT_MAX_SCORE;
    return true;
}

/* Move the ball by one part of a step, at most one pixel each way. The ball is
 * smaller than a brick, so its corners are enough to find the bricks. */
static void move_ball(f98_breakout_t *g, int32_t dx, int32_t dy)
{
    const int32_t size = (int32_t)g->ball * FP - 1, right = (int32_t)(g->w - g->ball) * FP;

    g->x += dx;
    int32_t side = g->x + (dx > 0 ? size : 0);
    bool hit = break_brick(g, side, g->y);
    hit |= break_brick(g, side, g->y + size);
    if (g->x < 0 || g->x > right) {
        g->x = clamp(g->x, 0, right);
        hit = true;
    }
    if (hit && dx) {
        g->vx = -g->vx;
        g->x = clamp(g->x - dx, 0, right);
    }

    g->y += dy;
    side = g->y + (dy > 0 ? size : 0);
    hit = break_brick(g, g->x, side);
    hit |= break_brick(g, g->x + size, side);
    if (hit || g->y < 0) {
        g->vy = -g->vy;
        g->y -= dy;
    }

    if (g->vy > 0 && g->y + size >= (int32_t)g->pad_y * FP &&
        g->y < (int32_t)(g->pad_y + g->pad_h) * FP && g->x + size >= g->paddle &&
        g->x < g->paddle + (int32_t)g->pad_w * FP) {
        /* Where it meets the paddle decides the angle. */
        int32_t middle = g->x - g->paddle - (int32_t)(g->pad_w - g->ball) * FP / 2;
        int32_t slope = middle * 2 / (g->pad_w + g->ball);
        int32_t top = start_speed(g) * 7 / 4;
        g->speed = clamp(g->speed + g->speed / 40, 0, top);
        g->y = (int32_t)(g->pad_y - g->ball) * FP;
        send_up(g, clamp(slope + (int32_t)((next_random(&g->rng) >> 8) % 25) - 12, -256, 256));
    }
}

void f98_breakout_step(f98_breakout_t *g)
{
    if (g->state == F98_BREAKOUT_OVER)
        return;
    move_paddle(g);
    if (g->state == F98_BREAKOUT_SERVE) {
        rest_on_paddle(g);
        return;
    }
    /* Small parts, so that the ball cannot jump over anything. */
    int32_t ax = g->vx < 0 ? -g->vx : g->vx, ay = g->vy < 0 ? -g->vy : g->vy;
    int32_t parts = (ax > ay ? ax : ay) / FP + 1;
    int32_t dx = ax / parts, dy = ay / parts;
    for (int32_t i = 0; i < parts; i++)
        move_ball(g, g->vx < 0 ? -dx : dx, g->vy < 0 ? -dy : dy);

    uint16_t left = 0;
    for (int i = 0; i < F98_BREAKOUT_ROWS; i++)
        left |= g->bricks[i];
    if (!left) {
        if (g->level < 99)
            g->level++;
        fill(g);
        serve(g);
    } else if (g->y >= (int32_t)g->h * FP) {
        serve(g);
        if (!--g->lives)
            g->state = F98_BREAKOUT_OVER;
    }
}

void f98_breakout_tick(f98_breakout_t *g, uint16_t ms)
{
    if (ms > 100)
        ms = 100; /* after a hiccup, go on instead of catching up */
    g->acc_ms = (int16_t)(g->acc_ms + ms);
    while (g->acc_ms >= F98_BREAKOUT_STEP_MS) {
        g->acc_ms = (int16_t)(g->acc_ms - F98_BREAKOUT_STEP_MS);
        f98_breakout_step(g);
    }
}
