/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <string.h>

#include "f98_gfx.h"

#define MAX_DIRTY 8

typedef struct {
    int16_t x0, y0, x1, y1;
} box_t;

static uint16_t strip[F98_W * F98_STRIP_ROWS];
static box_t dirty[MAX_DIRTY];
static uint8_t dirty_n;
/* The rest of the area being drawn. It is not in the list: a change in the part
 * that is done must be drawn again, and must not start the whole area again. */
static box_t now;
static int16_t now_w, now_rows;
static box_t clip;
static int16_t stride;

#ifdef F98_TEST
unsigned f98_gfx_truncated;
#endif

static int imin(int a, int b) { return a < b ? a : b; }
static int imax(int a, int b) { return a > b ? a : b; }

/* ---- Dirty areas -------------------------------------------------------- */

void f98_gfx_dirty(int x, int y, int w, int h)
{
    box_t b = {(int16_t)imax(x, 0), (int16_t)imax(y, 0), (int16_t)imin(x + w, F98_W),
               (int16_t)imin(y + h, F98_H)};
    if (b.x0 >= b.x1 || b.y0 >= b.y1)
        return;
    /* Join overlapping areas so that nothing is drawn twice, and join with
     * the last one if the list is full. */
    uint8_t i = 0;
    while (i < dirty_n) {
        box_t *d = &dirty[i];
        bool apart = b.x0 >= d->x1 || d->x0 >= b.x1 || b.y0 >= d->y1 || d->y0 >= b.y1;
        if (apart && !(dirty_n == MAX_DIRTY && i == MAX_DIRTY - 1)) {
            i++;
            continue;
        }
        b.x0 = (int16_t)imin(b.x0, d->x0);
        b.y0 = (int16_t)imin(b.y0, d->y0);
        b.x1 = (int16_t)imax(b.x1, d->x1);
        b.y1 = (int16_t)imax(b.y1, d->y1);
        dirty[i] = dirty[--dirty_n];
        i = 0;
    }
    dirty[dirty_n++] = b;
}

void f98_gfx_dirty_all(void)
{
    dirty_n = 0;
    f98_gfx_dirty(0, 0, F98_W, F98_H);
}

void f98_gfx_dirty_none(void)
{
    dirty_n = 0;
    now.y0 = now.y1;
}

bool f98_gfx_is_dirty(void) { return dirty_n != 0 || now.y0 < now.y1; }

/* The next area, if the last one is done */
static bool next_area(void)
{
    if (now.y0 >= now.y1) {
        if (!dirty_n)
            return false;
        /* The oldest first, so that no area waits for ever. */
        now = dirty[0];
        dirty_n--;
        memmove(dirty, dirty + 1, dirty_n * sizeof dirty[0]);
    }
    stride = (int16_t)(now.x1 - now.x0);
    clip = now;
    return true;
}

void f98_gfx_flush(void (*paint)(void))
{
    if (!next_area())
        return;
    if (stride != now_w) { /* divide once per width, not once per strip */
        now_w = stride;
        now_rows = (int16_t)((F98_W * F98_STRIP_ROWS) / stride);
    }
    clip.y1 = (int16_t)imin(now.y0 + now_rows, now.y1);
    now.y0 = clip.y1;
    paint();
    f98_hal_push(clip.x0, clip.y0, stride, (int16_t)(clip.y1 - clip.y0), strip);
}

void f98_gfx_flush_pairs(void (*paint)(void), int top)
{
    if (now.y0 < now.y1 ? now.y0 < top : dirty_n && dirty[0].y0 < top) {
        f98_gfx_flush(paint);
        return;
    }
    for (int n = now.y0 < now.y1 ? F98_GFX_PAIRS : 1; n && next_area() && now.y0 >= top; n--) {
        int rows = imin(2 - ((now.y0 - top) & 1), now.y1 - now.y0);
        clip.y1 = (int16_t)(now.y0 + 1);
        paint();
        if (rows == 2)
            memcpy(strip + stride, strip, (size_t)stride * sizeof strip[0]);
        f98_hal_push(now.x0, now.y0, stride, (int16_t)rows, strip);
        now.y0 = (int16_t)(now.y0 + rows);
    }
}

/* ---- Shapes -------------------------------------------------------------- */

bool f98_gfx_visible(int x, int y, int w, int h)
{
    return x < clip.x1 && y < clip.y1 && x + w > clip.x0 && y + h > clip.y0;
}

void f98_gfx_clip_rows(int *y0, int *y1)
{
    *y0 = clip.y0;
    *y1 = clip.y1;
}

uint16_t *f98_gfx_row(int y, int *x0, int *x1)
{
    *x0 = clip.x0;
    *x1 = clip.x1;
    return &strip[(y - clip.y0) * stride];
}

void f98_gfx_fill(int x, int y, int w, int h, uint16_t c)
{
    int x0 = imax(x, clip.x0), x1 = imin(x + w, clip.x1);
    int y0 = imax(y, clip.y0), y1 = imin(y + h, clip.y1);
    if (x0 >= x1)
        return;
    for (int r = y0; r < y1; r++) {
        uint16_t *p = &strip[(r - clip.y0) * stride + (x0 - clip.x0)];
        for (int n = x1 - x0; n; n--)
            *p++ = c;
    }
}

void f98_gfx_row4(int y, const uint16_t c[4])
{
    if (y < clip.y0 || y >= clip.y1)
        return;
    uint16_t *p = &strip[(y - clip.y0) * stride];
    for (int x = clip.x0; x < clip.x1; x++)
        *p++ = c[x & 3];
}

void f98_gfx_comb(int x, int y, int h, int step, int len, uint16_t c)
{
    if (y >= clip.y1 || y + h <= clip.y0)
        return;
    int d = clip.x0 - x - len + 1; /* go to the first run that is visible */
    if (d > 0)
        x += (d + step - 1) / step * step;
    else
        x -= -d / step * step;
    for (; x < clip.x1; x += step)
        f98_gfx_fill(x, y, len, h, c);
}

void f98_gfx_pixel(int x, int y, uint16_t c)
{
    if (x >= clip.x0 && x < clip.x1 && y >= clip.y0 && y < clip.y1)
        strip[(y - clip.y0) * stride + (x - clip.x0)] = c;
}

void f98_gfx_box(int x, int y, int w, int h, int t, uint16_t c)
{
    if (!f98_gfx_visible(x, y, w, h))
        return;
    f98_gfx_fill(x, y, w, t, c);
    f98_gfx_fill(x, y + h - t, w, t, c);
    f98_gfx_fill(x, y + t, t, h - 2 * t, c);
    f98_gfx_fill(x + w - t, y + t, t, h - 2 * t, c);
}

void f98_gfx_round(int x, int y, int w, int h, int r, uint16_t c)
{
    static const uint8_t inset[6][5] = {{0}, {1}, {2, 1}, {3, 1, 1}, {4, 2, 1, 1}, {5, 3, 2, 1, 1}};
    if (!f98_gfx_visible(x, y, w, h))
        return;
    for (int i = 0; i < r; i++) {
        int in = inset[r][i];
        f98_gfx_fill(x + in, y + i, w - 2 * in, 1, c);
        f98_gfx_fill(x + in, y + h - 1 - i, w - 2 * in, 1, c);
    }
    f98_gfx_fill(x, y + r, w, h - 2 * r, c);
}

/* Put a pixel with 2-bit coverage. */
static void blend(int x, int y, int cover, uint16_t c)
{
    if (!cover || x < clip.x0 || x >= clip.x1)
        return;
    uint16_t *p = &strip[(y - clip.y0) * stride + (x - clip.x0)];
    *p = cover == 3 ? c : f98_mix(*p, c, cover * 85);
}

void f98_gfx_tint(int x, int y, int w, uint16_t c, int t)
{
    const uint32_t mask = 0x07E0F81Fu; /* red, green and blue, with room between them */
    int x0 = imax(x, clip.x0), n = imin(x + w, clip.x1) - x0;
    if (n <= 0 || y < clip.y0 || y >= clip.y1)
        return;
    uint16_t *p = &strip[(y - clip.y0) * stride + (x0 - clip.x0)];
    uint32_t top = (c | (uint32_t)c << 16) & mask;
    /* 33 steps would show as bands, so every other pixel is a little ahead. */
    uint32_t k = (uint32_t)(t + (y & 1) * 2 + ((x0 ^ y) & 1) * 4) >> 3;
    uint32_t next = (uint32_t)(t + (y & 1) * 2 + (~(x0 ^ y) & 1) * 4) >> 3, sum = k + next;
    do {
        uint32_t under = (*p | (uint32_t)*p << 16) & mask;
        under = (under + ((top - under) * k >> 5)) & mask;
        *p++ = (uint16_t)(under | under >> 16);
        k = sum - k;
    } while (--n);
}

void f98_gfx_light(int x, int y, int h, uint16_t c, int a, int step)
{
    const uint32_t mask = 0x07E0F81Fu; /* the three parts, with room between them */
    int skip = clip.y0 - y;
    if (skip > 0) {
        y += skip;
        h -= skip;
        a += skip * step;
    }
    h = imin(h, clip.y1 - y);
    if (h <= 0 || x < clip.x0 || x >= clip.x1)
        return;
    uint16_t *p = &strip[(y - clip.y0) * stride + (x - clip.x0)];
    int next = (x ^ y) & 1 ? 1024 : 0; /* a checked pattern hides the steps */
    uint32_t top = (c | (uint32_t)c << 16) & mask;
    do {
        uint32_t under = (*p | (uint32_t)*p << 16) & mask;
        under = (under + ((top - under) * (uint32_t)((a + next) >> 11) >> 5)) & mask;
        *p = (uint16_t)(under | under >> 16);
        p += stride;
        a += step;
        next ^= 1024;
    } while (--h);
}

/* ---- Text ---------------------------------------------------------------- */

static int glyph_index(char ch, uint8_t font, const f98_face_t *f)
{
    uint8_t u = (uint8_t)ch;
    if (u >= 'a' && u <= 'z' && ((font & F98_FONT_CAPS) || f->last < 'z'))
        u = (uint8_t)(u - 32);
    if (u < f->first || u > f->last)
        return 0;
    return u - f->first;
}

static const f98_face_t *face_of(uint8_t font) { return &f98_faces[font & F98_FONT_FACE]; }

static bool is_smooth(uint8_t font, uint8_t scale)
{
    return scale == 2 && face_of(font)->smooth && !(font & F98_FONT_PIXEL);
}

/* Distance to the next character, in screen pixels. */
static int advance(char ch, uint8_t font, uint8_t scale)
{
    const f98_face_t *f = face_of(font);
    int bold = (font & F98_FONT_BOLD) ? (is_smooth(font, scale) ? 1 : scale) : 0;
    if (font & F98_FONT_MONO)
        return 6 * scale + bold;
    return (f->widths[glyph_index(ch, font, f)] + 1) * scale + bold;
}

static void glyph_smooth(int x, int y, int gi, uint8_t font, uint16_t c)
{
    const f98_face_t *f = face_of(font);
    int rows = f->rows * 2, st = f->smooth_stride, w = f->widths[gi] * 2;
    const uint8_t *g = f->smooth + gi * rows * st;
    int y0 = imax(clip.y0, y), y1 = imin(clip.y1, y + rows);
    for (int py = y0; py < y1; py++) {
        const uint8_t *b = g + (py - y) * st;
        int ox = x;
        if ((font & F98_FONT_SLANT) && py - y < f->cap * 2)
            ox += (f->cap * 2 - 1 - (py - y)) / 5;
        int prev = 0;
        for (int i = 0; i <= w; i++) {
            int a = i < w ? (b[i >> 2] >> (6 - 2 * (i & 3))) & 3 : 0;
            int m = (font & F98_FONT_BOLD) ? imax(a, prev) : a;
            prev = a;
            blend(ox + i, py, m, c);
        }
    }
}

int f98_gfx_glyph(int x, int y, char ch, uint8_t font, uint8_t scale, uint16_t c)
{
    const f98_face_t *f = face_of(font);
    int gi = glyph_index(ch, font, f);
    int adv = advance(ch, font, scale);
    if (!f98_gfx_visible(x, y, adv + 2 * scale, f->rows * scale))
        return x + adv;
    int w = f->widths[gi];
    int ox = x;
    if (font & F98_FONT_MONO)
        ox += ((5 - w) / 2) * scale;
    if (is_smooth(font, scale)) {
        glyph_smooth(ox, y, gi, font, c);
        return x + adv;
    }
    const uint8_t *b = &f->bits[gi * f->rows];
    for (int r = 0; r < f->rows; r++) {
        unsigned bits = (unsigned)b[r] << 1;
        if (font & F98_FONT_BOLD)
            bits |= (bits >> 1) & ~(bits << 1); /* keep one-pixel gaps open */
        int lean = (font & F98_FONT_SLANT) && r < f->cap / 2 ? scale : 0;
        /* Draw runs of set pixels at once. */
        for (int i = 0; bits & 0x1FF;) {
            int n = 0;
            while (bits & 0x100) {
                n++;
                bits <<= 1;
            }
            if (n)
                f98_gfx_fill(ox + i * scale + lean, y + r * scale, n * scale, scale, c);
            i += n + 1;
            bits <<= 1;
        }
    }
    return x + adv;
}

int f98_gfx_text(int x, int y, const char *s, uint8_t font, uint16_t c)
{
    for (; *s; s++)
        x = f98_gfx_glyph(x, y, *s, font, F98_S, c);
    return x;
}

int f98_gfx_text_w(const char *s, uint8_t font)
{
    int w = 0;
    for (; *s; s++)
        w += advance(*s, font, F98_S);
    /* No gap after the last character, but room for the lean. */
    return w ? w - F98_S + ((font & F98_FONT_SLANT) ? F98_S : 0) : 0;
}

int f98_gfx_text_h(uint8_t font) { return face_of(font)->cap * F98_S; }

void f98_gfx_text_fit(int x, int y, int max_w, const char *s, uint8_t font, uint16_t c)
{
    if (f98_gfx_text_w(s, font) <= max_w) {
        f98_gfx_text(x, y, s, font, c);
        return;
    }
#ifdef F98_TEST
    f98_gfx_truncated++;
#endif
    int limit = x + max_w - f98_gfx_text_w("..", font);
    if (limit < x)
        return;
    while (*s && x + advance(*s, font, F98_S) <= limit)
        x = f98_gfx_glyph(x, y, *s++, font, F98_S, c);
    f98_gfx_text(x, y, "..", font, c);
}

void f98_gfx_icon(int x, int y, int icon, uint8_t font, uint16_t c)
{
    f98_gfx_glyph(x, y, (char)icon, (uint8_t)(F98_FACE_ICONS | (font & F98_FONT_PIXEL)), F98_S, c);
}

void f98_gfx_digit(int x, int y, int digit, int bold, uint16_t top, uint16_t bottom)
{
    if (!f98_gfx_visible(x, y, F98_DIGIT_W, F98_DIGIT_H))
        return;
    const uint8_t *g = f98_digits[bold ? 1 : 0] + digit * F98_DIGIT_H * F98_DIGIT_STRIDE;
    int y0 = imax(clip.y0, y), y1 = imin(clip.y1, y + F98_DIGIT_H);
    for (int py = y0; py < y1; py++) {
        int r = py - y;
        uint16_t c = f98_mix(top, bottom, r * 255 / (F98_DIGIT_H - 1));
        const uint8_t *b = g + r * F98_DIGIT_STRIDE;
        for (int i = 0; i < F98_DIGIT_W; i++)
            blend(x + i, py, (b[i >> 2] >> (6 - 2 * (i & 3))) & 3, c);
    }
}

/* ---- Helpers ------------------------------------------------------------- */

uint16_t f98_mix(uint16_t a, uint16_t b, int t)
{
    int k = (t + 4) >> 3; /* 0..32 */
    int r = (a >> 11), g = (a >> 5) & 63, bl = a & 31;
    r += (((b >> 11) - r) * k) / 32;
    g += ((((b >> 5) & 63) - g) * k) / 32;
    bl += (((b & 31) - bl) * k) / 32;
    return (uint16_t)((r << 11) | (g << 5) | bl);
}

int f98_utoa(uint32_t v, char *out)
{
    char tmp[10];
    int n = 0;
    do {
        tmp[n++] = (char)('0' + v % 10);
        v /= 10;
    } while (v);
    for (int i = 0; i < n; i++)
        out[i] = tmp[n - 1 - i];
    out[n] = 0;
    return n;
}
