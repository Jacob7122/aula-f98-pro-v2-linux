/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_pong.h"

#include <string.h>

#define FP 256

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

/* Send the ball off; slope -256..256 maps to about -50..50 degrees. */
static void launch(f98_pong_t *g, int dir, int32_t slope)
{
    g->vy = g->speed * slope / 256 * 196 / 256;
    g->vx = dir * (int32_t)isqrt((uint32_t)(g->speed * g->speed - g->vy * g->vy));
}

static int32_t start_speed(const f98_pong_t *g)
{
    static const uint8_t percent[4] = {80, 100, 120, 100};
    return (int32_t)g->w * FP * percent[g->mode] / 100 / 92;
}

/* The computer's mistakes for the ball that is now on its way: it notices the
 * new direction late, and aims worse at steep and at fast balls. */
static void new_aim(f98_pong_t *g)
{
    static const uint8_t error[4] = {70, 48, 44, 0}; /* percent of the paddle */
    /* Added when the ball moves up or down as fast as a player's paddle. */
    static const uint8_t steep[4] = {36, 34, 39, 0};
    static const uint8_t delay[4] = {20, 14, 8, 0}; /* steps */
    int32_t vy = g->vy < 0 ? -g->vy : g->vy;
    int32_t percent = error[g->mode] + steep[g->mode] * vy / ((int32_t)g->h * FP / 55);
    int32_t range = (int32_t)g->pad_h * percent / 100;
    g->aim = (int16_t)((int32_t)((next_random(&g->rng) >> 8) % (uint32_t)(2 * range + 1)) - range);
    g->react = (int16_t)(delay[g->mode] + (next_random(&g->rng) >> 8) % 6);
}

static void serve(f98_pong_t *g, int to)
{
    g->serve_to = (int8_t)to;
    g->x = ((int32_t)g->w - g->ball) * FP / 2;
    g->y = ((int32_t)g->h - g->ball) * FP / 2;
    g->vx = g->vy = 0;
    g->speed = start_speed(g);
    g->serve_ms = F98_PONG_SERVE_MS;
    g->state = F98_PONG_SERVE;
    new_aim(g);
}

void f98_pong_init(f98_pong_t *g, uint8_t mode, int w, int h, int ball, uint32_t seed)
{
    memset(g, 0, sizeof *g);
    g->mode = mode;
    g->w = (int16_t)w;
    g->h = (int16_t)h;
    g->ball = (int16_t)ball;
    g->pad_w = (int16_t)ball;
    g->pad_h = (int16_t)(h / 5);
    g->pad_x = (int16_t)ball;
    g->rng = seed ? seed : 0x5EEDu;
    g->paddle[0] = g->paddle[1] = (int32_t)(h - g->pad_h) * FP / 2;
    serve(g, (next_random(&g->rng) & 0x100) ? 1 : -1);
}

void f98_pong_nudge(f98_pong_t *g, int player, int n)
{
    int32_t limit = (int32_t)g->h * FP;
    if ((n > 0) != (g->push[player] > 0))
        g->push[player] = 0; /* turning back takes effect at once */
    g->push[player] = clamp(g->push[player] + n * (int32_t)g->h * FP / 10, -limit, limit);
}

/* Where the ball will be when it reaches the computer's paddle. */
static int32_t predict(const f98_pong_t *g)
{
    int32_t face = (int32_t)(g->pad_x + g->pad_w) * FP;
    int32_t range = (int32_t)(g->h - g->ball) * FP;
    if (g->vx >= 0 || g->x <= face)
        return g->y;
    int32_t steps = (g->x - face) / -g->vx;
    int32_t y = (g->y + g->vy * steps) % (2 * range);
    if (y < 0)
        y += 2 * range;
    return y > range ? 2 * range - y : y;
}

static void move_computer(f98_pong_t *g)
{
    static const uint8_t pace[3] = {50, 78, 95};   /* top speed, percent of a player's */
    static const uint8_t sight[3] = {50, 72, 100}; /* how early it reacts, percent of w */
    int32_t target = (int32_t)g->h * FP / 2, top = g->paddle[0];
    if (g->vx < 0 && g->react > 0)
        g->react--;
    else if (g->vx < 0 && g->x < (int32_t)g->w * FP / 100 * sight[g->mode]) {
        target = (g->mode == F98_PONG_HARD ? predict(g) : g->y) + g->ball * FP / 2;
        target += g->aim * FP;
    }
    int32_t max = (int32_t)g->h * FP / 55 * pace[g->mode] / 100;
    int32_t want = target - (int32_t)g->pad_h * FP / 2 - top;
    if (want > -FP && want < FP)
        want = 0; /* no trembling */
    g->paddle[0] = top + clamp(want, -max, max);
}

static void move_paddles(f98_pong_t *g)
{
    int32_t lowest = (int32_t)(g->h - g->pad_h) * FP;
    for (int p = 0; p < 2; p++) {
        if (p == 0 && g->mode != F98_PONG_TWO) {
            move_computer(g);
        } else {
            int32_t max = (int32_t)g->h * FP / 16;
            int32_t d = clamp(g->push[p], -max, max);
            g->push[p] -= d;
            g->paddle[p] += d + g->dir[p] * ((int32_t)g->h * FP / 55);
        }
        g->paddle[p] = clamp(g->paddle[p], 0, lowest);
    }
}

static void hit(f98_pong_t *g, int p)
{
    int32_t middle = g->y + g->ball * FP / 2 - g->paddle[p] - (int32_t)g->pad_h * FP / 2;
    int32_t slope = middle * 2 / (g->pad_h + g->ball); /* -256..256 */
    /* Never perfectly flat, so that rallies keep moving. */
    slope = clamp(slope + (int32_t)((next_random(&g->rng) >> 8) % 25) - 12, -256, 256);
    int32_t top = start_speed(g) * 9 / 4;
    g->speed += g->speed / 16;
    if (g->speed > top)
        g->speed = top;
    launch(g, p ? -1 : 1, slope);
    if (p)
        new_aim(g);
}

/* Move the ball by one part of a step, at most one pixel each way. */
static void move_ball(f98_pong_t *g, int32_t dx, int32_t dy)
{
    int32_t ball = g->ball * FP, lowest = (int32_t)g->h * FP - ball;
    g->x += dx;
    g->y += dy;
    if (g->y < 0) {
        g->y = -g->y;
        g->vy = -g->vy;
    } else if (g->y > lowest) {
        g->y = 2 * lowest - g->y;
        g->vy = -g->vy;
    }
    int p = g->vx > 0;
    int32_t left = p ? (int32_t)(g->w - g->pad_x - g->pad_w) * FP : g->pad_x * FP;
    int32_t right = left + g->pad_w * FP;
    if (g->x + ball > left && g->x < right && g->y + ball > g->paddle[p] &&
        g->y < g->paddle[p] + g->pad_h * FP) {
        g->x = p ? left - ball : right;
        hit(g, p);
    }
}

void f98_pong_step(f98_pong_t *g)
{
    if (g->state == F98_PONG_OVER)
        return;
    move_paddles(g);
    if (g->state == F98_PONG_SERVE) {
        g->serve_ms = (int16_t)(g->serve_ms - F98_PONG_STEP_MS);
        if (g->serve_ms <= 0) {
            g->state = F98_PONG_PLAY;
            launch(g, g->serve_to, (int32_t)((next_random(&g->rng) >> 8) % 241) - 120);
        }
        return;
    }
    /* Small parts, so that the ball cannot jump over a paddle. */
    int32_t ax = g->vx < 0 ? -g->vx : g->vx, ay = g->vy < 0 ? -g->vy : g->vy;
    int32_t parts = (ax > ay ? ax : ay) / FP + 1;
    for (int32_t i = 0; i < parts; i++)
        move_ball(g, g->vx / parts, g->vy / parts);

    int scorer = g->x + g->ball * FP < 0 ? 1 : g->x > (int32_t)g->w * FP ? 0 : -1;
    if (scorer < 0)
        return;
    g->score[scorer]++;
    serve(g, scorer ? -1 : 1);
    if (g->score[scorer] >= F98_PONG_GOAL)
        g->state = F98_PONG_OVER;
}

void f98_pong_tick(f98_pong_t *g, uint16_t ms)
{
    if (ms > 100)
        ms = 100; /* after a hiccup, go on instead of catching up */
    g->acc_ms = (int16_t)(g->acc_ms + ms);
    while (g->acc_ms >= F98_PONG_STEP_MS) {
        g->acc_ms = (int16_t)(g->acc_ms - F98_PONG_STEP_MS);
        f98_pong_step(g);
    }
}
