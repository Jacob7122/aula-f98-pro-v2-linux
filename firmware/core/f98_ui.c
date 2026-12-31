/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_ui.h"

#include "f98_data.h"
#include "f98_os.h"

#define U F98_S

const f98_theme_t *f98_th = &f98_themes[0];

/* ---- Background ----------------------------------------------------------- */

static void gradient(uint16_t top, uint16_t bottom)
{
    static const uint8_t bayer[4][4] = {
        {0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
    const f98_theme_t *t = f98_th;
    int y0, y1;
    f98_gfx_clip_rows(&y0, &y1);
    int r0 = top >> 11, g0 = (top >> 5) & 63, b0 = top & 31;
    int dr = (bottom >> 11) - r0, dg = ((bottom >> 5) & 63) - g0;
    int db = (bottom & 31) - b0;
    for (int y = y0; y < y1; y++) {
        uint16_t px[4];
        for (int i = 0; i < 4; i++) {
            /* 8 fractional bits, rounded with an ordered pattern. */
            int d = bayer[y & 3][i] * 16 + 8;
            int k = y * 256 / F98_H;
            if (t->background == F98_BG_FADE)
                k = k < 85 ? k * 3 : 256;
            px[i] = (uint16_t)((((r0 << 8) + dr * k + d) >> 8 << 11) |
                               (((g0 << 8) + dg * k + d) >> 8 << 5) |
                               (((b0 << 8) + db * k + d) >> 8));
        }
        f98_gfx_row4(y, px);
    }
}

static void horizon(uint16_t c)
{
    int y0, y1, base = F98_H * 58 / 100;
    f98_gfx_clip_rows(&y0, &y1);
    for (int y = base, step = 4; y < F98_H; y += step, step += step / 3 + 1)
        f98_gfx_fill(0, y, F98_W, 1, c);
    for (int y = y0 > base ? y0 : base; y < y1; y++) {
        int depth = y - base + 24;
        for (int k = -9; k <= 9; k++)
            f98_gfx_pixel(F98_W / 2 + k * depth * F98_W / 500, y, c);
    }
}

static void stars(uint16_t c)
{
    uint32_t r = 0x2F6B1D35u;
    uint16_t faint = f98_mix(f98_th->bg_bottom, c, 40);
    c = f98_mix(f98_th->bg_bottom, c, 90); /* dim enough not to look like punctuation */
    for (int i = 0; i < 48; i++) {
        r = r * 1664525u + 1013904223u;
        int x = (int)((r >> 8) % F98_W), y = (int)((r >> 20) % F98_H);
        if (i % 8 == 0)
            f98_gfx_fill(x, y, U, U, c);
        else
            f98_gfx_pixel(x, y, faint);
    }
}

/* A band seen at an angle is the area between two ellipses, its rims: the
 * landscape on the far inside above, the dark hull of the near side below.
 * Each row is drawn in runs of one colour, only where there is something to
 * draw, without divisions: this is painted often, on a slow processor. */
#define RING_X (F98_W / 2)
#define RING_Y (F98_H * 46 / 100)
#define RING_A (F98_W * 46 / 100)
#define RING_B (F98_H * 42 / 100)
#define RING_NEAR (RING_B + F98_H * 2 / 100) /* the near rim is a little larger */
#define RING_BAND (F98_H * 10 / 100)
#define RING_SQUASH (RING_B * RING_B * 256 / (RING_A * RING_A))
#define PLANET_X (F98_W * 69 / 100)
#define PLANET_Y (F98_H * 58 / 100)
#define PLANET_R (F98_W * 21 / 100)
#define PLANET_SHADE (150 * 256 / (PLANET_R * PLANET_R))

typedef struct {
    int y, x0, x1;       /* the row, and the columns being painted */
    int disc, body;      /* half widths of the planet, with and without its air */
    uint32_t sky;        /* as from spread() */
    int mid, from, to;   /* the ring: middle column, and squared distances */
    bool inner;          /* its inside, or its hull */
} ring_row_t;

static int imin(int a, int b) { return a < b ? a : b; }
static int imax(int a, int b) { return a > b ? a : b; }

/* Mix two colours in one multiplication: k = 0 gives a, k = 32 gives b.
 * spread() moves green away from red and blue, to make room for the products. */
static uint32_t spread(uint16_t c) { return (c | (uint32_t)c << 16) & 0x07E0F81Fu; }
static uint16_t blend32(uint32_t a, uint32_t b, int k)
{
    uint32_t c = ((a << 5) + (b - a) * (uint32_t)k) >> 5 & 0x07E0F81Fu;
    return (uint16_t)(c | c >> 16);
}

/* Many runs are a single pixel, which f98_gfx_pixel draws in half the time. */
static inline void run(int x, int end, int y, uint16_t c)
{
    if (end - x == 1)
        f98_gfx_pixel(x, y, c);
    else
        f98_gfx_fill(x, y, end - x, 1, c);
}

/* How many n from 0 up have n * n * scale / 256 < limit; at most 255.
 * Searches near `guess`, the answer for the row above, or everywhere if < 0. */
static int half_width(int guess, int scale, int limit)
{
    int n = guess;
    if (limit <= 0)
        return 0;
    limit <<= 8;
    if (n < 0) {
        n = 0;
        for (int bit = 128; bit; bit >>= 1)
            if ((n + bit - 1) * (n + bit - 1) * scale < limit)
                n += bit;
        return n;
    }
    while (n * n * scale < limit)
        n++;
    while ((n - 1) * (n - 1) * scale >= limit)
        n--;
    return n;
}

/* The planet, where it is between columns x and end; returns the last colour. */
static uint16_t planet_run(const ring_row_t *r, int x, int end)
{
/* From blue to dust in 32 steps, like f98_mix but known to the compiler. */
#define DUST(k) (uint16_t)((7 + 9 * (k) / 32) << 11 | (16 + 7 * (k) / 32) << 5 | (16 - 2 * (k) / 32))
    static const uint16_t bands[16] = {
        DUST(3), DUST(5), DUST(8), DUST(13), DUST(19), DUST(21), DUST(16), DUST(10),
        DUST(5), DUST(0), DUST(1), DUST(5), DUST(11), DUST(14), DUST(9), DUST(5)};
#undef DUST
    x = imax(imax(x, r->x0), PLANET_X - r->disc + 1);
    end = imin(imin(end, r->x1), PLANET_X + r->disc);
    if (x >= end)
        return 0;
    int lx = x - PLANET_X + PLANET_R / 2, ly = r->y - PLANET_Y + PLANET_R / 2;
    /* Light in 16 steps: which one, and what is left, below 4096. */
    int rest = 260 * 256 - 1 - (lx * lx + ly * ly) * PLANET_SHADE, k = rest >> 12;
    int step = (2 * lx + 1) * PLANET_SHADE;
    uint16_t c = 0;
    rest &= 4095;
    do {
        /* Colour of the ground, and the column where it changes. */
        int stop = end, px = x - PLANET_X;
        uint32_t ground = F98_RGB(110, 150, 190); /* thin air at the edge */
        if (px <= -r->body) {
            stop = PLANET_X - r->body + 1;
        } else if (px < r->body) {
            int v = (r->y - PLANET_Y + (px >> 2) + F98_H) * 11;
            ground = bands[(v >> (3 + U)) & 15];
            stop = PLANET_X + (px & ~3);
            for (int left = ~v & ((8 << U) - 1); left >= 0; left -= 11)
                stop += 4;
            stop = imin(stop, PLANET_X + r->body);
        }
        stop = imin(stop, end);
        ground = spread((uint16_t)ground);
        do {
            int start = x;
            if (k <= 0 && step >= 0) /* night, up to the edge */
                x = stop = end;
            else
                do {
                    x++;
                    rest -= step;
                    step += 2 * PLANET_SHADE;
                } while (x < stop && !((unsigned)rest >> 12));
            c = blend32(r->sky, ground, k > 0 ? 2 * k : 0);
            k += rest >> 12;
            rest &= 4095;
            run(start, x, r->y, c);
        } while (x < stop);
    } while (x < end);
    return c;
}

/* Between the rims, from column x: land and sea, or the hull. Returns the
 * column where the rim or the end is reached. */
__attribute__((noinline)) /* faster on its own: it needs all registers */
static int ring_face(const ring_row_t *r, int x, int end)
{
    static const uint32_t land[4] = {0x0C13C1B0u, 0x1E07E3F8u, 0x3BC1D1DCu, 0x0780F06Eu};
    static const uint16_t colours[4] = { /* sea, land, and clouds over them */
        F98_RGB(16, 74, 116), F98_RGB(68, 92, 42), F98_RGB(40, 92, 120), F98_RGB(80, 108, 64)};
    int dx = x - r->mid, slant = (dx < 0 ? -r->y : r->y) + F98_H + r->mid;
    /* Squared distance to the outer rim, which changes in one direction only,
     * so a run is good if its last pixel is. */
    const int top = (r->to << 8) + 255;
    const unsigned width = (unsigned)(r->to - r->from - 6 * RING_B + 1) << 8;
    int left = top - dx * dx * RING_SQUASH;
    end -= r->mid;
    do {
        int u = (dx + slant) >> U, row = left >> 16;
        uint16_t c;
        if (r->inner) {
            uint32_t here = land[row & 3];
            int kind = here >> (u & 31) & 1;
            if (land[(row + 2) & 3] >> ((u * 3 + 5) & 31) & here >> ((u + 9) & 31) & 1)
                kind += 2;
            c = colours[kind];
        } else if (u & 7) {
            c = F98_RGB(40, 56, 66);
            u |= 7;
        } else {
            c = F98_RGB(16, 26, 34);
        }
        int last = imin(((u + 1) << U) - slant, end) - 1;
        for (; last > dx; last--) {
            left = top - last * last * RING_SQUASH;
            if ((unsigned)(left - (3 * RING_B << 8)) < width && (!r->inner || left >> 16 == row))
                break;
        }
        last++;
        run(r->mid + dx, r->mid + last, r->y, c);
        dx = last;
        left = top - dx * dx * RING_SQUASH;
    } while (dx < end && (unsigned)(left - (3 * RING_B << 8)) < width);
    return r->mid + dx;
}

/* One side of the ring, from dx to end (from its middle). It lies where the
 * squared distance is between r->from and r->to. */
static void ring_run(const ring_row_t *r, int dx, int end)
{
    const uint16_t metal = F98_RGB(84, 124, 140);
    int x = imax(r->mid + dx, r->x0);
    end = imin(r->mid + end, r->x1);
    while (x < end) {
        dx = x - r->mid;
        int square = dx * dx * RING_SQUASH, step = (2 * dx + 1) * RING_SQUASH;
        do {
            int q = square >> 8, edge = imin(q - r->from, r->to - q);
            uint16_t c = metal;
            if (edge >= 3 * RING_B) {
                x = ring_face(r, x, end);
                break;
            }
            if (edge < 2 * RING_B) { /* soft edge */
                int px = x - PLANET_X, t = edge * (128 * 256 / RING_B) >> 8;
                if (px > -r->disc && px < r->disc)
                    c = f98_mix(planet_run(r, x, x + 1), metal, t);
                else
                    c = blend32(r->sky, spread(metal), (t + 4) >> 3);
            }
            f98_gfx_pixel(x, r->y, c);
            square += step;
            step += 2 * RING_SQUASH;
        } while (++x < end);
    }
}

static void ring_world(uint16_t c)
{
    ring_row_t r;
    int y1, a = -1, b = -1;
    stars(c);
    f98_gfx_clip_rows(&r.y, &y1);
    r.sky = spread(f98_mix(f98_th->bg_top, f98_th->bg_bottom, 128));
    r.disc = r.body = -1;
    r.x0 = 0; /* find the columns being painted */
    r.x1 = F98_W;
    for (int bit = 256; bit; bit >>= 1) {
        if (!f98_gfx_visible(0, r.y, r.x0 + bit, 1))
            r.x0 += bit;
        if (!f98_gfx_visible(r.x1 - bit, r.y, 2 * F98_W, 1))
            r.x1 -= bit;
    }
    for (; r.y < y1; r.y++) {
        int dy = r.y - RING_Y, dn = dy - RING_BAND, py = r.y - PLANET_Y;
        int inside = PLANET_R * PLANET_R - py * py;
        r.disc = half_width(r.disc, 256, inside);
        r.body = half_width(r.body, 256, inside - 3 * PLANET_R + 1);
        int far = RING_B * RING_B - dy * dy, near = RING_NEAR * RING_NEAR - dn * dn;
        a = half_width(a, RING_SQUASH, far);
        b = half_width(b, RING_SQUASH, near);
        r.inner = far > near;
        r.from = r.inner ? near : far;
        r.to = r.inner ? far : near;
        r.mid = RING_X - dy * 3 / 8;
        int in = r.inner ? b : a, out = r.inner ? a : b, left = in ? 1 - in : 0;
        /* From left to right: planet, ring, planet, ring, planet. */
        planet_run(&r, 0, r.mid + 1 - out);
        ring_run(&r, 1 - out, left);
        planet_run(&r, r.mid + left, r.mid + in);
        ring_run(&r, in, out);
        planet_run(&r, r.mid + out, F98_W);
    }
}

/* Accent colour; in one theme every screen has a blade of its own colour. */
static uint16_t blade_color(int from_here)
{
    static const uint16_t color[5] = {F98_RGB(56, 124, 16), F98_RGB(188, 80, 0),
                                      F98_RGB(20, 104, 176), F98_RGB(116, 60, 160),
                                      F98_RGB(0, 120, 116)};
    static const uint8_t of_screen[] = {
        [F98_SCR_HOME] = 0, [F98_SCR_MENU] = 1, [F98_SCR_EDIT] = 2, [F98_SCR_GAMES] = 3,
        [F98_SCR_PONG_MODE] = 3, [F98_SCR_PLAY] = 3, [F98_SCR_ABOUT] = 4};
    return color[(of_screen[f98_os_screen()] + 5 + from_here) % 5];
}

static uint16_t accent(void) { return F98_BLADES ? blade_color(0) : f98_th->accent; }

/* The same for lines and text on the background. */
static uint16_t ink(void)
{
    uint16_t c = accent();
    return F98_BLADES ? f98_mix(c, 0, 90) : c;
}

/* On each side two curved blades and the corners of two more, all of one shape.
 * The shape is found once per row, with 8 fractional bits. */
#define BLADE_W (F98_S == 2 ? 9 : 4)
#define BLADE_BEND (7 * U)
#define BLADE_SHADOW (2 * U + 1)

static void blades(uint16_t top, uint16_t bottom)
{
    /* Towards white, and below 0 towards black. */
    static const int8_t light[9] = {112, 52, 44, 28, 12, 0, -16, -36, -60};
    const int reach = 2 * BLADE_W + BLADE_BEND + BLADE_SHADOW;
    uint16_t c[2][4 * BLADE_W];
    int y0, y1;
    /* Most of the screen has nothing to draw. */
    int first = f98_gfx_visible(0, 0, reach, F98_H) ? 0 : 1;
    int last = f98_gfx_visible(F98_W - reach, 0, reach, F98_H) ? 1 : 0;
    if (first > last)
        return;
    for (int side = first; side <= last; side++)
        for (int k = 0, i = 0; k < 4; k++) {
            uint16_t col = blade_color(side ? 4 - k : k - 3);
            for (int j = 0; j < BLADE_W; j++) {
                int tone = 2 * light[BLADE_W == 9 ? j : j * 2 + j / 2];
                c[side][i++] = f98_mix(col, tone < 0 ? 0 : 0xFFFF, tone < 0 ? -tone : tone);
            }
        }
    f98_gfx_clip_rows(&y0, &y1);
    for (int y = y0; y < y1; y++) {
        int d = 2 * y - F98_H, q = d * d * (65536 / F98_H * 256 / F98_H) >> 16;
        int e = q * BLADE_BEND, frac = e & 255;
        uint16_t paper = f98_mix(top, bottom, y * (65280 / F98_H) >> 8);
        for (int side = first; side <= last; side++) {
            int x = side ? F98_W - 1 : 0, step = side ? -1 : 1;
            const uint16_t *p = c[side];
            /* The first pixels are outside the screen. */
            for (int i = 2 * BLADE_W - (e >> 8); i < 4 * BLADE_W; i++, x += step) {
                bool edge = i == BLADE_W || i == 2 * BLADE_W || i == 3 * BLADE_W;
                f98_gfx_pixel(x, y, edge ? f98_mix(p[i], p[i - 1], frac) : p[i]);
            }
            for (int s = 0; s < BLADE_SHADOW; s++, x += step) {
                uint16_t shade = f98_mix(paper, 0, (BLADE_SHADOW - s) * (100 / (BLADE_SHADOW + 1)));
                f98_gfx_pixel(x, y, s ? shade : f98_mix(shade, p[4 * BLADE_W - 1], frac));
            }
        }
    }
}

/* From black to the light of the core. */
static const uint16_t glow[16] = {
    F98_RGB(0, 8, 0),     F98_RGB(0, 16, 0),    F98_RGB(0, 24, 0),    F98_RGB(0, 32, 0),
    F98_RGB(0, 40, 0),    F98_RGB(8, 52, 0),    F98_RGB(16, 72, 0),   F98_RGB(24, 92, 8),
    F98_RGB(40, 116, 8),  F98_RGB(64, 144, 8),  F98_RGB(88, 172, 8),  F98_RGB(120, 204, 16),
    F98_RGB(152, 232, 32), F98_RGB(192, 248, 80), F98_RGB(224, 255, 136), F98_RGB(244, 255, 200)};

/* One row of an upright ribbed conduit, 5 * s + 2 wide: ever lighter layers. */
static void conduit_row(int x, int y, int s)
{
    int w = 5 * s + 2;
    if (!f98_gfx_visible(x, y, w, 1))
        return;
    f98_gfx_fill(x, y, w, 1, glow[0]);
    x++;
    w -= 2;
    for (int i = 0; i < 3; i++) {
        int rib = ((y - i) >> (U - 1)) & 3; /* a dark gap, then a lit edge */
        f98_gfx_fill(x, y, w, 1, glow[4 + 2 * i - (rib == 0 ? 3 : 0) + (rib == 1)]);
        x += s;
        w -= 2 * s;
    }
}

void f98_ui_conduit(int x)
{
    int y, y1;
    for (f98_gfx_clip_rows(&y, &y1); y < y1; y++)
        conduit_row(x, y, 1);
}

/* The same lying down across the screen, 5 pixels high. */
void f98_ui_conduit_across(int y)
{
    for (int i = 0; i < 5; i++) {
        int side = i < 2 ? 2 - i : i - 2;
        f98_gfx_fill(0, y + i, F98_W, 1, glow[9 - 2 * side]);
        f98_gfx_comb(side < 2, y + i, 1, 4 * U, U, glow[0]);
    }
}

void f98_ui_label(int x, int y, const char *s, uint8_t font, uint16_t c)
{
    if (f98_th->background == F98_BG_CORE)
        f98_gfx_round(x - U, y - U / 2, f98_gfx_text_w(s, font) + 2 * U,
                      f98_gfx_text_h(font) + U, 1, f98_th->panel);
    f98_gfx_text(x, y, s, font, c);
}

#define CORE_X (F98_WIDE ? F98_W * 86 / 100 : F98_W * 84 / 100)
#define CORE_Y (F98_WIDE ? F98_H * 41 / 100 : F98_H * 34 / 100)
#define CORE_R (F98_H * 22 / 100)

static void reactor(void)
{
    /* Discs around one centre: radius and tone. The light around the core, its
     * dark shell with a lit seam, and the inside. */
#define RADIUS(n) ((n) * CORE_R / 32)
    static const uint8_t disc[][2] = {
        {RADIUS(70), 1}, {RADIUS(58), 2}, {RADIUS(48), 4}, {RADIUS(40), 5},
        {RADIUS(33), 0}, {RADIUS(31), 7}, {RADIUS(28), 0},
        {RADIUS(26), 9}, {RADIUS(23), 11}, {RADIUS(17), 13}, {RADIUS(9), 15}};
    enum { DISCS = sizeof disc / sizeof disc[0], HALO = 4, INSIDE = 7, WIRES = F98_WIDE ? 2 : 1 };
    int y, y1, half[DISCS], wire[2 * WIRES];
    for (int i = 0; i < 2 * WIRES; i++)
        wire[i] = -1;
    for (int i = 0; i < DISCS; i++) {
        int r = disc[i][0];
        half[i] = f98_gfx_visible(CORE_X - r, CORE_Y - r, 2 * r, 2 * r) ? -1 : -2;
    }
    f98_gfx_clip_rows(&y, &y1);
    for (; y < y1; y++) {
        int dy = y - CORE_Y, d = dy < 0 ? -dy : dy, dl = y - F98_H / 2, n = 1;
        for (int i = 0; i < DISCS; i++) {
            if (i == HALO) {
                /* Thin curves that spread from the core, then the conduits. */
                for (int k = 0; k < 2 * WIRES; k += 2) {
                    int b = CORE_R * (3 * k + 5) / 8, a = (b * b >> (F98_WIDE ? 8 : 6)) + 1;
                    int out = half_width(wire[k], a, b * b - d * d);
                    int in = half_width(wire[k + 1], a, b * b - (d + 1) * (d + 1));
                    wire[k] = out;
                    wire[k + 1] = in;
                    if (out)
                        f98_gfx_fill(CORE_X - out, y, out - in + 1, 1, glow[5]);
                }
                conduit_row(CORE_X - 4 * U - (dy * dy * 3 >> 8), y, U + 1);
                conduit_row((dl * dl * U >> 8) - 3 * U, y, U);
            }
            if (half[i] < -1 || !n) /* not in this strip, or not in this row */
                continue;
            int r = disc[i][0];
            half[i] = n = half_width(half[i], 256, r * r - dy * dy);
            if (n)
                f98_gfx_fill(CORE_X + 1 - n, y, 2 * n - 1, 1, glow[disc[i][1]]);
        }
        /* Bars of the cage, curved like meridians. */
        if (d < RADIUS(26) && half[INSIDE] > 0)
            for (int i = -3; i <= 3; i += 2)
                f98_gfx_fill(CORE_X + (half[INSIDE] * i >> 2) - U / 2, y, U, 1, glow[4]);
    }
}

#define CYAN F98_RGB(48, 184, 232)
#define CYAN_PALE F98_RGB(184, 232, 248)

/* Round white button with a cyan ring; the home screen puts something on it. */
void f98_ui_button(int x)
{
    static const uint16_t ring[4] = {CYAN_PALE, CYAN, CYAN_PALE, 0xFFFF};
    int row, y1;
    for (f98_gfx_clip_rows(&row, &y1); row < y1; row++) {
        int dy = row - F98_BUTTON_Y, r = F98_BUTTON_R + 1;
        for (int i = 0; i < 4; i++) {
            int n = half_width(-1, 256, r * r + r - dy * dy);
            f98_gfx_fill(x + 1 - n, row, 2 * n - 1, 1, ring[i]);
            r -= i == 1 ? U : 1;
        }
    }
}

/* The edge of the shelf is measured in quarters of a row, for a smooth line. From
 * the left, it has come down by up to i / 4 rows (of 8) where this table says, in
 * 1/256 of the width of the bend. */
static int shelf_end(int i)
{
    static const uint8_t bend[32] = {
        19, 33, 44, 53, 60, 67, 74, 80, 87, 92, 98, 104, 109, 115, 120, 125,
        131, 136, 141, 147, 152, 158, 164, 169, 176, 182, 189, 196, 203, 212, 223, 237};
    if (i < 0)
        return 0;
    if (i >= 4 * F98_SHELF_DIP)
        return F98_W / 2 + 1;
    return F98_W * 18 / 100 + (bend[i * 2 / U] * (F98_W * 26 / 100) >> 8);
}

static void shelf(void)
{
    /* Layers from the shelf up to the glow above the line: depth and colour. */
    static const struct {
        int8_t depth;
        uint16_t c;
    } layer[] = {{4 * U + 4, 0}, {4 * U + 1, F98_RGB(200, 224, 236)},
                 {4 * U - 1, F98_RGB(120, 204, 232)}, {1, CYAN},
                 {-1, F98_RGB(120, 208, 240)}, {-4, CYAN_PALE}, {-8, F98_RGB(228, 244, 252)}};
    const f98_theme_t *t = f98_th;
    const bool home = f98_os_screen() == F98_SCR_HOME;
    int y, y1;
    for (f98_gfx_clip_rows(&y, &y1); y < y1; y++) {
        int d = 4 * (y - F98_SHELF_Y), x = 0;
        if (!home || d < 4 * F98_SHELF_DIP + 4 * U + 4)
            f98_gfx_fill(0, y, F98_W, 1,
                         y % (U + 1) ? f98_mix(t->bg_top, t->bg_bottom, y) : t->pattern);
        if (!home)
            continue;
        for (unsigned i = 0; i < sizeof layer / sizeof layer[0]; i++) {
            int end = shelf_end(d - layer[i].depth);
            uint16_t c = i ? layer[i].c
                           : f98_mix(F98_RGB(236, 240, 244), F98_RGB(200, 216, 220), d);
            if (end > x) {
                f98_gfx_fill(x, y, end - x, 1, c);
                f98_gfx_fill(F98_W - end, y, end - x, 1, c);
                x = end;
            }
        }
    }
}

/* Every tower is a flat top and two sides that sink into the fog. They are
 * clear, so the far ones come first. */
static void towers(uint16_t blue)
{
    static const uint8_t tower[][4] = { /* x and y of the top / 256; half width, height */
        {20, 72, 5, 18},    {58, 60, 4, 14},    {92, 76, 5, 18},    {128, 62, 4, 14},
        {166, 74, 5, 18},   {204, 60, 4, 14},   {240, 72, 5, 18},   {40, 110, 7, 26},
        {110, 118, 7, 24},  {182, 106, 7, 26},  {226, 126, 7, 24},  {4, 144, 9, 26},
        {74, 148, 9, 26},   {148, 156, 9, 28},  {204, 174, 11, 28}, {32, 196, 12, 26},
        {112, 202, 13, 28}, {250, 208, 12, 26},
    };
    static const uint8_t mote[][3] = { /* x and y / 256, length of the trail */
        {84, 60, 11}, {150, 98, 9}, {226, 92, 11}, {26, 132, 9}, {130, 180, 11}, {184, 226, 11},
    };
    const uint16_t violet = f98_th->accent2, white = f98_th->sel_text;
    int y0, y1;
    f98_gfx_clip_rows(&y0, &y1);
    for (unsigned i = 0; i < sizeof tower / sizeof tower[0]; i++) {
        const uint8_t *t = tower[i];
        int x = t[0] * F98_W >> 8, y = t[1] * F98_H >> 8, w = t[2] * U, h = t[3] * U;
        if (!f98_gfx_visible(x - w, y - w / 2, 2 * w, w / 2 + h))
            continue;
        uint16_t c = i % 3 == 1 ? violet : blue;
        int step = 150 * 16 / h;
        for (int row = y0; row < y1; row++) {
            int d = row - y, half = w - 2 * (d < 0 ? -d : d);
            if (half < 0)
                half = 0;
            if (d < 0 ? !half : d >= h)
                continue;
            if (d >= 0) { /* the sides: the right one has more light */
                int a = 150 - (d * step >> 4);
                f98_gfx_tint(x - w, row, w - half, c, a * 5 >> 3);
                f98_gfx_tint(x + half, row, w - half, c, a);
            }
            if (half) { /* the top and its rim */
                int rim = d < 0 ? 130 : 190;
                f98_gfx_tint(x - half, row, 2 * half, c, 135);
                f98_gfx_tint(x - half, row, 2, white, rim);
                f98_gfx_tint(x + half - 2, row, 2, white, rim);
            }
        }
    }
    for (unsigned i = 0; i < sizeof mote / sizeof mote[0]; i++) {
        const uint8_t *m = mote[i];
        int x = m[0] * F98_W >> 8, y = m[1] * F98_H >> 8, n = m[2] * U;
        uint16_t c = i & 1 ? violet : blue;
        if (!f98_gfx_visible(x - n, y - n / 2, 2 * n + 2, n / 2 + 4 * U))
            continue;
        for (int k = 0; k < n; k += 2) /* the trail rises away from the point */
            f98_gfx_tint(i & 1 ? x - k : x + k, y - k / 2, 2, c, 200 - k * 16 / U);
        for (int d = -2 * U; d < 3 * U; d++) { /* its glow */
            int in = d < 0 ? -d : d < U ? 0 : d - U + 1;
            f98_gfx_tint(x - 3 * U + in, y + d, 7 * U - 2 * in, c, 110 - in * 40 / U);
        }
        f98_gfx_fill(x, y, U, U, white);
    }
}

/* Height of an edge at one of the 32 nodes across the screen, in 1/256 pixel:
 * a slow and a quick sine. */
static int wave_y(const int8_t *e, int node)
{
    static const int8_t sine[32] = {0,    25,  49,  71,  90,  106, 117, 125, 127,  125, 117,
                                    106,  90,  71,  49,  25,  0,   -25, -49, -71,  -90, -106,
                                    -117, -125, -127, -125, -117, -106, -90, -71, -49, -25};
    int s = sine[(node + e[2]) & 31] * e[1] + sine[(node * 2 + e[4]) & 31] * e[3];
    return e[0] * F98_H + s * F98_H / 128;
}

/* Bright threads, each with a veil that hangs towards the next one and fades on
 * the way. Straight pieces between the nodes are short enough to look round. */
static void waves(uint16_t c)
{
    static const int8_t edge[][5] = { /* middle / 256, slow and quick sine: size, phase */
        {98, 26, 3, 8, 9}, {122, 32, 14, 6, 20}, {116, 24, 22, 11, 24}, {127, 20, 7, 11, 5},
    };
    static const uint8_t spark[][2] = { /* x and y / 256 */
        {20, 84}, {104, 84}, {134, 120}, {214, 168}, {194, 84}, {236, 84}, /* between the texts */
    };
    enum { SKIP = F98_S == 2 ? 1 : 2, SEG = (F98_W * SKIP + 31) / 32, FALL = F98_H / 5 };
    const uint16_t white = f98_th->sel_text;
    int y0, y1;
    f98_gfx_clip_rows(&y0, &y1);
    const int top = (y0 - 2) * 256, bottom = y1 * 256;
    if (y1 < F98_H / 5 || y0 > F98_H * 3 / 4) /* they never go there */
        return;
    for (int i = 0; i < 4; i++) {
        int a = 0, b = 0;
        for (int n = 0, x = -SEG; n <= 32; n += SKIP, x += SEG) {
            int to[2];
            for (int k = 0; k < 2; k++)
                to[k] = wave_y(edge[(i + k) & 3], n);
            int da = to[0] - a, db = to[1] - b;
            /* Only where the thread or its veil can be in these rows. */
            if ((a < bottom || to[0] < bottom) &&
                (a >= top || to[0] >= top || b >= top || to[1] >= top) &&
                f98_gfx_visible(x, y0, SEG, 1)) {
                da = da * (256 / SEG) >> 8;
                db = db * (256 / SEG) >> 8;
                for (int k = 0; k < SEG; k++, a += da, b += db) {
                    int y = a >> 8, h = (b >> 8) - y, part = (a & 255) * 0x60;
                    if (y >= y1)
                        continue;
                    if (h > 0 && i < 3)
                        f98_gfx_light(x + k, y + 1, h < FALL ? h : FALL, c, 0x5000,
                                      -0x5000 / FALL);
                    if (y + 2 > y0)
                        f98_gfx_light(x + k, y, 2, white, 0x6000 - part, 2 * part - 0x6000);
                }
            }
            a = to[0], b = to[1];
        }
    }
    for (unsigned i = 0; i < sizeof spark / sizeof spark[0]; i++) {
        int x = spark[i][0] * F98_W >> 8, y = spark[i][1] * F98_H >> 8;
        f98_gfx_light(x, y - U, 2 * U + 1, white, 0x7000, 0);
        f98_gfx_fill(x - (U - 1), y, 2 * U - 1, 1, f98_mix(c, white, 90));
    }
}

void f98_ui_shade(int y, int h, int t)
{
    int y0, y1;
    f98_gfx_clip_rows(&y0, &y1);
    if (F98_ARTWORK)
        for (int row = y > y0 ? y : y0; row < y1 && row < y + h; row++)
            f98_gfx_tint(0, row, F98_W, f98_th->panel, t);
}

void f98_ui_background(void)
{
    uint16_t c = f98_th->pattern, top = f98_th->bg_top, bottom = f98_th->bg_bottom;
    int y0, y1;
    if (F98_SHELF) {
        shelf();
        return;
    }
    if (F98_BLADES) { /* tinted */
        top = f98_mix(top, blade_color(0), 24);
        bottom = f98_mix(bottom, blade_color(0), 72);
    }
    gradient(top, bottom);
    f98_gfx_clip_rows(&y0, &y1);
    switch (f98_th->background) {
    case F98_BG_HORIZON: horizon(c); return;
    case F98_BG_STARS: stars(c); return;
    case F98_BG_RING: ring_world(c); return;
    case F98_BG_BLADES: blades(top, bottom); return;
    case F98_BG_CORE: reactor(); return;
    case F98_BG_GRAPH: /* whole lines at once: cheaper than row by row */
        for (int x = 3; x < F98_W; x += 8)
            f98_gfx_fill(x, y0, 1, y1 - y0, c);
        for (int y = y0 | 7; y < y1; y += 8)
            f98_gfx_fill(0, y, F98_W, 1, c);
        return;
    case F98_BG_TOWERS: towers(c); return;
    case F98_BG_WAVE: waves(c); return;
    default: break;
    }
    for (int y = y0; y < y1; y++) {
        switch (f98_th->background) {
        case F98_BG_DOTS:
            if (y % (5 * U) < U)
                f98_gfx_comb(2 * U, y, 1, 5 * U, U, c);
            break;
        case F98_BG_SCANLINES:
            if (y % (U + 1) == 0)
                f98_gfx_fill(0, y, F98_W, 1, c);
            break;
        case F98_BG_CHECKER:
            f98_gfx_comb((y / U & 1) * U, y, 1, 2 * U, U, c);
            break;
        case F98_BG_STRIPES: f98_gfx_comb(-y, y, 1, 12 * U, 6 * U, c); break;
        case F98_BG_GRID:
            if (y % (8 * U) == 0)
                f98_gfx_fill(0, y, F98_W, 1, c);
            f98_gfx_comb(0, y, 1, 8 * U, 1, c);
            break;
        case F98_BG_HATCH: f98_gfx_comb(y, y, 1, 4 * U, U, c); break;
        case F98_BG_LCD:
            if (y % (2 * U) == 0)
                f98_gfx_fill(0, y, F98_W, 1, c);
            f98_gfx_comb(0, y, 1, 2 * U, 1, c);
            break;
        default: return;
        }
    }
}

/* ---- Panels --------------------------------------------------------------- */

static void corners(int x, int y, int w, int h, int len, int t, uint16_t c)
{
    for (int i = 0; i < 4; i++) {
        int right = i & 1, low = i >> 1;
        f98_gfx_fill(right ? x + w - len : x, low ? y + h - t : y, len, t, c);
        f98_gfx_fill(right ? x + w - t : x, low ? y + h - len : y, t, len, c);
    }
}

/* Cut corners at the upper left and lower right, and two thin angled lines. */
static void visor(int x, int y, int w, int h, uint16_t panel, uint16_t c)
{
    int cut = 3 * U;
    for (int i = 0; i < h; i++) {
        int l = i < cut ? cut - i : 0, r = i >= h - cut ? cut - (h - 1 - i) : 0;
        f98_gfx_fill(x + l, y + i, w - l - r, 1, panel);
        if (i < h / 2 + cut)
            f98_gfx_fill(x + l, y + i, 1, 1, c);
        if (i >= h / 2 - cut)
            f98_gfx_fill(x + w - 1 - r, y + i, 1, 1, c);
    }
    w -= cut;
    cut = h < 7 * U + 5 ? cut : w / 3; /* short lines where text is close */
    f98_gfx_fill(x + 3 * U, y, cut, 1, c);
    f98_gfx_fill(x + w - cut, y + h - 1, cut, 1, c);
}

/* Ends rounded with a radius r; h is at least 2 * r. */
static void capsule(int x, int y, int w, int h, int r, uint16_t c)
{
    f98_gfx_fill(x, y + r, w, h - 2 * r, c);
    for (int i = 0, n = -1; i < r; i++) { /* from the ends to the middle */
        int d = 2 * (r - i) - 1;
        n = half_width(n, 1024, 4 * r * r - d * d);
        f98_gfx_fill(x + r - n, y + i, w - 2 * (r - n), 1, c);
        f98_gfx_fill(x + r - n, y + h - 1 - i, w - 2 * (r - n), 1, c);
    }
}

/* Frame of a selected tile: the outline in the accent colour, heavier at the corners. */
static void marked(int x, int y, int w, int h)
{
    const f98_theme_t *t = f98_th;
    f98_gfx_fill(x + 1, y + 1, w - 2, h - 2, t->accent);
    f98_gfx_fill(x + 1 + U, y + 1 + U, w - 2 - 2 * U, h - 2 - 2 * U, t->sel_bg);
    corners(x, y, w, h, 3 * U, 1 + U, t->sel_text);
}

/* A box with an edge on the right and below only. */
static void reply_box(int x, int y, int w, int h, int t, uint16_t c)
{
    f98_gfx_fill(x, y, w, h, f98_th->border);
    f98_gfx_fill(x, y, w - t, h - t, c);
}

/* Rounded bar: light at the top, a step in the middle, `shade` darker below. */
static void gloss(int x, int y, int w, int h, uint16_t c, int shade)
{
    static const uint8_t inset[4] = {4, 2, 1, 1};
    for (int i = 0; i < h; i++) {
        if (!f98_gfx_visible(x, y + i, w, 1))
            continue;
        int low = i < h - 1 - i ? i : h - 1 - i, in = low < 4 ? inset[low] * U / 2 : 0;
        bool top = 2 * i < h;
        int tone = i == 1 ? 110 : top ? 40 - 2 * i : shade + h / 2 - i;
        f98_gfx_fill(x + in, y + i, w - 2 * in, 1, f98_mix(c, top ? 0xFFFF : 0, tone > 0 ? tone : 0));
    }
}

void f98_ui_rule(int y)
{
    f98_gfx_fill(0, y - 1, F98_W, U + 2, CYAN_PALE);
    f98_gfx_fill(0, y, F98_W, U, CYAN);
}

/* White tile with a thin outline, or lit with a halo. */
static void tile(int x, int y, int w, int h, bool lit)
{
    const f98_theme_t *t = f98_th;
    const uint16_t c[] = {CYAN_PALE, CYAN, CYAN_PALE, t->sel_bg, t->border, t->panel};
    for (int i = lit ? 0 : 4, r = 2 * U + 1, end = lit ? 4 : 6; i < end; i++, r--) {
        if (U == 1 && i == 2) /* a thinner halo */
            i++;
        f98_gfx_round(x, y, w, h, r, c[i]);
        x++;
        y++;
        w -= 2;
        h -= 2;
    }
}

static void mist_panel(int x, int y, int w, int h, uint16_t c)
{
    f98_gfx_fill(x, y, w, h, f98_th->panel);
    f98_gfx_fill(x, y, w, 1, c);
    for (int i = 1, a = 220; i < h; i++, a = a > 60 ? a - 4 / U : a) {
        f98_gfx_tint(x, y + i, 1, c, a);
        f98_gfx_tint(x + w - 1, y + i, 1, c, a);
    }
}

void f98_ui_panel(int x, int y, int w, int h)
{
    const f98_theme_t *t = f98_th;
    switch (t->frame) {
    case F98_FRAME_FLAT: f98_gfx_round(x, y, w, h, U, t->panel); break;
    case F98_FRAME_ROUND:
        f98_gfx_round(x, y, w, h, 2 + U, t->border);
        f98_gfx_round(x + 1, y + 1, w - 2, h - 2, 1 + U, t->panel);
        break;
    case F98_FRAME_BRACKET:
        f98_gfx_fill(x, y, w, h, t->panel);
        corners(x, y, w, h, 4 * U, U, t->border);
        break;
    case F98_FRAME_DOUBLE:
        f98_gfx_fill(x, y, w, h, t->panel);
        f98_gfx_box(x, y, w, h, 1, t->border);
        f98_gfx_box(x + 2, y + 2, w - 4, h - 4, 1, f98_mix(t->panel, t->border, 110));
        break;
    case F98_FRAME_THICK:
        f98_gfx_fill(x, y, w, h, t->panel);
        f98_gfx_box(x, y, w, h, U, t->border);
        break;
    case F98_FRAME_NOTCH:
        f98_gfx_fill(x + U, y, w - 2 * U, h, t->border);
        f98_gfx_fill(x, y + U, w, h - 2 * U, t->border);
        f98_gfx_fill(x + U, y + U, w - 2 * U, h - 2 * U, t->panel);
        break;
    case F98_FRAME_TICKS:
        f98_gfx_fill(x, y, w, h, t->panel);
        f98_gfx_box(x, y, w, h, 1, f98_mix(t->panel, t->border, 120));
        corners(x, y, w, h, 3 * U, U, t->border);
        break;
    case F98_FRAME_VISOR: visor(x, y, w, h, t->panel, t->border); break;
    case F98_FRAME_REPLY: reply_box(x, y, w, h, U, t->panel); break;
    case F98_FRAME_GLOSS:
        f98_gfx_round(x, y, w, h, 3 + U, t->border);
        gloss(x + 1, y + 1, w - 2, h - 2, t->panel, 24);
        break;
    case F98_FRAME_CAPSULE:
        capsule(x, y, w, h, 5 * U, t->border);
        capsule(x + 1, y + 1, w - 2, h - 2, 5 * U - 1, t->panel);
        break;
    case F98_FRAME_TILE: tile(x, y, w, h, false); break;
    case F98_FRAME_PANE:
        f98_gfx_round(x, y, w, h, U, t->border);
        f98_gfx_round(x + 1, y + 1, w - 2, h - 2, U - 1, t->panel);
        break;
    case F98_FRAME_MIST: mist_panel(x, y, w, h, t->border); break;
    case F98_FRAME_SILK:
        f98_gfx_fill(x, y, w, h, t->border);
        f98_gfx_fill(x, y + 1, w, h - 2, t->panel);
        break;
    }
}

void f98_ui_text_center(int x, int w, int y, const char *s, uint8_t font, uint16_t c)
{
    int tw = f98_gfx_text_w(s, font);
    int off = tw < w ? (w - tw) / 2 : 0;
    f98_gfx_text_fit(x + off, y, w, s, font, c);
}

/* "/Menu/" and "[1/15]" */
static void board_title(const char *title, const char *right)
{
    const f98_theme_t *t = f98_th;
    int y = (F98_TITLE_H - 3 * U - f98_gfx_text_h(t->title_font)) / 2;
    int x = f98_gfx_text(4 * U, y, "/", t->title_font, t->accent);
    x = f98_gfx_text(x, y, title, t->title_font, t->accent);
    f98_gfx_text(x, y, "/", t->title_font, t->accent);
    if (right) {
        x = F98_W - 4 * U - f98_gfx_text_w("[]", t->font) - f98_gfx_text_w(right, t->font);
        x = f98_gfx_text(x, y, "[", t->font, t->text);
        x = f98_gfx_text(x, y, right, t->font, t->accent2);
        f98_gfx_text(x, y, "]", t->font, t->text);
    }
    f98_gfx_fill(2 * U, F98_TITLE_H - 2, F98_W - 4 * U, 1, t->border);
}

void f98_ui_categories(int lit, const char *name, const char *right)
{
    static const uint8_t icon[] = {F98_ICON_SUN, F98_ICON_SCREEN, F98_ICON_WINDOW, F98_ICON_PAD,
                                   F98_ICON_INFO};
    const f98_theme_t *t = f98_th;
    const int y = (F98_TITLE_H - 3 * U - f98_gfx_text_h(t->font)) / 2;
    int x = 2 * U;
    if (!f98_gfx_visible(0, 0, F98_W, F98_TITLE_H))
        return;
    for (int i = 0; i < 5; i++) {
        bool on = i == lit;
        f98_gfx_icon(x, y, icon[i], t->font, on ? t->accent : t->sel_bg);
        x += F98_ICON + 2 * U;
        if (on)
            x = f98_gfx_text(x, y, name, t->font, t->accent) + 3 * U;
    }
    if (right)
        f98_gfx_text(F98_W - 3 * U - f98_gfx_text_w(right, t->font), y, right, t->font, t->dim);
}

void f98_ui_title(const char *title, const char *right)
{
    const f98_theme_t *t = f98_th;
    if (!f98_gfx_visible(0, 0, F98_W, F98_TITLE_H))
        return;
    if (t->frame == F98_FRAME_REPLY) {
        board_title(title, right);
        return;
    }
    if (t->frame == F98_FRAME_PANE) {
        f98_gfx_fill(0, 0, F98_W, F98_TITLE_H - 2 * U, t->panel);
        f98_gfx_fill(0, 0, 2 * U, F98_TITLE_H - 2 * U, t->accent);
    }
    int cap = f98_gfx_text_h(t->title_font);
    int y = (F98_TITLE_H - 3 * U - cap) / 2; /* room for descenders */
    int m = F98_BLADES ? 16 * U : 4 * U;
    int rw = right ? f98_gfx_text_w(right, t->font) + m : 0;
    f98_gfx_text_fit(m, y, F98_W - m - 4 * U - rw, title, t->title_font, ink());
    if (right)
        f98_ui_label(F98_W - rw, y, right, t->font, t->dim);
    switch (t->frame) {
    case F98_FRAME_DOUBLE:
        f98_gfx_fill(0, F98_TITLE_H - 3, F98_W, 1, t->border);
        f98_gfx_fill(0, F98_TITLE_H - 1, F98_W, 1, t->accent2);
        break;
    case F98_FRAME_BRACKET: f98_gfx_comb(0, F98_TITLE_H - 2, 1, 4, 2, t->dim); break;
    case F98_FRAME_GLOSS: break;
    case F98_FRAME_TILE:
        f98_ui_rule(F98_TITLE_H - 1 - U);
        break;
    case F98_FRAME_PANE: f98_gfx_fill(0, F98_TITLE_H - 2 * U, F98_W, 1, t->border); break;
    case F98_FRAME_THICK:
    case F98_FRAME_NOTCH: f98_gfx_fill(0, F98_TITLE_H - 1 - U, F98_W, U, t->border); break;
    default: f98_gfx_fill(4 * U, F98_TITLE_H - 2, F98_W - 8 * U, 1, t->border); break;
    }
}

/* ---- Lists ----------------------------------------------------------------- */

static void trail(int x, int y, int w, int h)
{
    const f98_theme_t *t = f98_th;
    f98_gfx_fill(x, y, w, h, t->panel);
    y += h - 1;
    for (int i = 0; i < 16; i++) { /* the glow above it, then the trail itself */
        int part = (w + 15) / 16, px = x + i * part;
        if (px + part > x + w)
            part = x + w - px;
        for (int k = 1; k < h / 2; k++)
            f98_gfx_tint(px, y - k, part, t->accent2, (15 - i) * (h / 2 - k) * 8 / h);
        f98_gfx_tint(px, y, part, t->accent, 250 - i * 14);
    }
    f98_gfx_fill(x, y - U / 2, 2 * U, U, t->sel_text);
}

/* Light from the middle of the row outwards, weaker to the right. */
static void shine(int x, int y, int w, int h)
{
    const uint16_t c = f98_th->sel_bg;
    for (int i = 0, a = 0xD000, s = a / w; i < w; i++, a -= s) {
        int step = a / (h / 2);
        f98_gfx_light(x + i, y, h / 2, c, 0, step);
        f98_gfx_light(x + i, y + h / 2, h / 2, c, a, -step);
    }
}

void f98_ui_row(int y, int w, const f98_row_t *r)
{
    const f98_theme_t *t = f98_th;
    const int h = F98_ROW_H, x = F98_BLADES ? 10 * U : 2 * U;
    uint16_t text = t->text, value = t->dim, icon_c = ink();
    int icon = r->icon, lead = 0, lift = 0;

    if (!f98_gfx_visible(0, y, w, h))
        return;
    f98_ui_shade(y, h, F98_SHADE);
    w = (F98_BLADES ? F98_W : w) - 2 * x;
    if (t->select == F98_SEL_REPLY) {
        reply_box(x, y, w, h - 1, 1, r->selected ? t->sel_bg : t->panel);
        if (!r->faded)
            value = t->accent2;
        y -= U - 1; /* clear of the lower edge */
        lift = 1;
    }
    if (t->select == F98_SEL_GLOW) {
        const int ch = h - U, cy = y + U / 2, cr = ch / 2;
        capsule(x, cy, w, ch, cr, glow[r->selected ? 14 : 7]);
        capsule(x + 1, cy + 1, w - 2, ch - 2, cr - 1, r->selected ? t->sel_bg : t->panel);
        if (r->selected) {
            f98_gfx_fill(x + cr, cy + 1, w - 2 * cr, U, glow[13]);
            f98_gfx_fill(x + cr, cy + ch - 1 - U, w - 2 * cr, U, glow[10]);
        }
    }
    if (t->select == F98_SEL_HALO) {
        int in = r->selected ? 0 : U - 1;
        tile(x + in, y + in, w - 2 * in, h - 1 - in + (r->selected && U > 1), r->selected);
        lift = U - 1;
    }
    if (t->select == F98_SEL_MARKS && !r->selected) {
        f98_ui_panel(x, y + 1, w, h - 2);
        if (icon)
            f98_gfx_fill(x + U, y + 1 + U, F98_ICON + 6 * U, h - 2 - 2 * U, t->sel_bg);
    }
    if (r->selected) {
        text = value = icon_c = t->sel_text;
        switch (t->select) {
        case F98_SEL_FILL: f98_gfx_fill(x, y, w, h, t->sel_bg); break;
        case F98_SEL_PILL: f98_gfx_round(x, y, w, h, 3 + U, t->sel_bg); break;
        case F98_SEL_BAR:
            f98_gfx_fill(x, y, w, h, t->sel_bg);
            f98_gfx_fill(x, y, U, h, t->accent);
            icon_c = t->accent;
            break;
        case F98_SEL_CARET:
            f98_gfx_fill(x, y, w, h, t->sel_bg);
            break;
        case F98_SEL_OUTLINE:
            f98_gfx_fill(x, y, w, h, t->sel_bg);
            f98_gfx_box(x, y, w, h, 1, t->accent);
            icon_c = value = t->accent;
            break;
        case F98_SEL_PLATE:
            visor(x, y, w, h, t->sel_bg, t->accent2);
            icon_c = value = t->accent2;
            break;
        case F98_SEL_REPLY:
            value = t->accent2;
            if (!icon) /* a quoted line */
                text = icon_c = t->good;
            break;
        case F98_SEL_GLOSS: gloss(x, y, w, h, accent(), 72); break;
        case F98_SEL_MARKS:
            marked(x, y, w, h);
            icon_c = t->accent;
            break;
        case F98_SEL_TRAIL:
            trail(x, y, w, h);
            icon_c = value = t->accent;
            break;
        case F98_SEL_SHINE: shine(x, y, w, h); break;
        }
    } else if (r->faded) {
        text = icon_c = t->dim;
    }
    int tx = x + 4 * U, ty = y - lift + (h - f98_gfx_text_h(t->font)) / 2;
    int end = x + w - 4 * U;
    if (icon) {
        f98_gfx_icon(tx, y + (h - F98_ICON) / 2, icon, t->font, icon_c);
        tx += F98_ICON + 4 * U;
    } else if (t->select == F98_SEL_CARET || t->select == F98_SEL_REPLY) {
        lead = f98_gfx_text_w(t->select == F98_SEL_REPLY ? ">" : "> ", t->font) + U;
        if (r->selected)
            f98_gfx_text(tx, ty, ">", t->font, text);
        tx += lead;
    }
    if (r->value_icon) {
        end -= F98_ICON;
        f98_gfx_icon(end, y + (h - F98_ICON) / 2, r->value_icon, t->font, icon_c);
        end -= 3 * U;
    }
    if (r->swatch) {
        int s = 4 * U;
        end -= 4 * s;
        f98_gfx_box(end - 1, y + (h - 8 * U) / 2 - 1, 4 * s + 2, 8 * U + 2, 1,
                    r->selected ? t->sel_text : t->border);
        for (int i = 0; i < 4; i++)
            f98_gfx_fill(end + i * s, y + (h - 8 * U) / 2, s, 8 * U, r->swatch[i]);
        end -= 4 * U;
    }
    int lw = f98_gfx_text_w(r->label, t->font);
    if (r->value) {
        int vw = f98_gfx_text_w(r->value, t->font);
        int room = end - tx - lw - 4 * U;
        if (vw > room && !r->swatch)
            vw = room;
        if (vw <= room) { /* a swatch says enough without its name */
            f98_gfx_text_fit(end - vw, ty, vw, r->value, t->font, value);
            end -= vw + 4 * U;
        }
    }
    uint8_t font = t->font;
    if (r->selected && t->select == F98_SEL_SHINE)
        font |= F98_FONT_BOLD;
    f98_gfx_text_fit(tx, ty, end - tx, r->label, font, text);
}

void f98_ui_scrollbar(int y, int h, int top, int shown, int count)
{
    int len = h * shown / count, pos = y + h * top / count;
    if (F98_BLADES) /* no place for it; the title shows the position */
        return;
    f98_gfx_fill(F98_W - 2 * U, y, U, h, f98_mix(f98_th->bg_top, f98_th->border, 110));
    f98_gfx_fill(F98_W - 2 * U, pos, U, len, f98_th->accent);
}

/* ---- Clock ----------------------------------------------------------------- */

static void segment_bar(int x, int y, int len, int t, bool vertical, uint16_t c)
{
    /* A bar with pointed ends, made of t lines. */
    for (int i = 0; i < t; i++) {
        int in = i < t / 2 ? t / 2 - i : i - t / 2;
        if (vertical)
            f98_gfx_fill(x + i, y + in, 1, len - 2 * in, c);
        else
            f98_gfx_fill(x + in, y + i, len - 2 * in, 1, c);
    }
}

static void digit_segments(int x, int y, int d)
{
    static const uint8_t on[10] = {0x77, 0x24, 0x5D, 0x6D, 0x2E, 0x6B, 0x7B, 0x25, 0x7F, 0x6F};
    /* Bits: 0 top, 1 upper left, 2 upper right, 3 middle, 4 lower left,
     * 5 lower right, 6 bottom. */
    const int w = F98_DIGIT_W, h = F98_DIGIT_H, t = F98_S == 2 ? 7 : 5;
    const int half = (h - t) / 2;
    int mask = d >= 0 ? on[d] : d == -2 ? 0x08 : 0;
    for (int pass = 0; pass < 2; pass++) { /* unlit segments first */
        for (int s = 0; s < 7; s++) {
            bool lit = (mask >> s) & 1;
            if (lit != (pass == 1))
                continue;
            uint16_t c = lit ? f98_th->clock_top : f98_th->clock_ghost;
            if (s % 3 == 0)
                segment_bar(x + 2, y + half * (s / 3), w - 4, t, false, c);
            else
                segment_bar((s % 3 == 1) ? x : x + w - t, y + t / 2 + 1 + (s > 3 ? half : 0),
                            half - 2, t, true, c);
        }
    }
}

static void digit_cells(int x, int y, int d, bool matrix)
{
    const f98_face_t *f = &f98_faces[matrix ? F98_FACE_SANS : F98_FACE_ARCADE];
    int cols = matrix ? 5 : 6;
    int sx = F98_DIGIT_W / cols, sy = F98_DIGIT_H / 7;
    char ch = d >= 0 ? (char)('0' + d) : d == -2 ? '-' : ' ';
    const uint8_t *b = f->bits + (ch - f->first) * f->rows;
    int shift = matrix && f->widths[ch - f->first] < 5 ? 1 : 0; /* centre the narrow "1" */
    x += (F98_DIGIT_W - cols * sx) / 2;
    y += (F98_DIGIT_H - 7 * sy) / 2;
    for (int r = 0; r < 7; r++) {
        int bits = b[r] >> shift;
        for (int i = 0; i < cols; i++) {
            bool lit = (bits >> (7 - i)) & 1;
            if (matrix)
                f98_gfx_fill(x + i * sx, y + r * sy, sx - 1, sy - 1,
                             lit ? f98_th->clock_top : f98_th->clock_ghost);
            else if (lit)
                f98_gfx_fill(x + i * sx, y + r * sy, sx, sy, f98_th->clock_top);
        }
    }
}

void f98_ui_digit(int x, int y, int d)
{
    const f98_theme_t *t = f98_th;
    switch (t->clock) {
    case F98_CLOCK_SEGMENT: digit_segments(x, y, d); break;
    case F98_CLOCK_PIXEL: digit_cells(x, y, d, false); break;
    case F98_CLOCK_MATRIX: digit_cells(x, y, d, true); break;
    default:
        if (d >= 0 && t->background == F98_BG_CORE && !F98_WIDE) /* a dark outline before the core */
            for (int i = 0; i < 4; i++)
                f98_gfx_digit(x + (i & 2) - 1, y + (i & 1) * 2 - 1, d, true, glow[2], glow[2]);
        if (d >= 0)
            f98_gfx_digit(x, y, d, t->clock == F98_CLOCK_BOLD, t->clock_top, t->clock_bottom);
        else if (d == -2)
            f98_gfx_round(x + 4 * U, y + F98_DIGIT_H / 2 - U, F98_DIGIT_W - 8 * U, 2 * U, 1,
                          t->dim);
        break;
    }
}

void f98_ui_clock(int x, int y, const int8_t digit[4], bool colon)
{
    const f98_theme_t *t = f98_th;
    if (!f98_gfx_visible(x - 1, y - 1, F98_CLOCK_W + 2, F98_DIGIT_H + 2))
        return;
    for (int i = 0; i < 4; i++) {
        f98_ui_digit(x, y, digit[i]);
        x += F98_DIGIT_W + F98_DIGIT_GAP;
        if (i == 1) {
            int s = t->clock == F98_CLOCK_THIN ? U + 2 : 3 * U;
            int cx = x + (F98_COLON_W - F98_DIGIT_GAP - s) / 2;
            uint16_t c = colon ? f98_mix(t->clock_top, t->clock_bottom, 128) : t->clock_ghost;
            int r = t->clock <= F98_CLOCK_BOLD ? (s >= 5 ? 2 : 1) : 0;
            if (colon || c) {
                f98_gfx_round(cx, y + F98_DIGIT_H * 32 / 100 - s / 2, s, s, r, c);
                f98_gfx_round(cx, y + F98_DIGIT_H * 68 / 100 - s / 2, s, s, r, c);
            }
            x += F98_COLON_W;
        }
    }
}

/* ---- Small parts ------------------------------------------------------------ */

/* Five slanted segments in a thin frame, like the bar of an energy shield. */
static void shield_bar(int x, int y, uint8_t percent, bool charging, uint16_t c)
{
    const f98_theme_t *t = f98_th;
    const int h = 7 * U, w = 10 * U + 1;
    uint16_t off = f98_mix(t->bg_top, t->border, 90);
    int lit = charging ? 0 : (percent + 19) / 20;
    for (int i = 0; i < h; i++) {
        int sx = x + (h - 1 - i) / 4 * (U - 1); /* upright on small screens */
        bool end = i == 0 || i == h - 1;
        f98_gfx_fill(sx, y + i, end ? w + U : 1, 1, t->border);
        f98_gfx_fill(sx + w + U - 1, y + i, 1, 1, t->border);
        if (i >= U + 1 && i < h - U - 1)
            for (int k = 0; k < 5; k++)
                f98_gfx_fill(sx + U + k * 2 * U, y + i, 2 * U - 1, 1, k < lit ? c : off);
    }
    if (charging)
        f98_gfx_icon(x + 2 * U, y, F98_ICON_BOLT, t->font, t->accent2);
}

void f98_ui_battery(int x, int y, uint8_t percent, bool charging)
{
    const f98_theme_t *t = f98_th;
    const int w = 11 * U, h = 7 * U;
    uint16_t c = percent > 40 ? t->good : percent > 15 ? t->warn : t->bad;
    if (t->frame == F98_FRAME_VISOR) {
        shield_bar(x, y, percent, charging, c);
        return;
    }
    f98_gfx_box(x, y, w, h, U, t->text);
    f98_gfx_fill(x + w, y + 2 * U, U, h - 4 * U, t->text);
    int room = w - 4 * U, fill = (percent * room + 99) / 100;
    if (charging) {
        f98_gfx_icon(x + (w - F98_ICON) / 2, y, F98_ICON_BOLT, t->font, t->text);
        return;
    }
    f98_gfx_fill(x + 2 * U, y + 2 * U, fill, h - 4 * U, c);
}

void f98_ui_tracker(int x, int y, int r)
{
    const f98_theme_t *t = f98_th;
    if (!f98_gfx_visible(x - r, y - r, 2 * r + 1, 2 * r + 1))
        return;
    for (int dy = -r; dy <= r; dy++) {
        for (int dx = -r; dx <= r; dx++) {
            int d = dx * dx + dy * dy - r * r, side = dx < 0 ? -dx : dx;
            if (d > r)
                continue;
            int tone = d > -r ? 255 : d > -2 * r ? 0 : side < -dy ? 110 : 45;
            if (d > r / 2 - r * r * 3 / 4 && d < r - r * r * 3 / 4)
                tone = 150;
            f98_gfx_pixel(x + dx, y + dy, f98_mix(t->panel, t->border, tone));
        }
    }
    f98_gfx_fill(x, y, U, U, t->accent);
    f98_gfx_fill(x - r / 2, y - r / 2, U, U, t->accent2);
    f98_gfx_fill(x + r / 3, y - r * 2 / 3, U, U, t->bad);
}

void f98_ui_hand(int tick, int len, int *dx, int *dy)
{
    static const uint8_t sine[16] = {0,  13, 27,  40,  52,  64,  75,  86,
                                     95, 104, 111, 117, 122, 125, 127, 128};
    int q = 0, k = tick;
    for (; k >= 15; k -= 15)
        q++;
    int a = (sine[k] * len + 64) >> 7, b = (sine[15 - k] * len + 64) >> 7;
    int x = q & 1 ? b : a, y = q & 1 ? a : -b; /* a quarter turn: x = -y, y = x */
    *dx = q & 2 ? -x : x;
    *dy = q & 2 ? -y : y;
}

/* A line of dots, w pixels wide, from `from` to `to` pixels off the centre. */
static void hand(int x, int y, int tick, int from, int to, int w, uint16_t c)
{
    int dx, dy;
    f98_ui_hand(tick, 128, &dx, &dy);
    for (; from <= to; from++)
        f98_gfx_fill(x + ((dx * from + 64) >> 7) - w / 2, y + ((dy * from + 64) >> 7) - w / 2, w,
                     w, c);
}

void f98_ui_dial(int x, int y, int r, int hour, int minute)
{
    const f98_theme_t *t = f98_th;
    if (!f98_gfx_visible(x - r, y - r, 2 * r + 1, 2 * r + 1))
        return;
    capsule(x - r, y - r, 2 * r + 1, 2 * r + 1, r, t->border);
    r--;
    capsule(x - r, y - r, 2 * r + 1, 2 * r + 1, r, t->panel);
    for (int i = 0; i < 60; i += 5)
        hand(x, y, i, r - 3, r - 3, i % 15 ? 1 : 3, t->accent);
    if (hour >= 0) {
        hand(x, y, hour % 12 * 5 + minute / 12, 0, r / 2, 1 + r / 11, t->text);
        hand(x, y, minute, 0, r - 7, 1 + r / 20, t->accent);
    }
    hand(x, y, 0, 0, 0, 3, t->accent2);
}

void f98_ui_calendar(int x, int y, int first, int days, int today)
{
    const f98_theme_t *t = f98_th;
    const int step = F98_S == 2 ? 6 : 4, in = (F98_CAL_COL - 2 * step) / 2 + 1;
    const uint8_t font = F98_S == 2 ? F98_FACE_SANS | F98_FONT_MONO : F98_FACE_TINY;
    if (!f98_gfx_visible(x, y, F98_CAL_W, F98_CAL_H))
        return;
    f98_ui_panel(x, y, F98_CAL_W, F98_CAL_H);
    f98_gfx_fill(x + 1, y + 1, F98_CAL_W - 2, F98_CAL_ROW, t->sel_bg);
    x += 3;
    y += 2;
    for (int d = -6, col = 0; d <= days; d++) { /* the names, then the days */
        int cx = x + col * F98_CAL_COL;
        uint16_t c = col == 0 ? t->bad : col == 6 ? t->accent : t->text;
        if (d > 0 && d == today) {
            f98_gfx_fill(cx, y - 1, F98_CAL_COL - 1, F98_CAL_ROW + 1, t->accent2);
            c = t->panel;
        }
        if (d >= 10)
            f98_gfx_glyph(cx + in, y, (char)('0' + d / 10), font, 1, c);
        f98_gfx_glyph(cx + in + (d > 0 ? step : step / 2), y,
                      d > 0 ? (char)('0' + d % 10) : "SMTWTFS"[col], font, 1, c);
        if (++col == 7) {
            col = d ? 0 : first;
            y += F98_CAL_ROW;
        }
    }
}

void f98_ui_chip(int x, int y, int w, int h, const char *text, bool on)
{
    const f98_theme_t *t = f98_th;
    uint8_t font = F98_FACE_TINY;
    int ty = y + (h - f98_gfx_text_h(font)) / 2;
    int r = t->frame == F98_FRAME_ROUND || t->frame == F98_FRAME_GLOSS || t->frame == F98_FRAME_TILE
                ? 1 + U
                : t->frame == F98_FRAME_FLAT ? 1 : 0;
    if (t->frame == F98_FRAME_CAPSULE)
        r = 3 + U;
    if (!f98_gfx_visible(x, y, w, h))
        return;
    if (on) {
        f98_gfx_round(x, y, w, h, r, t->accent);
        /* The darkest or lightest of the theme's colours, whichever shows. */
        f98_ui_text_center(x, w, ty, text, font, t->select == F98_SEL_BAR ? t->bg_bottom
                           : t->select == F98_SEL_OUTLINE                 ? t->bg_top
                           : t->select == F98_SEL_CARET                   ? t->sel_text
                                                                          : t->panel);
    } else {
        f98_gfx_round(x, y, w, h, r, f98_mix(t->panel, t->border, 110));
        f98_gfx_round(x + 1, y + 1, w - 2, h - 2, r ? r - 1 : 0, t->panel);
        f98_ui_text_center(x, w, ty, text, font, t->dim);
    }
}

void f98_ui_preview(int x, int y, int w, int h, const uint8_t *settings, uint16_t phase)
{
    const int pitch = F98_S == 2 ? 8 : 6, n = (w + U) / pitch;
    if (!f98_gfx_visible(x, y, w, h))
        return;
    for (int i = 0; i < n; i++) {
        /* Dark keycap edge so that unlit cells and light themes still work. */
        int cx = x + i * pitch;
        f98_gfx_round(cx, y, pitch - U, h, 1, f98_mix(f98_th->text, 0, 200));
        f98_gfx_fill(cx + 1, y + 1, pitch - U - 2, h - 2, f98_preview_cell(settings, i, n, phase));
    }
}

void f98_ui_slider(int x, int y, int w, int h, int value, int steps)
{
    const f98_theme_t *t = f98_th;
    int gap = 2 * U, cell = (w - gap * (steps - 1)) / steps;
    if (t->frame == F98_FRAME_CAPSULE || t->frame == F98_FRAME_TILE || t->frame == F98_FRAME_PANE)
        f98_ui_panel(x - 5 * U, y - 3 * U, w + 10 * U, h + 8 * U);
    for (int i = 0; i < steps; i++) {
        int sx = x + i * (cell + gap), bar = h * (i + 2) / (steps + 1);
        if (i < value)
            f98_gfx_fill(sx, y + h - bar, cell, bar, accent());
        else
            f98_gfx_box(sx, y + h - bar, cell, bar, U, t->dim);
    }
}

/* ---- Dialog and toast --------------------------------------------------------- */

#define DIALOG_W (F98_S == 2 ? 200 : 112)
#define OPTION_H (F98_S == 2 ? 20 : 13)
#define HEAD_H (F98_S == 2 ? 22 : 15)
#define LINE_H (F98_S == 2 ? 21 : 13)

static int dialog_h(const f98_dialog_t *d)
{
    return HEAD_H + (d->line ? LINE_H : 0) + d->count * OPTION_H + 3 * U;
}

void f98_ui_dialog(const f98_dialog_t *d)
{
    const f98_theme_t *t = f98_th;
    int h = dialog_h(d), x = (F98_W - DIALOG_W) / 2, y = (F98_H - h) / 2;
    if (!f98_gfx_visible(x, y, DIALOG_W, h))
        return;
    f98_ui_panel(x, y, DIALOG_W, h);
    if (t->frame == F98_FRAME_FLAT || t->frame == F98_FRAME_BRACKET || t->frame == F98_FRAME_REPLY)
        f98_gfx_box(x, y, DIALOG_W, h, 1, t->border);
    const bool bar = t->frame == F98_FRAME_PANE; /* the heading is a coloured bar */
    if (bar)
        f98_gfx_round(x + 1, y + 1, DIALOG_W - 2, HEAD_H - U, U - 1, t->accent);
    f98_ui_text_center(x + 4 * U, DIALOG_W - 8 * U,
                       y + (bar ? 0 : U) + (HEAD_H - f98_gfx_text_h(t->title_font)) / 2, d->title,
                       t->title_font, bar ? t->panel : ink());
    y += HEAD_H;
    if (d->line) {
        f98_ui_text_center(x + 4 * U, DIALOG_W - 8 * U, y + U, d->line, t->font,
                           t->text);
        y += LINE_H;
    }
    for (int i = 0; i < d->count; i++, y += OPTION_H) {
        bool sel = i == d->sel;
        if (sel && t->select == F98_SEL_GLOSS)
            gloss(x + 6 * U, y, DIALOG_W - 12 * U, OPTION_H, accent(), 72);
        else if (sel && t->select == F98_SEL_HALO)
            tile(x + 6 * U, y, DIALOG_W - 12 * U, OPTION_H, true);
        else if (sel && t->select == F98_SEL_MARKS)
            marked(x + 6 * U, y, DIALOG_W - 12 * U, OPTION_H);
        else if (sel)
            f98_gfx_round(x + 6 * U, y, DIALOG_W - 12 * U, OPTION_H,
                          t->select == F98_SEL_PILL || t->select == F98_SEL_GLOW ? 3 + U : 0,
                          t->sel_bg);
        if (sel && (t->select == F98_SEL_OUTLINE || t->select == F98_SEL_BAR))
            f98_gfx_box(x + 6 * U, y, DIALOG_W - 12 * U, OPTION_H, 1, t->accent);
        f98_ui_text_center(x + 8 * U, DIALOG_W - 16 * U, y + (OPTION_H - 7 * U) / 2, d->options[i],
                           t->font, sel ? t->sel_text : t->text);
    }
}

void f98_ui_dialog_dirty(const f98_dialog_t *d)
{
    int h = dialog_h(d);
    f98_gfx_dirty((F98_W - DIALOG_W) / 2, (F98_H - h) / 2, DIALOG_W, h);
}

#define TOAST_H (F98_S == 2 ? 24 : 16)
#define TOAST_Y (F98_H - TOAST_H - 4 * U)

void f98_ui_toast(const char *text)
{
    const f98_theme_t *t = f98_th;
    int w = f98_gfx_text_w(text, t->font) + 14 * U;
    if (w > F98_W - 4 * U)
        w = F98_W - 4 * U;
    int x = (F98_W - w) / 2;
    if (!f98_gfx_visible(x, TOAST_Y, w, TOAST_H))
        return;
    int r = t->frame == F98_FRAME_REPLY ? 0 : 1 + U;
    if (t->frame == F98_FRAME_TILE) {
        tile(x, TOAST_Y, w, TOAST_H, true);
    } else {
        f98_gfx_round(x, TOAST_Y, w, TOAST_H, r ? r + 1 : 0, t->sel_text);
        f98_gfx_round(x + U, TOAST_Y + U, w - 2 * U, TOAST_H - 2 * U, r, t->sel_bg);
    }
    f98_ui_text_center(x + 3 * U, w - 6 * U, TOAST_Y + (TOAST_H - 7 * U) / 2, text, t->font,
                       t->sel_text);
}

void f98_ui_toast_dirty(void) { f98_gfx_dirty(0, TOAST_Y, F98_W, TOAST_H); }
