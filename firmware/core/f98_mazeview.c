/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_mazeview.h"

#include "f98_gfx.h"

/* Everything is in whole numbers, as the keyboard has no floating point and
 * divides slowly: distances 1/4096 block, directions 1/16384. */
#define COLS F98_MAZEVIEW_COLS
#define BACK 90                                         /* the eye is behind the walker, 1/256 */
#define SPREAD (F98_S == 2 ? 4096 : 3300)               /* half the view's width at distance 1, 1/4096 */
#define FOCAL ((F98_W / 2) * 4096 / SPREAD)             /* pixels per block at distance 1 */
#define WALL_H (F98_S == 2 ? FOCAL * 4 / 5 : FOCAL * 9 / 10) /* pixels at distance 1 */
#define NEAREST 400

/* Eight steps into the dark. */
#define DIM(r, g, b, p) F98_RGB((r) * (p) / 100, (g) * (p) / 100, (b) * (p) / 100)
#define FADE(r, g, b)                                                                     \
    {DIM(r, g, b, 100), DIM(r, g, b, 88), DIM(r, g, b, 76), DIM(r, g, b, 65),             \
     DIM(r, g, b, 55), DIM(r, g, b, 46), DIM(r, g, b, 38), DIM(r, g, b, 31)}
static const uint16_t brick[8] = FADE(190, 62, 42), brick2[8] = FADE(168, 50, 36),
                      mortar[8] = FADE(200, 186, 170), far_wall[8] = FADE(184, 82, 64);
static const uint16_t ground[2][2][8] = {
    {FADE(196, 160, 96), FADE(158, 122, 66)}, /* floor */
    {FADE(208, 208, 200), FADE(184, 184, 178)}, /* ceiling */
};

static int sine(int angle) /* 128 to a turn; -256 to 256 */
{
    static const uint8_t quarter[F98_MAZE_QUARTER] = {
        0,   13,  25,  38,  50,  62,  74,  86,  98,  109, 121, 132, 142, 152, 162, 172,
        181, 190, 198, 206, 213, 220, 226, 231, 237, 241, 245, 248, 251, 253, 255, 255};
    int a = angle & 63, i = a > 32 ? 64 - a : a;
    int v = i == 32 ? 256 : quarter[i];
    return angle & 64 ? -v : v;
}

static int cosine(int angle) { return sine(angle + 32); }

static int fade(uint32_t step)
{
    uint32_t i = step >> 10;
    return i > 7 ? 7 : (int)i;
}

static uint32_t part(uint32_t whole, uint32_t f) /* whole * f / 256 without running over */
{
    return whole < 1ul << 23 ? whole * f >> 8 : (whole >> 8) * f;
}

static void eye(const f98_mazeview_t *v, int *x, int *y, int *c, int *s)
{
    *c = cosine(v->angle);
    *s = sine(v->angle);
    *x = v->x - (*c * BACK >> 8);
    *y = v->y - (*s * BACK >> 8);
}

/* Follow one line of sight from block to block until it meets a wall. */
static void look_along(f98_mazeview_t *v, const f98_maze_t *g, int col, int ex, int ey, int32_t dx,
                       int32_t dy)
{
    int bx = ex >> 8, by = ey >> 8;
    uint32_t each_x = (1ul << 26) / (uint32_t)(dx < 0 ? -dx : dx ? dx : 1);
    uint32_t each_y = (1ul << 26) / (uint32_t)(dy < 0 ? -dy : dy ? dy : 1);
    uint32_t next_x = part(each_x, (uint32_t)(dx < 0 ? ex & 255 : 256 - (ex & 255)));
    uint32_t next_y = part(each_y, (uint32_t)(dy < 0 ? ey & 255 : 256 - (ey & 255)));
    uint32_t d;
    bool side;
    do {
        side = next_x < next_y;
        if (side) {
            d = next_x;
            next_x += each_x;
            bx += dx < 0 ? -1 : 1;
        } else {
            d = next_y;
            next_y += each_y;
            by += dy < 0 ? -1 : 1;
        }
    } while (!f98_maze_wall(g, bx, by));
    if (d < NEAREST)
        d = NEAREST;
    uint32_t step = d * (65536 * 16 / WALL_H) >> 16;
    int shade = fade(step) + side;
    v->step[col] = (uint16_t)step;
    v->u[col] = (uint8_t)(side ? ey + ((int32_t)d * (dy >> 2) >> 16) : ex + ((int32_t)d * (dx >> 2) >> 16));
    v->shade[col] = (uint8_t)(shade > 7 ? 7 : shade);
}

void f98_mazeview_look(f98_mazeview_t *v, const f98_maze_t *g)
{
    int ex, ey, c, s;
    v->x = g->x;
    v->y = g->y;
    v->angle = g->angle;
    eye(v, &ex, &ey, &c, &s);

    int32_t k = -SPREAD + SPREAD / COLS; /* from the left edge to the right */
    for (int i = 0; i < COLS; i++, k += 2 * SPREAD / COLS)
        look_along(v, g, i, ex, ey, c * 64 - (s * k >> 6), s * 64 + (c * k >> 6));

    int rx = g->exit_x * 256 + 128 - ex, ry = g->exit_y * 256 + 128 - ey;
    int32_t ahead = (rx * c + ry * s) >> 4, across = (ry * c - rx * s) >> 4; /* 1/4096 */
    v->exit_step = 0;
    if (ahead >= NEAREST && across < 2 * ahead && across > -2 * ahead) {
        v->exit_step = (uint16_t)((uint32_t)ahead * (65536 * 16 / WALL_H) >> 16);
        v->exit_mid = (int16_t)(F98_W / 2 + across * FOCAL / ahead);
    }
}

bool f98_mazeview_old(const f98_mazeview_t *v, const f98_maze_t *g)
{
    return v->x != g->x || v->y != g->y || v->angle != g->angle;
}

/* The exit is a smiley, half as high as the walls. */
static bool smiley(int across, int down, int step, uint16_t *c)
{
    static const uint16_t disc[16] = {0x07E0, 0x1FF8, 0x3FFC, 0x7FFE, 0x7FFE, 0xFFFF, 0xFFFF, 0xFFFF,
                                      0xFFFF, 0xFFFF, 0xFFFF, 0x7FFE, 0x7FFE, 0x3FFC, 0x1FF8, 0x07E0};
    static const uint16_t ink[16] = {0x07E0, 0x1818, 0x300C, 0x6006, 0x4422, 0x8421, 0x8421, 0x8001,
                                     0x8001, 0x9009, 0x9819, 0x4C32, 0x67E6, 0x300C, 0x1818, 0x07E0};
    int32_t x = across * step / 2 + 16384, y = down * step / 2 + 16384;
    if (x < 0 || y < 0 || x > 32767 || y > 32767)
        return false;
    uint16_t bit = (uint16_t)(0x8000u >> (x >> 11));
    if (!(disc[y >> 11] & bit))
        return false;
    *c = ink[y >> 11] & bit ? F98_RGB(30, 24, 0) : F98_RGB(255, 220, 30);
    return true;
}

void f98_mazeview_paint(const f98_mazeview_t *v, int top, int h)
{
    int y0, y1, x0, x1, ex, ey, c, s;
    f98_gfx_clip_rows(&y0, &y1);
    if (y0 < top)
        y0 = top;
    if (y1 > top + h)
        y1 = top + h;
    eye(v, &ex, &ey, &c, &s);

    for (int y = y0; y < y1; y++) {
        uint16_t *p = f98_gfx_row(y, &x0, &x1);
        int dy = 2 * ((y - top) & ~1) + 2 - h; /* half pixels below the middle */
        if (!dy)
            dy = 1;
        /* Floor or ceiling in this row: all at one distance, so the squares
         * follow from equal steps. */
        uint32_t away = (uint32_t)WALL_H * 4096u / (uint32_t)(dy < 0 ? -dy : dy);
        int32_t d = (int32_t)(away >> 4); /* 1/256 block */
        int near = fade(away * (65536 * 16 / WALL_H) >> 16);
        bool plain = d > 6 * 256; /* squares smaller than pixels only flicker */
        uint16_t tile0 = ground[dy < 0][0][near], tile1 = plain ? tile0 : ground[dy < 0][1][near];
        /* Counted from the middle, so that a partly painted row comes out the same. */
        int32_t gx_each = -((d * (2 * SPREAD / COLS) >> 4) * s >> 8);
        int32_t gy_each = (d * (2 * SPREAD / COLS) >> 4) * c >> 8;
        int32_t gx = (ex + (d * c >> 8)) * 256 + (x0 / 2 - COLS / 2) * gx_each + gx_each / 2;
        int32_t gy = (ey + (d * s >> 8)) * 256 + (x0 / 2 - COLS / 2) * gy_each + gy_each / 2;

        int32_t down = dy * v->exit_step / 2;
        bool exit = v->exit_step && down >= -16384 && down < 16384;

        for (int i = x0 >> 1; 2 * i < x1; i++) {
            uint16_t colour;
            int32_t step = v->step[i], t = (dy * step >> 1) + 32768;
            if (exit && v->exit_step < step && smiley(2 * (2 * i - v->exit_mid), dy, v->exit_step, &colour)) {
                /* in front of the wall */
            } else if ((uint32_t)t < 65536) {
                int row = (int)(t >> 13), u = v->u[i] + (row & 1 ? 64 : 0);
                const uint16_t *of = 0x9D6Bu >> (2 * row + (u >> 7 & 1)) & 1 ? brick : brick2;
                if (step > 2400)
                    of = far_wall;
                else if ((t & 8191) < 1100 || (u & 127) < 10)
                    of = mortar;
                colour = of[v->shade[i]];
            } else {
                colour = (gx ^ gy) & 32768 ? tile1 : tile0;
            }
            gx += gx_each;
            gy += gy_each;
            if (2 * i >= x0)
                *p++ = colour;
            if (2 * i + 1 < x1)
                *p++ = colour;
        }
    }
}
