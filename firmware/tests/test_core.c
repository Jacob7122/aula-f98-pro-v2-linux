/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Tests of F98 OS on the computer, against the pretend keyboard. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../core/f98_blocks.h"
#include "../core/f98_data.h"
#include "../core/f98_gfx.h"
#include "../core/f98_play.h"
#include "../core/f98_pong.h"
#include "../core/f98_theme.h"
#include "../core/f98_ui.h"
#include "../sim/sim_hal.h"

static int checks, failures;
#define CHECK(x) \
    do { \
        checks++; \
        if (!(x)) { \
            failures++; \
            printf("FAILED %s:%d: %s\n", __FILE__, __LINE__, #x); \
        } \
    } while (0)

static void run(int ms)
{
    for (; ms > 0; ms -= 10)
        sim_tick(10);
}

static void boot(void)
{
    sim_reset();
    f98_os_init();
    run(300);
}

static uint32_t rnd_state = 1;
static uint32_t rnd(void)
{
    rnd_state = rnd_state * 1664525u + 1013904223u;
    return rnd_state >> 8;
}

/* ---- Block game ---------------------------------------------------------- */

static int count_bits(uint16_t m)
{
    int n = 0;
    for (; m; m &= (uint16_t)(m - 1))
        n++;
    return n;
}

static void test_shapes(void)
{
    for (uint8_t k = 0; k < 7; k++) {
        int box = k == 0 ? 4 : 3;
        for (uint8_t r = 0; r < 4; r++) {
            uint16_t m = f98_blocks_shape(k, r), next = f98_blocks_shape(k, (uint8_t)(r + 1));
            CHECK(count_bits(m) == 4);
            if (k == 1) { /* the square does not turn */
                CHECK(m == next);
                continue;
            }
            uint16_t turned = 0;
            for (int y = 0; y < box; y++)
                for (int x = 0; x < box; x++)
                    if (m & (0x8000u >> (y * 4 + x)))
                        turned |= (uint16_t)(0x8000u >> (x * 4 + box - 1 - y));
            CHECK(turned == next);
        }
    }
}

static void test_bag(void)
{
    f98_blocks_t g;
    int gap[7] = {0}, longest = 0;
    f98_blocks_init(&g, 99);
    uint8_t seq[7 * 200];
    for (int i = 0; i < 7 * 200; i++) {
        seq[i] = g.kind;
        memset(g.cell, 0, sizeof g.cell);
        f98_blocks_hard_drop(&g);
    }
    for (int i = 0; i < 200; i++) {
        int seen = 0;
        for (int j = 0; j < 7; j++)
            seen |= 1 << seq[i * 7 + j];
        CHECK(seen == 0x7F);
    }
    for (int i = 0; i < 7 * 200; i++) {
        for (int k = 0; k < 7; k++)
            gap[k] = seq[i] == k ? 0 : gap[k] + 1;
        for (int k = 0; k < 7; k++)
            longest = gap[k] > longest ? gap[k] : longest;
    }
    CHECK(longest <= 12);
    /* Another seed gives another order. */
    f98_blocks_t a, b;
    f98_blocks_init(&a, 1);
    f98_blocks_init(&b, 2);
    int same = 0;
    for (int i = 0; i < 40; i++) {
        same += a.kind == b.kind;
        memset(a.cell, 0, sizeof a.cell);
        memset(b.cell, 0, sizeof b.cell);
        f98_blocks_hard_drop(&a);
        f98_blocks_hard_drop(&b);
    }
    CHECK(same < 30);
}

static void put_piece(f98_blocks_t *g, uint8_t kind, uint8_t rot, int x, int y)
{
    g->kind = kind;
    g->rot = rot;
    g->x = (int8_t)x;
    g->y = (int8_t)y;
    g->state = F98_BLOCKS_PLAY;
}

static void test_moves(void)
{
    f98_blocks_t g;
    f98_blocks_init(&g, 5);
    put_piece(&g, 2, 0, 3, 5);
    int n = 0;
    while (f98_blocks_move(&g, -1))
        n++;
    CHECK(n == 3 && g.x == 0);
    n = 0;
    while (f98_blocks_move(&g, 1))
        n++;
    CHECK(n == 7);

    /* Turning at the wall pushes the piece back into the well. */
    put_piece(&g, 0, 1, -2, 5); /* upright bar in column 0 */
    CHECK(f98_blocks_fits(&g, 0, 1, -2, 5));
    CHECK(f98_blocks_rotate(&g, 1));
    CHECK(g.x == 0 && g.rot == 2);
    put_piece(&g, 0, 1, 7, 5); /* and in column 9 */
    CHECK(f98_blocks_rotate(&g, 1));
    CHECK(g.x == 6);
    put_piece(&g, 2, 1, -1, 5); /* T with its flat side at the wall */
    CHECK(f98_blocks_rotate(&g, 1));
    CHECK(g.x == 0);
    /* Lying bar on the floor stands up. */
    put_piece(&g, 0, 0, 3, F98_BLOCKS_ROWS - 2);
    CHECK(!f98_blocks_fits(&g, 0, 0, 3, g.y + 1));
    CHECK(f98_blocks_rotate(&g, 1));
    CHECK(f98_blocks_fits(&g, g.kind, g.rot, g.x, g.y));

    /* In a one-wide shaft nothing can turn, and nothing changes. */
    memset(g.cell, 1, sizeof g.cell);
    for (int y = 0; y < F98_BLOCKS_ROWS; y++)
        g.cell[y][4] = 0;
    put_piece(&g, 0, 1, 2, 8);
    CHECK(f98_blocks_fits(&g, 0, 1, 2, 8));
    CHECK(!f98_blocks_rotate(&g, 1) && !f98_blocks_rotate(&g, -1));
    CHECK(g.x == 2 && g.y == 8 && g.rot == 1);
    CHECK(!f98_blocks_move(&g, 1) && !f98_blocks_move(&g, -1));

    /* Four turns bring every piece back. */
    for (uint8_t k = 0; k < 7; k++) {
        f98_blocks_init(&g, 5);
        put_piece(&g, k, 0, 3, 8);
        for (int i = 0; i < 4; i++)
            CHECK(f98_blocks_rotate(&g, 1));
        CHECK(g.x == 3 && g.y == 8 && g.rot == 0);
        CHECK(f98_blocks_rotate(&g, -1) && f98_blocks_rotate(&g, 1));
        CHECK(g.x == 3 && g.y == 8 && g.rot == 0);
    }
}

static void test_clear(void)
{
    static const int points[5] = {0, 100, 300, 500, 800};
    const int bottom = F98_BLOCKS_ROWS - 1;
    for (int n = 1; n <= 4; n++) {
        for (int level = 1; level <= 3; level += 2) {
            f98_blocks_t g;
            f98_blocks_init(&g, 7);
            g.level = (uint8_t)level;
            g.lines = (uint16_t)((level - 1) * 10);
            /* n rows complete but for column 0, and a marker above. */
            for (int y = bottom - n + 1; y <= bottom; y++)
                for (int x = 1; x < 10; x++)
                    g.cell[y][x] = 3;
            for (int y = bottom - 3; y <= bottom - n; y++)
                g.cell[y][9] = 5;
            g.cell[bottom - 4][5] = 6;
            put_piece(&g, 0, 1, -2, bottom - 3); /* upright bar at the bottom */
            uint32_t before = g.score;
            f98_blocks_hard_drop(&g);
            CHECK(g.score - before == (uint32_t)(points[n] * level));
            CHECK(g.state == F98_BLOCKS_CLEARING);
            CHECK(!f98_blocks_move(&g, 1) && !f98_blocks_rotate(&g, 1));
            for (int t = 0; t <= F98_BLOCKS_CLEAR_MS; t += 20)
                f98_blocks_tick(&g, 20);
            CHECK(g.state == F98_BLOCKS_PLAY);
            CHECK(g.lines == (level - 1) * 10 + n);
            CHECK(g.cell[bottom - 4 + n][5] == 6);
            int left = 0;
            for (int y = 0; y < F98_BLOCKS_ROWS; y++)
                for (int x = 0; x < 10; x++)
                    left += g.cell[y][x] != 0;
            CHECK(left == 1 + 2 * (4 - n)); /* marker, plus bar and column 9 leftovers */
        }
    }
}

static void test_drop_and_level(void)
{
    f98_blocks_t g;
    f98_blocks_init(&g, 3);
    int d = f98_blocks_ghost_y(&g) - g.y;
    f98_blocks_hard_drop(&g);
    CHECK(d > 15 && g.score == (uint32_t)(2 * d));

    f98_blocks_init(&g, 3);
    int y = g.y;
    f98_blocks_tick(&g, 200);
    CHECK(g.y == y);
    for (int i = 0; i < 4; i++)
        f98_blocks_tick(&g, 200);
    CHECK(g.y == y + 1 && g.score == 0);
    g.soft = true;
    f98_blocks_tick(&g, 200);
    CHECK(g.y > y + 3 && g.score == (uint32_t)(g.y - y - 1));

    /* A landed piece stays movable for a while, but not for ever. */
    f98_blocks_init(&g, 3);
    g.y = (int8_t)f98_blocks_ghost_y(&g);
    uint16_t rev = g.revision;
    int waited = 0;
    while (g.revision == rev && waited < 60000) {
        f98_blocks_tick(&g, 10);
        if (waited % 100 == 0 && !f98_blocks_move(&g, 1))
            while (f98_blocks_move(&g, -1)) {
            }
        waited += 10;
    }
    CHECK(waited > F98_BLOCKS_LOCK_MS && waited < 8000);

    for (int l = 1; l < 20; l++)
        CHECK(f98_blocks_fall_time((uint8_t)(l + 1)) < f98_blocks_fall_time((uint8_t)l));

    f98_blocks_init(&g, 3); /* ten lines raise the level */
    g.lines = 9;
    for (int x = 1; x < 10; x++)
        g.cell[F98_BLOCKS_ROWS - 1][x] = 1;
    put_piece(&g, 0, 1, -2, 10);
    f98_blocks_hard_drop(&g);
    f98_blocks_tick(&g, 200);
    f98_blocks_tick(&g, 200);
    CHECK(g.level == 2);

    g.score = F98_BLOCKS_MAX_SCORE - 1;
    f98_blocks_hard_drop(&g);
    CHECK(g.score == F98_BLOCKS_MAX_SCORE);

    f98_blocks_init(&g, 3); /* piling up ends the game */
    int n = 0;
    while (g.state != F98_BLOCKS_OVER && n++ < 60)
        f98_blocks_hard_drop(&g);
    CHECK(n > 5 && n < 30);
}

static void test_blocks_random(void)
{
    f98_blocks_t g;
    f98_blocks_init(&g, 11);
    for (int i = 0; i < 200000; i++) {
        switch (rnd() % 12) {
        case 0: f98_blocks_hard_drop(&g); break;
        case 1:
        case 2: f98_blocks_rotate(&g, rnd() % 2 ? 1 : -1); break;
        case 3:
        case 4:
        case 5: f98_blocks_move(&g, rnd() % 2 ? 1 : -1); break;
        case 6: g.soft = !g.soft; break;
        default: f98_blocks_tick(&g, (uint16_t)(rnd() % 60)); break;
        }
        if (g.state == F98_BLOCKS_PLAY && !f98_blocks_fits(&g, g.kind, g.rot, g.x, g.y)) {
            CHECK(!"piece overlaps the stack");
            return;
        }
        if (g.state == F98_BLOCKS_OVER)
            f98_blocks_init(&g, rnd());
    }
    CHECK(true);
}

/* ---- Paddle game ----------------------------------------------------------- */

static void test_pong_rules(void)
{
    f98_pong_t g;
    f98_pong_init(&g, F98_PONG_TWO, F98_W, 110, 6, 42);
    int waited = 0;
    while (g.state == F98_PONG_SERVE && waited < 5000) {
        f98_pong_tick(&g, 16);
        waited += 16;
    }
    CHECK(waited >= F98_PONG_SERVE_MS - 16 && waited < F98_PONG_SERVE_MS + 40);

    /* Where the ball meets the paddle decides the angle. */
    int32_t last = -1000000;
    for (int off = -5; off <= 19; off += 4) {
        f98_pong_init(&g, F98_PONG_TWO, F98_W, 110, 6, 42);
        g.state = F98_PONG_PLAY;
        g.paddle[1] = 40 * 256;
        g.y = (40 + off) * 256;
        g.x = (F98_W - g.pad_x - g.pad_w - 6 - 1) * 256;
        g.vx = 512;
        g.vy = 0;
        f98_pong_step(&g);
        if (off < -4) { /* touches with one pixel only */
            CHECK(g.vx < 0 && g.vy < 0);
        }
        CHECK(g.vx < 0);
        CHECK(g.vy > last - 60);
        last = g.vy;
        double speed = sqrt((double)g.vx * g.vx + (double)g.vy * g.vy);
        CHECK(fabs(speed - g.speed) < g.speed * 0.03 + 3);
        CHECK(abs(g.vx) > abs(g.vy) / 2);
    }
    CHECK(last > 100);

    /* Up to the limit, then it is over. */
    f98_pong_init(&g, F98_PONG_TWO, F98_W, 110, 6, 42);
    for (int i = 0; i < 100000 && g.state != F98_PONG_OVER; i++) {
        g.paddle[0] = g.y > 55 * 256 ? 0 : 88 * 256; /* left always dodges */
        g.paddle[1] = g.y - 8 * 256;
        g.push[0] = 0;
        f98_pong_step(&g);
    }
    CHECK(g.state == F98_PONG_OVER && g.score[1] == F98_PONG_GOAL && g.score[0] < F98_PONG_GOAL);
    f98_pong_t copy = g;
    f98_pong_tick(&g, 100);
    CHECK(g.score[1] == copy.score[1] && g.x == copy.x);

    f98_pong_init(&g, F98_PONG_TWO, F98_W, 110, 6, 42);
    int32_t was = g.paddle[0];
    f98_pong_nudge(&g, 0, 1);
    for (int i = 0; i < 20; i++)
        f98_pong_step(&g);
    CHECK(g.paddle[0] - was == 110 * 256 / 10 && g.paddle[1] == was);
    f98_pong_nudge(&g, 0, 100);
    g.dir[1] = -1;
    for (int i = 0; i < 200; i++)
        f98_pong_step(&g);
    CHECK(g.paddle[0] == (110 - g.pad_h) * 256 && g.paddle[1] == 0);
}

/* However fast it is, the ball must not get past a paddle in its way. */
static void test_pong_fast(void)
{
    int bad = 0;
    for (int i = 0; i < 20000; i++) {
        f98_pong_t g;
        int right = i & 1;
        f98_pong_init(&g, F98_PONG_TWO, F98_W, 110, right ? 4 : 6, rnd());
        g.state = F98_PONG_PLAY;
        g.pad_h = 110; /* covers the whole side */
        g.paddle[0] = g.paddle[1] = 0;
        int32_t v = 256 + (int32_t)(rnd() % (200 * 256));
        g.vx = right ? v : -v;
        g.vy = (int32_t)(rnd() % (120 * 256)) - 60 * 256;
        g.x = (int32_t)(F98_W / 2) * 256;
        g.y = (int32_t)(rnd() % (100 * 256));
        for (int k = 0; k < 400 && (g.vx > 0) == right; k++)
            f98_pong_step(&g);
        bad += (g.vx > 0) == right || g.score[0] || g.score[1];
    }
    CHECK(bad == 0);

    /* The same for a paddle of normal size, aimed at exactly. */
    bad = 0;
    for (int i = 0; i < 20000; i++) {
        f98_pong_t g;
        f98_pong_init(&g, F98_PONG_TWO, F98_W, 110, 6, rnd());
        g.state = F98_PONG_PLAY;
        g.vx = 256 + (int32_t)(rnd() % (300 * 256));
        g.vy = 0;
        g.y = (int32_t)(rnd() % (104 * 256));
        g.x = 20 * 256;
        g.paddle[1] = g.y - (int32_t)(rnd() % (uint32_t)((g.pad_h - 1) * 256));
        if (g.paddle[1] < 0)
            g.paddle[1] = 0;
        if (g.paddle[1] > (110 - g.pad_h) * 256)
            g.paddle[1] = (110 - g.pad_h) * 256;
        for (int k = 0; k < 400 && g.vx > 0; k++)
            f98_pong_step(&g);
        bad += g.vx > 0 || g.score[0];
    }
    CHECK(bad == 0);
}

/* A decent but imperfect player: Easy is easy, Normal is a fair match, and
 * Hard is won about 4 to 8 times out of 40. Ten times 40 games, so that the
 * result does not hang on luck. */
static void test_pong_levels(void)
{
    int won[3] = {0};
    rnd_state = 2026;
    for (int mode = 0; mode < 3; mode++) {
        for (int game = 0; game < 400; game++) {
            f98_pong_t g;
            f98_pong_init(&g, (uint8_t)mode, F98_W, 110, F98_S == 2 ? 6 : 4, rnd());
            int aim = 0;
            for (long i = 0; i < 400000 && g.state != F98_PONG_OVER; i++) {
                /* Follows the ball by keys, late and not quite exactly. */
                if (i % 40 == 0)
                    aim = (int)(rnd() % 21) - 10;
                int32_t d = g.y / 256 + g.ball / 2 + aim - (g.paddle[1] / 256 + g.pad_h / 2);
                g.dir[1] = (int8_t)(g.vx > 0 && g.x > g.w * 100 ? (d > 2) - (d < -2) : 0);
                f98_pong_step(&g);
            }
            CHECK(g.state == F98_PONG_OVER);
            won[mode] += g.score[1] > g.score[0];
        }
    }
    printf("   player wins of 400: easy %d, normal %d, hard %d\n", won[0], won[1],
           won[2]);
    CHECK(won[2] >= 40 && won[2] <= 80);
    CHECK(won[1] >= 200 && won[1] <= 340);
    CHECK(won[0] >= 360);
}

/* ---- Brick game ------------------------------------------------------------------- */

#define FIELD (F98_H - 12 * F98_S)

static int bricks_left(const f98_breakout_t *g)
{
    int n = 0;
    for (int i = 0; i < F98_BREAKOUT_ROWS; i++)
        n += count_bits(g->bricks[i]);
    return n;
}

static void test_breakout_rules(void)
{
    f98_breakout_t g;
    f98_breakout_init(&g, F98_W, FIELD, F98_S == 2 ? 6 : 4, 7);
    CHECK(g.state == F98_BREAKOUT_SERVE && g.lives == 3 && g.level == 1 && bricks_left(&g) == 40);
    CHECK(g.brick_x >= 0 && g.brick_x + 10 * g.brick_w - 1 <= F98_W);
    CHECK(g.brick_y + F98_BREAKOUT_ROWS * g.brick_h < g.pad_y - 2 * g.ball);

    /* The ball waits on the paddle and goes with it; the paddle stops at the sides. */
    int32_t x = g.x, paddle = g.paddle;
    f98_breakout_tick(&g, 100);
    CHECK(g.x == x && g.state == F98_BREAKOUT_SERVE);
    f98_breakout_nudge(&g, 1);
    f98_breakout_tick(&g, 100);
    CHECK(g.paddle > paddle && g.x - x == g.paddle - paddle);
    f98_breakout_nudge(&g, 100);
    for (int i = 0; i < 100; i++)
        f98_breakout_step(&g);
    CHECK(g.paddle == (g.w - g.pad_w) * 256);
    f98_breakout_nudge(&g, -1); /* turns round at once */
    f98_breakout_step(&g);
    CHECK(g.paddle < (g.w - g.pad_w) * 256);
    g.dir = -1;
    for (int i = 0; i < 100; i++)
        f98_breakout_step(&g);
    CHECK(g.paddle == 0);
    g.dir = 0;

    /* Three lost balls end the game. */
    for (int life = 3; life > 0; life--) {
        CHECK(g.lives == life && g.state == F98_BREAKOUT_SERVE);
        f98_breakout_launch(&g);
        CHECK(g.state == F98_BREAKOUT_PLAY && g.vy < 0);
        g.y = (g.pad_y + g.pad_h) * 256;
        g.vy = 256;
        for (int i = 0; i < 100 && g.state == F98_BREAKOUT_PLAY; i++)
            f98_breakout_step(&g);
    }
    CHECK(g.state == F98_BREAKOUT_OVER && g.lives == 0);
    f98_breakout_launch(&g);
    CHECK(g.state == F98_BREAKOUT_OVER);

    /* A brick gives points once and sends the ball back; the last one opens
     * the next wall. */
    f98_breakout_init(&g, F98_W, FIELD, F98_S == 2 ? 6 : 4, 7);
    memset(g.bricks, 0, sizeof g.bricks);
    g.bricks[3] = 1 << 5;
    g.bricks[0] = 1;
    f98_breakout_launch(&g);
    g.vx = 0;
    g.x = (g.brick_x + 5 * g.brick_w + 3) * 256;
    for (int i = 0; i < 1000 && g.vy < 0; i++)
        f98_breakout_step(&g);
    CHECK(g.score == 30 && bricks_left(&g) == 1 && g.level == 1);
    g.x = (g.brick_x + 3) * 256;
    g.y = (g.brick_y + 3 * g.brick_h) * 256;
    g.vy = -256;
    for (int i = 0; i < 1000 && g.level == 1; i++)
        f98_breakout_step(&g);
    CHECK(g.score == 90 && g.level == 2 && g.state == F98_BREAKOUT_SERVE && bricks_left(&g) == 30);
}

/* A player with the knob only, who aims with an error: every wall can be
 * cleared, the ball never leaves the field, and no game goes on without end. */
static void test_breakout_play(void)
{
    int bad = 0, over = 0, levels = 0;
    long longest = 0;
    rnd_state = 2026;
    for (int game = 0; game < 200; game++) {
        f98_breakout_t g;
        long quiet = 0;
        int aim = 0, left = 0, rows = 0;
        f98_breakout_init(&g, F98_W, FIELD, F98_S == 2 ? 6 : 4, rnd());
        g.level = (uint8_t)(game % 30 + 1);
        for (long i = 0; i < 300000 && g.state != F98_BREAKOUT_OVER; i++) {
            if (g.state == F98_BREAKOUT_SERVE)
                f98_breakout_launch(&g);
            if (i % 6 == 0) {
                if (g.vy < 0)
                    aim = (int)(rnd() % (uint32_t)g.pad_w) - g.pad_w / 2;
                int32_t d = g.x / 256 + aim - g.paddle / 256 - g.pad_w / 2;
                if (!g.push && (d > F98_W / 28 || d < -F98_W / 28))
                    f98_breakout_nudge(&g, d > 0 ? 1 : -1);
            }
            f98_breakout_step(&g);
            bad += g.x < 0 || g.x > (g.w - g.ball) * 256 || g.y < 0;
            bad += g.speed > g.brick_h * 256 * 2;
            quiet = bricks_left(&g) == left && g.lives == rows ? quiet + 1 : 0;
            left = bricks_left(&g);
            rows = g.lives;
            if (quiet > longest)
                longest = quiet;
        }
        over += g.state == F98_BREAKOUT_OVER;
        levels += g.level - (game % 30 + 1);
    }
    printf("   200 games: %d over, %d walls cleared, at most %ld s without a hit\n", over, levels,
           longest * F98_BREAKOUT_STEP_MS / 1000);
    CHECK(bad == 0);
    CHECK(levels > (F98_S == 2 ? 100 : 30)); /* a coarse player on the small screen */
    CHECK(longest * F98_BREAKOUT_STEP_MS < 180000);
}

/* ---- Maze ------------------------------------------------------------------------ */

/* Steps from every block to the exit; -1 = no way. */
static int maze_ways(const f98_maze_t *g, int way[F98_MAZE_BLOCKS][F98_MAZE_BLOCKS])
{
    uint16_t queue[F98_MAZE_BLOCKS * F98_MAZE_BLOCKS];
    int head = 0, tail = 0;
    memset(way, -1, sizeof(int) * F98_MAZE_BLOCKS * F98_MAZE_BLOCKS);
    way[g->exit_y][g->exit_x] = 0;
    queue[tail++] = (uint16_t)(g->exit_y * F98_MAZE_BLOCKS + g->exit_x);
    while (head < tail) {
        int x = queue[head] % F98_MAZE_BLOCKS, y = queue[head] / F98_MAZE_BLOCKS;
        head++;
        for (int d = 0; d < 4; d++) {
            int nx = x + (d == 0) - (d == 2), ny = y + (d == 1) - (d == 3);
            if (f98_maze_wall(g, nx, ny) || way[ny][nx] >= 0)
                continue;
            way[ny][nx] = way[y][x] + 1;
            queue[tail++] = (uint16_t)(ny * F98_MAZE_BLOCKS + nx);
        }
    }
    return tail;
}

static bool in_wall(const f98_maze_t *g) { return f98_maze_wall(g, g->x >> 8, g->y >> 8); }

static void test_maze(void)
{
    static int way[F98_MAZE_BLOCKS][F98_MAZE_BLOCKS];
    int bad = 0, stuck = 0;
    for (int n = 0; n < 600; n++) {
        f98_maze_t g;
        int level = n % 12;
        f98_maze_init(&g, level, rnd());
        int cols = level < 4 ? 4 + level : 8, rows = level < 5 ? 3 + level : 8;
        bad += g.cols != cols || g.rows != rows;
        /* One way between any two rooms: rooms plus openings, all reached. */
        bad += maze_ways(&g, way) != 2 * cols * rows - 1;
        bad += way[1][1] < 2 || in_wall(&g);

        /* Walk to the exit with turns and pushes only. */
        for (int k = 0; k < 2000 && !g.done; k++) {
            int x = g.x >> 8, y = g.y >> 8, d = 0;
            while (f98_maze_wall(&g, x + (d == 0) - (d == 2), y + (d == 1) - (d == 3)) ||
                   way[y + (d == 1) - (d == 3)][x + (d == 0) - (d == 2)] > way[y][x])
                d++;
            int t = (d - g.heading) & 3;
            if (t)
                f98_maze_turn(&g, t == 3 ? -1 : 1);
            else
                f98_maze_walk(&g);
            do {
                f98_maze_tick(&g, 8);
                bad += in_wall(&g);
            } while (!g.done && (g.left || g.turns || g.go || g.angle != g.heading * F98_MAZE_QUARTER));
        }
        stuck += !g.done || g.x >> 8 != g.exit_x || g.y >> 8 != g.exit_y;
    }
    CHECK(bad == 0);
    CHECK(stuck == 0);

    /* Any input at any time: never into a wall, and always in line. */
    bad = 0;
    for (int n = 0; n < 100; n++) {
        f98_maze_t g;
        f98_maze_init(&g, n % 8, rnd());
        for (int i = 0; i < 4000 && !g.done; i++) {
            if (rnd() % 8 == 0)
                f98_maze_turn(&g, (int)(rnd() % 5) - 2);
            if (rnd() % 8 == 0)
                f98_maze_walk(&g);
            f98_maze_tick(&g, (uint16_t)(rnd() % 40));
            bad += in_wall(&g) || g.angle > 127 || ((g.x & 511) != 384 && (g.y & 511) != 384);
        }
    }
    CHECK(bad == 0);
}

/* ---- Menu, settings ----------------------------------------------------------- */

static void open_item(int i)
{
    while (f98_os_is_open()) {
        sim_tap(F98_IN_ESC);
        run(200);
    }
    sim_tap(F98_IN_KNOB_LONG);
    run(200);
    for (int k = 0; k < i; k++)
        sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    run(200);
}

static void test_menu(void)
{
    boot();
    /* At home the keyboard keeps its keys and its knob. */
    for (int i = 0; i < F98_IN_COUNT; i++)
        if (i != F98_IN_KNOB_LONG)
            CHECK(!f98_os_event((f98_input_t)i, true) && !f98_os_event((f98_input_t)i, false));
    CHECK(!sim.capture && f98_os_screen() == F98_SCR_HOME);
    CHECK(f98_os_event(F98_IN_KNOB_LONG, true));
    CHECK(sim.capture && f98_os_screen() == F98_SCR_MENU);

    /* The list wraps around and Exit is just before the first line. */
    CHECK(f98_os_selected() == 0);
    sim_tap(F98_IN_KNOB_LEFT);
    CHECK(f98_os_selected() == 14);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_os_screen() == F98_SCR_HOME && !sim.capture);

    /* Holding a key repeats it. */
    run(200);
    sim_tap(F98_IN_KNOB_LONG);
    run(200);
    f98_os_event(F98_IN_DOWN, true);
    CHECK(f98_os_selected() == 1);
    run(1000);
    CHECK(f98_os_selected() > 4);
    f98_os_event(F98_IN_DOWN, false);
    int at = f98_os_selected();
    run(1000);
    CHECK(f98_os_selected() == at);

    /* Choosing a value: seen at once, kept on press, undone on hold. */
    open_item(0);
    CHECK(f98_os_screen() == F98_SCR_EDIT);
    uint8_t old = f98_os_setting(F98_SET_EFFECT);
    sim_tap(F98_IN_KNOB_RIGHT);
    CHECK(sim.set[F98_SET_EFFECT] == old + 1);
    sim_tap(F98_IN_KNOB_LONG);
    CHECK(sim.set[F98_SET_EFFECT] == old && f98_os_screen() == F98_SCR_MENU);
    unsigned saves = sim.saves;
    open_item(0);
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_os_setting(F98_SET_EFFECT) == old + 1);
    run(3000);
    CHECK(sim.saves == saves + 1);

    /* A slider stops at its ends. */
    open_item(2);
    for (int i = 0; i < 20; i++)
        sim_tap(F98_IN_KNOB_RIGHT);
    CHECK(sim.set[F98_SET_BRIGHTNESS] == 5);
    for (int i = 0; i < 20; i++)
        sim_tap(F98_IN_LEFT);
    CHECK(sim.set[F98_SET_BRIGHTNESS] == 0);
    sim_tap(F98_IN_ESC);

    /* Settings an effect ignores cannot be opened. */
    sim.set[F98_SET_EFFECT] = 0;
    run(200);
    CHECK(f98_os_setting(F98_SET_EFFECT) == 0); /* changed by an Fn shortcut */
    open_item(1);
    CHECK(f98_os_screen() == F98_SCR_MENU);

    /* The menu closes by itself, and an unfinished change is undone. */
    open_item(5);
    CHECK(f98_os_screen() == F98_SCR_EDIT);
    sim_tap(F98_IN_KNOB_RIGHT);
    CHECK(sim.set[F98_SET_THEME] == 1);
    run(31000);
    CHECK(f98_os_screen() == F98_SCR_HOME && sim.set[F98_SET_THEME] == 0 && !sim.capture);

    /* A paused game waits for the player. */
    open_item(11);
    CHECK(f98_os_screen() == F98_SCR_GAMES);
    sim_tap(F98_IN_ENTER);
    CHECK(f98_os_screen() == F98_SCR_PLAY);
    run(200);
    sim_tap(F98_IN_ESC);
    CHECK(!f98_play_active());
    int y = f98_play_blocks()->y;
    run(60000);
    CHECK(f98_os_screen() == F98_SCR_PLAY && f98_play_blocks()->y == y);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_play_active());
    run(2000);
    CHECK(f98_play_blocks()->y > y);
    sim_tap(F98_IN_ESC);
    sim_tap(F98_IN_KNOB_LEFT); /* Quit */
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_os_screen() == F98_SCR_GAMES);
}

/* A paused game gives the keys back after a while, and the knob takes them again. */
static void test_forgotten_game(void)
{
    boot();
    open_item(11);
    sim_tap(F98_IN_ENTER);
    run(200);
    sim_tap(F98_IN_ESC); /* pause */
    run(20000);
    CHECK(sim.capture);
    run(11000);
    CHECK(!sim.capture && f98_os_screen() == F98_SCR_PLAY);
    sim_tap(F98_IN_KNOB_RIGHT);
    CHECK(sim.capture);
    sim_tap(F98_IN_KNOB_LEFT);
    sim_tap(F98_IN_KNOB_PRESS); /* resume */
    CHECK(f98_play_active() && sim.capture);
}

/* As a keyboard runs it: one strip per call, with input and time in between. */
static void check_drawn(void)
{
    static uint16_t drawn[F98_W * F98_H];
    memcpy(drawn, sim.fb, sizeof drawn);
    f98_os_repaint();
    CHECK(!memcmp(drawn, sim.fb, sizeof drawn));
}

static void test_strips(void)
{
    boot();
    for (int n = 0; n < 6000; n++) {
        if (rnd() % 5 == 0) {
            f98_input_t in = (f98_input_t)(rnd() % F98_IN_COUNT);
            f98_os_event(in, true);
            if (rnd() % 2)
                f98_os_event(in, false);
        }
        sim.ms += rnd() % 12;
        unsigned long before = sim.pushes;
        f98_os_tick();
        CHECK(sim.pushes - before <= (f98_os_screen() == F98_SCR_PLAY && f98_play_pairs() ? F98_GFX_PAIRS : 1));
        if (n % 100 == 99) {
            while (f98_os_moving()) {
                sim.ms += 5;
                f98_os_tick();
            }
            int calls = 0; /* time stands still, so the drawing must end */
            for (; f98_os_busy() && calls < 500; calls++)
                f98_os_tick();
            CHECK(calls < 500);
            if (!sim.slot)
                check_drawn();
        }
    }
    /* A small area that changes all the time does not hold up the whole screen. */
    boot();
    memset(sim.fb, 0x55, sizeof sim.fb);
    f98_gfx_dirty_all();
    for (int i = 0; i < 2 * F98_H / F98_STRIP_ROWS + 4; i++) {
        f98_gfx_dirty(0, 0, 40, 8);
        f98_os_tick();
    }
    check_drawn();
}

static void test_picture(void)
{
    boot();
    open_item(8);
    CHECK(f98_os_screen() == F98_SCR_EDIT);
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    sim_tap(F98_IN_ESC);
    CHECK(f98_os_screen() == F98_SCR_HOME && sim.slot == 1);
    run(2000); /* any drawing now would count as a fault */
    CHECK(sim.faults == 0);
    sim_tap(F98_IN_KNOB_LONG);
    CHECK(sim.slot == 0);
    run(200);
    open_item(8); /* slot 3 is empty: the clock comes back */
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    sim_tap(F98_IN_ESC);
    run(300);
    CHECK(f98_os_screen() == F98_SCR_HOME && sim.slot == 0 && sim.faults == 0);
}

static void test_settings(void)
{
    uint8_t d[F98_SAVE_SIZE], a[F98_SET_COUNT], b[F98_SET_COUNT];
    uint32_t best = 0;
    boot();
    for (int n = 0; n < 500; n++) {
        for (int i = 0; i < F98_SET_COUNT; i++)
            a[i] = (uint8_t)(rnd() % f98_value_count((f98_setting_t)i));
        uint32_t score = rnd() % 1000000;
        f98_os_pack(d, a, score);
        memset(b, 0xEE, sizeof b);
        CHECK(f98_os_unpack(d, b, &best) && best == score && !memcmp(a, b, sizeof a));
        d[rnd() % F98_SAVE_SIZE] ^= (uint8_t)(1u << (rnd() % 8));
        CHECK(!f98_os_unpack(d, b, &best));
    }
    /* A block from an older version with fewer settings. */
    for (int n = 1; n < F98_SET_COUNT; n++) {
        for (int i = 0; i < F98_SET_COUNT; i++)
            a[i] = (uint8_t)(rnd() % f98_value_count((f98_setting_t)i));
        memset(d, 0xEE, sizeof d);
        d[0] = 'F', d[1] = '9', d[2] = 1, d[3] = (uint8_t)n;
        memcpy(d + 4, a, (size_t)n);
        memcpy(d + 4 + n, "\x39\x30\0\0", 4); /* 12345 */
        uint8_t s1 = 0xF9, s2 = 0x80;
        for (int i = 0; i < 8 + n; i++)
            s1 = (uint8_t)(s1 + d[i]), s2 = (uint8_t)(s2 + s1);
        d[8 + n] = s1, d[9 + n] = s2;
        memset(b, 0xEE, sizeof b);
        CHECK(f98_os_unpack(d, b, &best) && best == 12345 && !memcmp(a, b, (size_t)n));
        for (int i = n; i < F98_SET_COUNT; i++)
            CHECK(b[i] == 0xEE);
    }
    /* Values that no longer exist are ignored. */
    memset(a, 200, sizeof a);
    memset(b, 0, sizeof b);
    f98_os_pack(d, a, 0);
    CHECK(f98_os_unpack(d, b, &best) && b[0] == 0 && b[F98_SET_THEME] == 0);
    memset(a, 0, sizeof a); /* two-player Pong, where this build leaves it out */
    a[F98_SET_PONG_LEVEL] = F98_PONG_TWO;
    b[F98_SET_PONG_LEVEL] = F98_PONG_NORMAL;
    f98_os_pack(d, a, 0);
    CHECK(f98_os_unpack(d, b, &best) &&
          b[F98_SET_PONG_LEVEL] == (F98_PONG_MODES > F98_PONG_TWO ? F98_PONG_TWO : F98_PONG_NORMAL));
    memset(d, 0, sizeof d);
    CHECK(!f98_os_unpack(d, b, &best));
    memset(d, 0xFF, sizeof d);
    CHECK(!f98_os_unpack(d, b, &best));

    /* Change, power off, power on. */
    boot();
    open_item(5);
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    sim_tap(F98_IN_KNOB_LONG);
    CHECK(sim.has_save);
    memset(sim.set, 0, sizeof sim.set);
    f98_os_init();
    CHECK(f98_os_setting(F98_SET_THEME) == 2 && sim.set[F98_SET_THEME] == 2);
    CHECK(f98_th == &f98_themes[2]);

    /* A best score is kept too. */
    run(200);
    open_item(11);
    sim_tap(F98_IN_ENTER);
    run(200);

    /* Holding the knob drops the piece at once and does not pause; Esc does. */
    {
        f98_blocks_t *g = f98_play_blocks();
        int way = f98_blocks_ghost_y(g) - g->y;
        uint32_t score = g->score;
        uint16_t revision = g->revision;
        CHECK(way > 10);
        sim_tap(F98_IN_KNOB_LONG);
        CHECK(f98_play_active() && g->revision != revision);
        CHECK(g->score == score + 2u * (uint32_t)way);
        CHECK(g->y < 3); /* the next piece is at the top */
        sim_tap(F98_IN_ESC);
        CHECK(!f98_play_active());
        sim_tap(F98_IN_KNOB_LONG); /* while paused it carries on, without a drop */
        CHECK(f98_play_active() && g->score == score + 2u * (uint32_t)way);
    }
    f98_play_blocks()->score = 4321;
    for (int i = 0; i < 40 && f98_play_active(); i++)
        sim_tap(F98_IN_SPACE);
    CHECK(!f98_play_active());
    run(3000);
    CHECK(f98_os_unpack(sim.save, b, &best) && best >= 4321);

    /* Factory reset asks first; Cancel is the first choice. */
    sim_tap(F98_IN_ESC);
    run(200);
    open_item(13);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(sim.resets == 0 && f98_os_setting(F98_SET_THEME) == 2);
    sim_tap(F98_IN_KNOB_PRESS);
    sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(sim.resets == 1 && f98_os_setting(F98_SET_THEME) == 0);
    CHECK(f98_os_unpack(sim.save, b, &best) && best == 0 && b[F98_SET_THEME] == 0);
}

/* ---- Drawing ---------------------------------------------------------------------- */

static uint16_t before[F98_W * F98_H];

/* What small updates left on the screen must equal a full redraw. */
static bool drawn_right(const char *when)
{
    if (sim.slot || f98_os_moving())
        return true;
    memcpy(before, sim.fb, sizeof before);
    f98_os_repaint();
    for (int i = 0; i < F98_W * F98_H; i++) {
        if (before[i] != sim.fb[i]) {
            printf("   stale pixel at %d,%d, screen %d, %s\n", i % F98_W, i / F98_W,
                   f98_os_screen(), when);
            return false;
        }
    }
    return true;
}

static double luminance(uint16_t c)
{
    double v[3] = {(c >> 11) / 31.0, ((c >> 5) & 63) / 63.0, (c & 31) / 31.0};
    for (int i = 0; i < 3; i++)
        v[i] = v[i] <= 0.04045 ? v[i] / 12.92 : pow((v[i] + 0.055) / 1.055, 2.4);
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}

static double contrast(uint16_t a, uint16_t b)
{
    double x = luminance(a), y = luminance(b);
    return x > y ? (x + 0.05) / (y + 0.05) : (y + 0.05) / (x + 0.05);
}

static void need(const char *theme, const char *what, uint16_t a, uint16_t b, double min)
{
    double c = contrast(a, b);
    checks++;
    if (c < min) {
        failures++;
        printf("FAILED contrast in %s: %s is %.2f, needs %.1f\n", theme, what, c, min);
    }
}

static void test_themes(void)
{
    CHECK(f98_theme_count >= 8);
    for (int i = 0; i < f98_theme_count; i++) {
        const f98_theme_t *t = &f98_themes[i];
        const uint16_t bg[3] = {t->bg_top, t->bg_bottom, t->panel};
        for (int k = 0; k < 3; k++) {
            need(t->name, "text", t->text, bg[k], 4.5);
            need(t->name, "dim", t->dim, bg[k], 3.0);
            need(t->name, "accent", t->accent, bg[k], 3.0);
            need(t->name, "clock", t->clock_top, bg[k], 3.0);
            need(t->name, "clock", t->clock_bottom, bg[k], 3.0);
        }
        need(t->name, "selection", t->sel_text, t->sel_bg, 4.5);
        for (int k = 0; k < 7; k++)
            need(t->name, "piece", t->pieces[k], t->panel, 2.0);
        for (int k = 0; k < i; k++) { /* more than another accent colour */
            const f98_theme_t *o = &f98_themes[k];
            int differ = (t->font != o->font || t->title_font != o->title_font) +
                         (t->background != o->background) + (t->frame != o->frame) +
                         (t->select != o->select) + (t->clock != o->clock) + (t->cell != o->cell);
            CHECK(differ >= 3);
        }
    }
}

/* No text may be cut off, in any theme, on any screen. */
static void test_text_fits(void)
{
    for (int th = 0; th < f98_theme_count; th++) {
        boot();
        sim.set[F98_SET_THEME] = (uint8_t)th;
        sim.status.battery = 100;
        sim.status.day = 28;
        run(200);
        f98_gfx_truncated = 0;
        for (int half = 0; half < 2; half++) {
            sim.set[F98_SET_CLOCK] = (uint8_t)half;
            for (int fx = 0; fx < f98_effect_count; fx++) {
                sim.set[F98_SET_EFFECT] = (uint8_t)fx;
                run(100);
                f98_os_repaint();
            }
        }
        CHECK(f98_gfx_truncated == 0);
        for (int item = 0; item < 14; item++) {
            open_item(item);
            int n = f98_os_screen() == F98_SCR_EDIT ? 21 : 1;
            for (int k = 0; k < n; k++) {
                sim_tap(F98_IN_KNOB_RIGHT);
                run(30);
            }
            if (f98_gfx_truncated)
                printf("   text cut off: theme %s, menu line %d\n", f98_themes[th].name, item);
            CHECK(f98_gfx_truncated == 0);
            f98_gfx_truncated = 0;
        }
        open_item(11); /* games, with the widest numbers and all boxes */
        sim_tap(F98_IN_ENTER);
        run(200);
        f98_play_blocks()->score = F98_BLOCKS_MAX_SCORE;
        f98_play_blocks()->lines = 9999;
        f98_os_repaint();
        sim_tap(F98_IN_ESC);
        run(50);
        sim_tap(F98_IN_ESC);
        for (int i = 0; i < 40 && f98_play_active(); i++)
            sim_tap(F98_IN_SPACE);
        f98_os_repaint();
        sim_tap(F98_IN_ESC);
        run(200);
        for (int mode = 2; mode < F98_PONG_MODES; mode++) {
            sim_tap(F98_IN_ESC);
            open_item(11);
            sim_tap(F98_IN_DOWN);
            sim_tap(F98_IN_ENTER);
            run(200);
            while (f98_os_selected() != mode)
                sim_tap(F98_IN_DOWN);
            sim_tap(F98_IN_ENTER);
            run(200);
            for (int side = 0; side < 2; side++) {
                f98_play_pong()->score[side] = F98_PONG_GOAL;
                f98_play_pong()->score[!side] = 0;
                f98_play_pong()->state = F98_PONG_OVER;
                f98_os_repaint();
            }
            sim_tap(F98_IN_ESC);
            run(200);
        }
        if (f98_gfx_truncated)
            printf("   text cut off in the games, theme %s\n", f98_themes[th].name);
        CHECK(f98_gfx_truncated == 0);
    }
}

static void test_idle_cost(void)
{
    boot();
    sim.set[F98_SET_EFFECT] = 0;
    run(300);
    sim.pixels = 0;
    run(1000);
    CHECK(sim.pixels == 0); /* nothing changes, nothing is sent */
    sim.set[F98_SET_EFFECT] = 10;
    run(300);
    sim.pixels = 0;
    run(1000);
    printf("   home screen, effect preview running: %lu pixels a second\n", sim.pixels);
    CHECK(sim.pixels < 2ul * F98_W * F98_H);
    f98_os_event(F98_IN_KNOB_LONG, true); /* a transition is about one full screen */
    sim.pixels = 0;
    run(200);
    CHECK(sim.pixels >= F98_W * F98_H && sim.pixels < 13ul * F98_W * F98_H / 10);
}

/* 100,000 random inputs with random timing and status changes. */
static void test_random_input(void)
{
    int seen = 0;
    boot();
    sim.ms = 0xFFFF0000u; /* let the clock wrap around on the way */
    f98_os_init();
    for (int i = 0; i < 100000; i++) {
        f98_input_t in = (f98_input_t)(rnd() % F98_IN_COUNT);
        if ((in == F98_IN_ESC || in == F98_IN_KNOB_LONG) && f98_os_is_open() && rnd() % 4)
            in = F98_IN_ENTER; /* do not leave all the time */
        f98_os_event(in, rnd() % 3 != 0);
        if (rnd() % 3 == 0)
            sim_tick(rnd() % 10 ? rnd() % 40 : rnd() % 700);
        if (rnd() % 50 == 0) {
            f98_status_t *s = &sim.status;
            s->battery = (uint8_t)rnd();
            s->conn = (uint8_t)(rnd() % 7);
            s->locks = (uint8_t)rnd();
            s->charging = rnd() & 1;
            s->time_valid = rnd() % 8 != 0;
            s->hour = (uint8_t)rnd();
            s->minute = (uint8_t)rnd();
            s->second = (uint8_t)rnd();
            s->month = (uint8_t)rnd();
            s->day = (uint8_t)rnd();
            s->weekday = (uint8_t)rnd();
            s->year = (uint16_t)rnd();
        }
        if (rnd() % 400 == 0)
            sim.set[rnd() % F98_SET_COUNT] = (uint8_t)rnd(); /* may be out of range */
        seen |= 1 << f98_os_screen();
        if (i % 23 == 0) {
            sim_tick(1);
            if (!drawn_right("random input")) {
                CHECK(!"screen differs from a full redraw");
                return;
            }
        }
        for (int k = 0; k < F98_SET_COUNT; k++)
            if (f98_os_setting((f98_setting_t)k) >= f98_value_count((f98_setting_t)k)) {
                CHECK(!"setting out of range");
                return;
            }
    }
    CHECK(seen == 0x7F); /* every screen was visited */
    CHECK(sim.faults == 0);
}

static void test_calendar(void)
{
    static const uint8_t len[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    static const struct {
        int year, month, days, start, day, weekday;
    } known[] = {
        {2024, 2, 29, 4, 29, 4}, {2026, 2, 28, 0, 14, 6},  {2026, 8, 31, 6, 31, 1},
        {2026, 12, 31, 2, 31, 4}, {2027, 1, 31, 5, 1, 5},  {2000, 2, 29, 2, 29, 2},
        {2100, 2, 28, 1, 28, 0},  {2028, 2, 29, 2, 29, 2},
    };
    for (int m = 1; m <= 12; m++) {
        CHECK(f98_month_days(2026, m) == len[m - 1]);
        CHECK(f98_month_days(2028, m) == len[m - 1] + (m == 2));
    }
    for (size_t i = 0; i < sizeof known / sizeof known[0]; i++) {
        CHECK(f98_month_days(known[i].year, known[i].month) == known[i].days);
        CHECK(f98_month_start(known[i].weekday, known[i].day) == known[i].start);
    }
    /* Day by day through 400 years: 1 January 2000 was a Saturday. */
    int weekday = 6;
    bool good = true;
    for (int y = 2000; y < 2400; y++)
        for (int m = 1; m <= 12; m++) {
            int start = weekday;
            for (int d = 1; d <= f98_month_days(y, m); d++, weekday = (weekday + 1) % 7)
                good &= f98_month_start(weekday, d) == start;
        }
    CHECK(good && weekday == 6); /* the calendar repeats after 400 years */
}

static void test_hands(void)
{
    static const struct {
        int tick, dx, dy;
    } at[] = {{0, 0, -100}, {5, 50, -87}, {10, 87, -50}, {15, 100, 0}, {25, 50, 87},
              {30, 0, 100}, {40, -87, 50}, {45, -100, 0}, {55, -50, -87}};
    int dx, dy;
    for (size_t i = 0; i < sizeof at / sizeof at[0]; i++) {
        f98_ui_hand(at[i].tick, 100, &dx, &dy);
        CHECK(abs(dx - at[i].dx) <= 1 && abs(dy - at[i].dy) <= 1);
    }
    for (int i = 0; i < 60; i++) {
        f98_ui_hand(i, 100, &dx, &dy);
        CHECK(fabs(dx - 100 * sin(i * 3.14159265 / 30)) <= 1.2 &&
              fabs(dy + 100 * cos(i * 3.14159265 / 30)) <= 1.2);
    }
}

static void open_game(int line)
{
    open_item(11);
    for (int i = 0; i < line; i++)
        sim_tap(F98_IN_KNOB_RIGHT);
    sim_tap(F98_IN_KNOB_PRESS);
    run(300);
}

/* Both new games from the menu, with the knob only, in every theme. */
static void test_new_games(void)
{
    boot();
    open_game(2);
    f98_breakout_t *b = f98_play_breakout();
    CHECK(f98_os_screen() == F98_SCR_PLAY && f98_play_active() && b->state == F98_BREAKOUT_SERVE);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_play_active() && b->state == F98_BREAKOUT_PLAY);
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(!f98_play_active()); /* paused */
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_play_active() && b->state == F98_BREAKOUT_PLAY);
    b->lives = 1;
    b->y = F98_H * 256;
    run(50);
    CHECK(!f98_play_active() && b->state == F98_BREAKOUT_OVER);
    sim_tap(F98_IN_KNOB_PRESS); /* play again */
    CHECK(f98_play_active() && b->state == F98_BREAKOUT_SERVE && b->lives == 3);
    run(61000); /* nobody there */
    CHECK(!f98_play_active());
    run(31000);
    CHECK(!sim.capture);

    boot();
    open_game(3);
    f98_maze_t *m = f98_play_maze();
    CHECK(f98_play_active() && m->cols == 4 && m->rows == 3);
    uint8_t heading = m->heading;
    sim_tap(F98_IN_KNOB_RIGHT);
    run(500);
    CHECK(m->heading == ((heading + 1) & 3));
    sim_tap(F98_IN_KNOB_LONG);
    CHECK(!f98_play_active());
    sim_tap(F98_IN_KNOB_PRESS);
    CHECK(f98_play_active() && m->cols == 4);
    m->done = true;
    run(20);
    CHECK(!f98_play_active());
    sim_tap(F98_IN_KNOB_PRESS); /* the next one is bigger */
    CHECK(f98_play_active() && !m->done && m->cols == 5);
    run(61000);
    CHECK(!f98_play_active());
    run(31000);
    CHECK(!sim.capture);

    for (int th = 0; th < f98_theme_count; th++) {
        for (int line = 2; line < 4; line++) {
            boot();
            sim.set[F98_SET_THEME] = (uint8_t)th;
            open_game(line);
            f98_gfx_truncated = 0;
            bool right = true;
            for (int i = 0; i < 600 && right; i++) {
                static const f98_input_t in[4] = {F98_IN_KNOB_LEFT, F98_IN_KNOB_RIGHT, F98_IN_KNOB_PRESS,
                                                  F98_IN_KNOB_LONG};
                uint32_t r = rnd() % 40;
                if (r < 3 || (r == 3 && f98_play_active()))
                    sim_tap(in[r]);
                if (f98_os_screen() != F98_SCR_PLAY)
                    open_game(line);
                sim_tick(1 + rnd() % 40);
                if (i % 7 == 0)
                    right = drawn_right("new games");
            }
            CHECK(right);
            /* the widest numbers and the last box */
            boot();
            sim.set[F98_SET_THEME] = (uint8_t)th;
            open_game(line);
            if (line == 2) {
                b->score = F98_BREAKOUT_MAX_SCORE;
                b->level = 99;
            } else {
                m->time_ms = 5999000;
            }
            run(50);
            f98_os_repaint();
            if (line == 2)
                b->state = F98_BREAKOUT_OVER;
            else
                m->done = true;
            run(50);
            f98_os_repaint();
            CHECK(!f98_play_active());
            CHECK(f98_gfx_truncated == 0);
        }
    }
}

/* The home screen with the dial: small updates only, and nothing invented. */
static void test_dual(void)
{
    static uint16_t a[F98_W * F98_H];
    int th = 0;
    while (th < f98_theme_count - 1 && f98_themes[th].frame != F98_FRAME_PANE)
        th++;
    CHECK(f98_themes[th].frame == F98_FRAME_PANE);
    boot();
    sim.set[F98_SET_THEME] = (uint8_t)th;
    sim.set[F98_SET_EFFECT] = 0;
    for (int half = 0; half < 2; half++) {
        sim.set[F98_SET_CLOCK] = (uint8_t)half;
        sim.status.time_valid = true;
        for (int m = 0; m < 1440; m += 7) {
            sim.status.hour = (uint8_t)(m / 60);
            sim.status.minute = (uint8_t)(m % 60);
            sim.status.day = (uint8_t)(1 + m % 31);
            sim.status.month = (uint8_t)(1 + m % 12);
            sim.status.weekday = (uint8_t)(m % 7);
            sim.status.locks = (uint8_t)(m & 7);
            run(200);
            if (!drawn_right("dial"))
                CHECK(!"dial or calendar left stale pixels");
        }
        sim.status.time_valid = false; /* unknown: the same picture for any time */
        run(200);
        CHECK(drawn_right("time lost"));
        memcpy(a, sim.fb, sizeof a);
        sim.status.hour = 3;
        sim.status.minute = 33;
        sim.status.day = 9;
        sim.status.month = 5;
        run(200);
        f98_os_repaint();
        CHECK(!memcmp(a, sim.fb, sizeof a));
    }
    /* One minute: digits and dial, not the whole screen. */
    sim.status.time_valid = true;
    run(300);
    sim.pixels = 0;
    sim.status.minute++;
    run(200);
    CHECK(sim.pixels > 0 && sim.pixels < 55ul * F98_W * F98_H / 100);
}

/* Without arguments all tests run, otherwise those whose name has one of them in it. */
int main(int argc, char **argv)
{
    static const struct {
        const char *name;
        void (*run)(void);
    } tests[] = {
        {"shapes and turning", test_shapes},
        {"seven-piece bag", test_bag},
        {"moves and wall kicks", test_moves},
        {"line clears and points", test_clear},
        {"drops, locking, levels", test_drop_and_level},
        {"blocks, random play", test_blocks_random},
        {"pong rules", test_pong_rules},
        {"pong, fast balls", test_pong_fast},
        {"pong, difficulty", test_pong_levels},
        {"breakout rules", test_breakout_rules},
        {"breakout, 200 games", test_breakout_play},
        {"maze", test_maze},
        {"menu", test_menu},
        {"forgotten game", test_forgotten_game},
        {"one strip at a time", test_strips},
        {"picture slots", test_picture},
        {"settings", test_settings},
        {"theme contrast", test_themes},
        {"text fits", test_text_fits},
        {"drawing cost", test_idle_cost},
        {"100,000 random inputs", test_random_input},
        {"breakout and maze on the screen", test_new_games},
        {"calendar", test_calendar},
        {"clock hands", test_hands},
        {"dial and calendar screen", test_dual},
    };
    for (size_t i = 0; i < sizeof tests / sizeof tests[0]; i++) {
        int f = failures;
        bool wanted = argc < 2;
        for (int k = 1; k < argc; k++)
            wanted |= strstr(tests[i].name, argv[k]) != 0;
        if (!wanted)
            continue;
        tests[i].run();
        printf("%s %s\n", failures == f ? "ok  " : "FAIL", tests[i].name);
        fflush(stdout);
    }
    printf("%d checks, %d failed, %dx%d\n", checks, failures, F98_W, F98_H);
    return failures != 0;
}
