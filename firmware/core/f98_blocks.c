/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_blocks.h"

#include <string.h>

/* Pieces in the order I O T S Z J L, each turned clockwise step by step. */
static const uint16_t shapes[7][4] = {
    {0x0F00, 0x2222, 0x00F0, 0x4444},
    {0x6600, 0x6600, 0x6600, 0x6600},
    {0x4E00, 0x4640, 0x0E40, 0x4C40},
    {0x6C00, 0x4620, 0x06C0, 0x8C40},
    {0xC600, 0x2640, 0x0C60, 0x4C80},
    {0x8E00, 0x6440, 0x0E20, 0x44C0},
    {0x2E00, 0x4460, 0x0E80, 0xC440},
};

uint16_t f98_blocks_shape(uint8_t kind, uint8_t rot) { return shapes[kind][rot & 3]; }

uint16_t f98_blocks_fall_time(uint8_t level)
{
    static const uint16_t ms[] = {800, 700, 610, 530, 450, 380, 310, 250, 200, 160,
                                  130, 110, 95,  80,  70,  60,  50,  42,  36,  30};
    unsigned i = level ? level - 1u : 0u;
    return ms[i < 20 ? i : 19];
}

static uint32_t next_random(uint32_t *s)
{
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *s = x;
}

/* Every piece comes once in each group of seven. */
static uint8_t draw_piece(f98_blocks_t *g)
{
    if (!g->bag_left) {
        for (uint8_t i = 0; i < 7; i++)
            g->bag[i] = i;
        g->bag_left = 7;
    }
    uint8_t i = (uint8_t)((next_random(&g->rng) >> 8) % g->bag_left);
    uint8_t kind = g->bag[i];
    g->bag[i] = g->bag[--g->bag_left];
    return kind;
}

bool f98_blocks_fits(const f98_blocks_t *g, uint8_t kind, uint8_t rot, int x, int y)
{
    uint16_t m = f98_blocks_shape(kind, rot);
    for (int i = 0; i < 16; i++) {
        if (!(m & (0x8000u >> i)))
            continue;
        int cx = x + (i & 3), cy = y + (i >> 2);
        if (cx < 0 || cx >= F98_BLOCKS_COLS || cy < 0 || cy >= F98_BLOCKS_ROWS || g->cell[cy][cx])
            return false;
    }
    return true;
}

static void spawn(f98_blocks_t *g)
{
    g->kind = g->next;
    g->next = draw_piece(g);
    g->rot = 0;
    g->x = 3;
    g->y = 0;
    g->lock_ms = 0;
    g->lock_moves = 0;
    g->fall_ms = 0;
    g->state = F98_BLOCKS_PLAY;
    if (!f98_blocks_fits(g, g->kind, 0, g->x, g->y))
        g->state = F98_BLOCKS_OVER;
    else if (f98_blocks_fits(g, g->kind, 0, g->x, g->y + 1))
        g->y++; /* show it at once */
}

void f98_blocks_init(f98_blocks_t *g, uint32_t seed)
{
    memset(g, 0, sizeof *g);
    g->rng = seed ? seed : 0x5EEDu;
    g->level = 1;
    g->next = draw_piece(g);
    spawn(g);
}

static void add_score(f98_blocks_t *g, uint32_t n)
{
    g->score += n;
    if (g->score > F98_BLOCKS_MAX_SCORE)
        g->score = F98_BLOCKS_MAX_SCORE;
}

static bool grounded(const f98_blocks_t *g)
{
    return !f98_blocks_fits(g, g->kind, g->rot, g->x, g->y + 1);
}

/* Moving a landed piece gives more time, but not for ever. */
static void moved(f98_blocks_t *g)
{
    if (g->lock_ms && g->lock_moves < F98_BLOCKS_LOCK_MOVES) {
        g->lock_ms = 0;
        g->lock_moves++;
    }
}

bool f98_blocks_move(f98_blocks_t *g, int dx)
{
    if (g->state != F98_BLOCKS_PLAY || !f98_blocks_fits(g, g->kind, g->rot, g->x + dx, g->y))
        return false;
    g->x = (int8_t)(g->x + dx);
    moved(g);
    return true;
}

bool f98_blocks_rotate(f98_blocks_t *g, int dir)
{
    /* Places to try when the turned piece does not fit; mirrored for turns
     * to the left. The last three only help the long piece. */
    static const int8_t kick[9][2] = {{0, 0},   {-1, 0}, {1, 0},  {0, -1}, {-1, -1},
                                      {1, -1},  {-2, 0}, {2, 0},  {0, -2}};
    if (g->state != F98_BLOCKS_PLAY)
        return false;
    uint8_t rot = (uint8_t)((g->rot + dir) & 3);
    int tries = g->kind == 0 ? 9 : 6;
    for (int i = 0; i < tries; i++) {
        int x = g->x + kick[i][0] * dir, y = g->y + kick[i][1];
        if (!f98_blocks_fits(g, g->kind, rot, x, y))
            continue;
        g->x = (int8_t)x;
        g->y = (int8_t)y;
        g->rot = rot;
        moved(g);
        return true;
    }
    return false;
}

int f98_blocks_ghost_y(const f98_blocks_t *g)
{
    int y = g->y;
    while (f98_blocks_fits(g, g->kind, g->rot, g->x, y + 1))
        y++;
    return y;
}

static void lock_piece(f98_blocks_t *g)
{
    static const uint16_t points[5] = {0, 100, 300, 500, 800};
    uint16_t m = f98_blocks_shape(g->kind, g->rot);
    bool visible = false;
    for (int i = 0; i < 16; i++) {
        if (!(m & (0x8000u >> i)))
            continue;
        int cy = g->y + (i >> 2);
        g->cell[cy][g->x + (i & 3)] = (uint8_t)(g->kind + 1);
        visible |= cy >= F98_BLOCKS_HIDDEN;
    }
    g->revision++;

    int n = 0;
    g->full_rows = 0;
    for (int y = 0; y < F98_BLOCKS_ROWS; y++) {
        int x = 0;
        while (x < F98_BLOCKS_COLS && g->cell[y][x])
            x++;
        if (x == F98_BLOCKS_COLS) {
            g->full_rows |= 1ul << y;
            n++;
        }
    }
    if (n) {
        add_score(g, (uint32_t)points[n] * g->level);
        g->lines = (uint16_t)(g->lines + n);
        g->state = F98_BLOCKS_CLEARING;
        g->clear_ms = 0;
    } else if (!visible) {
        g->state = F98_BLOCKS_OVER;
    } else {
        spawn(g);
    }
}

static void collapse(f98_blocks_t *g)
{
    int to = F98_BLOCKS_ROWS - 1;
    for (int y = F98_BLOCKS_ROWS - 1; y >= 0; y--) {
        if (g->full_rows & (1ul << y))
            continue;
        if (to != y)
            memmove(g->cell[to], g->cell[y], F98_BLOCKS_COLS);
        to--;
    }
    while (to >= 0)
        memset(g->cell[to--], 0, F98_BLOCKS_COLS);
    g->full_rows = 0;
    g->revision++;
    unsigned level = g->lines / 10u + 1u;
    g->level = (uint8_t)(level > 20 ? 20 : level);
}

void f98_blocks_hard_drop(f98_blocks_t *g)
{
    if (g->state != F98_BLOCKS_PLAY)
        return;
    int y = f98_blocks_ghost_y(g);
    add_score(g, (uint32_t)(y - g->y) * 2u);
    g->y = (int8_t)y;
    lock_piece(g);
}

void f98_blocks_tick(f98_blocks_t *g, uint16_t ms)
{
    if (ms > 200)
        ms = 200;
    if (g->state == F98_BLOCKS_CLEARING) {
        g->clear_ms = (int16_t)(g->clear_ms + ms);
        if (g->clear_ms >= F98_BLOCKS_CLEAR_MS) {
            collapse(g);
            spawn(g);
        }
        return;
    }
    if (g->state != F98_BLOCKS_PLAY)
        return;

    int step = f98_blocks_fall_time(g->level);
    if (g->soft && step > 40)
        step = 40;
    if (!grounded(g)) {
        g->fall_ms = (int16_t)(g->fall_ms + ms);
        while (g->fall_ms >= step && !grounded(g)) {
            g->fall_ms = (int16_t)(g->fall_ms - step);
            g->y++;
            g->lock_ms = 0;
            if (g->soft)
                add_score(g, 1);
        }
    }
    if (grounded(g)) {
        g->fall_ms = 0;
        g->lock_ms = (int16_t)(g->lock_ms + ms);
        if (g->lock_ms >= F98_BLOCKS_LOCK_MS)
            lock_piece(g);
    }
}
