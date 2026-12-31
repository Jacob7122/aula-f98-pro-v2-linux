/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Tests of the decoder, the slots and the player. Run by run.py:
 *
 *   play CLIP PIXELS         every frame, two rounds, and strips in any order
 *   fuzz SEED COUNT CLIP...  damaged clips
 *   prefix CLIP              the clip cut off after every byte
 *   dirfuzz SEED COUNT CLIP  damaged directories
 *   timing                   when frames appear
 *   slots                    writing, replacing, clearing, errors
 *   power SEED CLIP CLIP     power loss at every step of every kind of write
 */
#include <sanitizer/asan_interface.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define NOR_SIZE (2u << 20)
#include "../nor.h"

#define CHECK(x) ((x) ? (void)0 : fail(__LINE__, #x))

const char *__asan_default_options(void);
const char *__asan_default_options(void) { return "detect_leaks=0"; } /* the tests exit without tidying up */

static uint16_t screen[1 << 17];
static int screen_w, screen_h;
static unsigned long pushed;

static _Noreturn void fail(int line, const char *what)
{
    fprintf(stderr, "test_slots.c:%d: %s\n", line, what);
    exit(1);
}

static uint32_t rnd(uint32_t n) { return nor_rand() % n; }

typedef struct {
    uint8_t *p;
    uint32_t n;
} blob_t;

static blob_t load(const char *path)
{
    FILE *f = fopen(path, "rb");
    if (!f)
        fail(__LINE__, path);
    fseek(f, 0, SEEK_END);
    blob_t b = {NULL, (uint32_t)ftell(f)};
    rewind(f);
    b.p = malloc(b.n + 1);
    CHECK(b.p && fread(b.p, 1, b.n, f) == b.n);
    fclose(f);
    return b;
}

static void push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    CHECK(x >= 0 && y >= 0 && w > 0 && h > 0 && x + w <= screen_w && y + h <= screen_h);
    for (int r = 0; r < h; r++)
        for (int c = 0; c < w; c++)
            if (y + r < 512) /* absurdly tall damaged clips are only checked */
                screen[(y + r) * screen_w + x + c] = px[r * w + c];
    pushed += (unsigned long)w * (unsigned long)h;
}

static bool blob_read(void *ctx, uint32_t offset, void *data, uint32_t length)
{
    const blob_t *b = ctx;
    CHECK(offset <= b->n && length <= b->n - offset);
    memcpy(data, b->p + offset, length);
    return true;
}

static void guard(f98a_t *d)
{
    __asan_poison_memory_region(d->guard1, sizeof d->guard1);
    __asan_poison_memory_region(d->guard2, sizeof d->guard2);
    __asan_poison_memory_region(d->guard3, sizeof d->guard3);
}

static uint32_t strips_of(const f98a_t *d) { return (uint32_t)(d->h + d->rows - 1) / d->rows; }

static f98a_result_t draw(f98a_t *d)
{
    f98a_result_t r;
    while ((r = f98a_strip(d, push)) == F98A_MORE)
        ;
    return r;
}

/* ---- Decoder ---- */

static void test_play(const char *clip, const char *pixels)
{
    static f98a_t d;
    blob_t c = load(clip), want = load(pixels);
    guard(&d);
    CHECK(f98a_open(&d, blob_read, &c, c.n) && d.size == c.n);
    CHECK(!f98a_open(&d, blob_read, &c, c.n - 1));
    CHECK(f98a_open(&d, blob_read, &c, c.n));
    screen_w = d.w;
    screen_h = d.h;
    uint32_t frame = d.w * d.h * 2u, shown = want.n / frame, crc, at = 0;
    CHECK(want.n % frame == 0 && shown + d.loop_to == d.frames);
    f98a_result_t r;
    while ((r = f98a_check(&d, &at, &crc)) == F98A_MORE)
        ;
    CHECK(r == F98A_DONE);
    CHECK(f98a_strip(&d, push) == F98A_ERROR); /* no frame begun */
    CHECK(!f98a_frame(&d, d.frames));

    uint16_t n = 0;
    for (uint32_t k = 0; k < 2 * shown + 2; k++, n = f98a_after(&d)) {
        CHECK(f98a_frame(&d, n));
        CHECK(draw(&d) == F98A_DONE);
        CHECK(!memcmp(screen, want.p + n % shown * frame, frame));
    }
    /* Strips one by one from the bottom up or at random, each with a decoder
     * that knows nothing: scribble over everything but the header. */
    for (n = 0; n < d.frames; n++) {
        uint32_t count = strips_of(&d), order[256];
        CHECK(count <= 256);
        for (uint32_t i = 0; i < count; i++)
            order[i] = count - 1 - i;
        for (uint32_t i = 0; n % 2 && i < count; i++) {
            uint32_t j = rnd(count), t = order[i];
            order[i] = order[j];
            order[j] = t;
        }
        if (n)
            memcpy(screen, want.p + (n - 1) % shown * frame, frame);
        for (uint32_t i = 0; i < count; i++) {
            memset(d.px, (int)rnd(256), sizeof d.px);
            memset(d.in, (int)rnd(256), sizeof d.in);
            CHECK(f98a_frame(&d, n) && f98a_seek(&d, (uint16_t)order[i]));
            CHECK(f98a_strip(&d, push) == F98A_MORE);
        }
        CHECK(!memcmp(screen, want.p + n % shown * frame, frame));
        CHECK(f98a_frame(&d, n) && f98a_seek(&d, (uint16_t)count) && f98a_strip(&d, push) == F98A_DONE);
        CHECK(f98a_frame(&d, n) && !f98a_seek(&d, (uint16_t)(count + 1)));
    }
    printf("%u frames, loop to %u\n", d.frames, d.loop_to);
}

static void put(uint8_t *p, uint32_t v, int n)
{
    for (int i = 0; i < n; i++)
        p[i] = (uint8_t)(v >> 8 * i);
}

/* Decode whatever it is; returns how far it got. */
static int try_clip(f98a_t *d, blob_t *c)
{
    if (!f98a_open(d, blob_read, c, c->n))
        return 0;
    CHECK(d->w <= F98A_MAX_W && d->rows <= F98A_MAX_ROWS);
    screen_w = d->w;
    screen_h = d->h;
    uint32_t at = 0, crc;
    if (rnd(8) == 0)
        while (f98a_check(d, &at, &crc) == F98A_MORE)
            ;
    uint16_t n = 0;
    for (int k = 0; k < 8; k++, n = f98a_after(d)) {
        if (!f98a_frame(d, n))
            return 1;
        if (rnd(8) == 0 && !f98a_seek(d, (uint16_t)rnd(strips_of(d) + 2)))
            return 1;
        if (draw(d) != F98A_DONE) {
            CHECK(f98a_strip(d, push) == F98A_ERROR); /* and it stays that way */
            return 1;
        }
    }
    return 2;
}

static void damage(blob_t *c)
{
    static const uint32_t odd[] = {0, 1, 2, 63, 64, 127, 128, 240, 255, 256, 480, 481, 4096, 32767, 32768, 65535,
                                   65536, 0x7FFFFFFF, 0x80000000, 0xFFFFFFF0, 0xFFFFFFFF};
    uint32_t frames = f98a_get16(c->p + 12), index = 8 * (frames + 1);
    for (uint32_t k = 1 + rnd(4); k--;) {
        uint32_t v = odd[rnd(sizeof odd / sizeof *odd)], at = rnd(c->n), n;
        switch (rnd(9)) {
        case 0: c->p[at] ^= (uint8_t)(1u << rnd(8)); break;
        case 1: c->p[at] = (uint8_t)nor_rand(); break;
        case 2: put(c->p + 8 + 2 * rnd(4), rnd(2) ? v : rnd(400), 2); break; /* sizes in the header */
        case 3: put(c->p + 16, rnd(2) ? v : c->n + rnd(9) - 4, 4); break;
        case 4: { /* an entry of the index */
            uint8_t *e = c->p + 64 + 8 * rnd(frames + 1);
            if (rnd(4) == 0) put(e + 4, v, 2);
            else put(e, rnd(2) ? v : f98a_get32(e) + rnd(9) - 4, 4);
            break;
        }
        case 5: /* the length of a strip, or codes near one */
            at = f98a_get32(c->p + 64 + 8 * rnd(frames));
            if (at < c->n - 2) put(c->p + at + (rnd(2) && at < c->n - 9 ? rnd(8) : 0), rnd(2) ? v : rnd(1000), 1 + (int)rnd(2));
            break;
        case 6: /* move a piece */
            n = rnd(c->n - at) + 1;
            n = n > 64 ? 64 : n;
            memmove(c->p + at, c->p + rnd(c->n - n + 1), n);
            break;
        case 7: /* codes at random */
            for (n = rnd(32); n-- && at < c->n; at++)
                if (at >= 64 + index) c->p[at] = (uint8_t)(rnd(2) ? 0xC0 | nor_rand() : nor_rand());
            break;
        default: c->p[5] = (uint8_t)(rnd(2) ? 1 : v);
        }
        if (rnd(4) == 0 && c->n > 80) { /* shorter: the file then ends in the middle of something */
            uint8_t *p = malloc(c->n -= rnd(c->n - 80) / (1 + rnd(20)));
            CHECK(p);
            memcpy(p, c->p, c->n);
            free(c->p);
            c->p = p;
            if (rnd(2)) put(c->p + 16, c->n, 4);
            frames = 1;
            index = 16;
        }
    }
}

static void test_fuzz(int argc, char **argv)
{
    f98a_t *d = malloc(sizeof *d);
    unsigned got[3] = {0};
    int count = atoi(argv[1]);
    nor_random = (uint32_t)atoi(argv[0]) * 2654435761u + 1;
    CHECK(d && argc > 2);
    guard(d);
    for (int i = 0; i < count; i++) {
        blob_t from = load(argv[2 + i % (argc - 2)]), c = {malloc(from.n), from.n};
        CHECK(c.p);
        memcpy(c.p, from.p, c.n); /* of the exact size, so that the sanitizer sees any step outside */
        free(from.p);
        damage(&c);
        if (rnd(16)) /* an attacker can compute checksums too */
            put(c.p + 60, f98a_crc32(0, c.p, 60), 4);
        got[try_clip(d, &c)]++;
        free(c.p);
    }
    printf("%d damaged clips: %u refused, %u stopped, %u played\n", count, got[0], got[1], got[2]);
    CHECK(got[0] && got[1] && got[2]);
}

static void test_prefix(const char *clip)
{
    static f98a_t d;
    blob_t whole = load(clip);
    guard(&d);
    for (uint32_t n = 0; n < whole.n; n++) {
        blob_t c = {malloc(n ? n : 1), n};
        CHECK(c.p);
        memcpy(c.p, whole.p, n);
        CHECK(try_clip(&d, &c) == 0);
        if (n >= 64) { /* with a header that agrees */
            put(c.p + 16, n, 4);
            put(c.p + 60, f98a_crc32(0, c.p, 60), 4);
            f98a_result_t r = F98A_ERROR;
            screen_w = f98a_get16(c.p + 8);
            screen_h = f98a_get16(c.p + 10);
            if (f98a_open(&d, blob_read, &c, n))
                for (uint16_t k = 0; k < d.frames && f98a_frame(&d, k); k++)
                    r = draw(&d);
            CHECK(r != F98A_DONE || !f98a_frame(&d, (uint16_t)(d.frames - 1)));
        }
        free(c.p);
    }
    printf("%u lengths\n", whole.n);
}

/* ---- Slots ---- */

#define START 0x20000u
#define SECTORS 32u

static f98_slots_t slots;

static bool boot(void)
{
    __asan_unpoison_memory_region(&slots, sizeof slots);
    nor_off = false;
    nor_steps = -1;
    nor_low = START;
    nor_high = START + SECTORS * F98_SECTOR;
    bool ok = f98_slots_init(&slots, &nor_flash, START, SECTORS * F98_SECTOR, (uint16_t)screen_w, (uint16_t)screen_h);
    guard(&slots.clip);
    return ok;
}

static f98_slots_err_t store(uint8_t slot, const blob_t *c)
{
    f98_slots_err_t e = f98_slots_begin(&slots, slot, c->n);
    for (uint32_t at = 0; !e && at < c->n;) {
        uint32_t n = rnd(700) + 1; /* pieces as a cable might bring them */
        n = n > c->n - at ? c->n - at : n;
        e = f98_slots_write(&slots, c->p + at, n);
        at += n;
    }
    if (e)
        return e;
    while ((e = f98_slots_finish(&slots)) == F98_SLOTS_BUSY)
        ;
    return e;
}

/* The slot holds exactly this clip and it plays. */
static bool holds(uint8_t slot, const blob_t *c)
{
    if (!c)
        return !f98_slots_size(&slots, slot) && !f98_slots_start(&slots, slot, 0);
    if (f98_slots_size(&slots, slot) != c->n || !f98_slots_start(&slots, slot, 0) || memcmp(nor + slots.base, c->p, c->n))
        return false;
    while (f98_slots_tick(&slots, 0, push))
        ;
    bool ok = !f98_slots_failed(&slots);
    f98_slots_stop(&slots);
    return ok;
}

/* A clip of w x h with one colour a frame; delays from the list. */
static blob_t plain(int w, int h, const uint16_t *delays, uint16_t frames, uint32_t padding)
{
    uint32_t strips = (uint32_t)(h + 1) / 2, at = 64 + 8 * (frames + 1u);
    blob_t c = {calloc(1, at + frames * (strips * 64 + padding)), 0};
    CHECK(c.p && w <= 240);
    for (uint16_t f = 0; f < frames; f++) {
        put(c.p + 64 + 8 * f, at, 4);
        put(c.p + 68 + 8 * f, delays[f], 2);
        for (uint32_t s = 0; s < strips; s++) {
            uint32_t px = (uint32_t)w * (s * 2 + 1 == (uint32_t)h ? 1 : 2) - 1, from = at;
            at += 2;
            c.p[at++] = 0; /* one pixel, then copies of it */
            put(c.p + at, f * 0x1111u + s, 2);
            at += 2;
            while (px) {
                uint32_t n = px > 33 ? (px - 33 == 1 ? 32 : 33) : px;
                if (n == 1) {
                    c.p[at++] = 0x80;
                    c.p[at++] = 0;
                } else if (n < 33) {
                    c.p[at++] = (uint8_t)(0xC0 | (n - 2));
                    c.p[at++] = 0;
                } else {
                    c.p[at++] = 0xDF;
                    c.p[at++] = 0;
                    c.p[at++] = 0;
                }
                px -= n;
            }
            put(c.p + from, at - from - 2, 2);
        }
    }
    put(c.p + 64 + 8 * frames, at, 4);
    c.n = at;
    memcpy(c.p, "F98A\1\2", 6);
    put(c.p + 8, (uint32_t)w, 2);
    put(c.p + 10, (uint32_t)h, 2);
    put(c.p + 12, frames, 2);
    put(c.p + 16, c.n, 4);
    put(c.p + 20, f98a_crc32(0, c.p + 64, c.n - 64), 4);
    put(c.p + 60, f98a_crc32(0, c.p, 60), 4);
    return c;
}

static void test_timing(void)
{
    static const uint16_t delays[] = {20, 1, 70, 33, 100, 250, 7};
    const uint32_t count = 7, round = 481, strips = 68;
    blob_t c = plain(240, 135, delays, 7, 0);
    screen_w = 240;
    screen_h = 135;
    nor_reset();
    CHECK(boot() && store(3, &c) == F98_SLOTS_OK);
    /* Five rounds in steps of 1 ms, across the point where the time wraps. */
    uint32_t now = 0xFFFFFFFFu - 1000, begun = now, due = now, seen = 0;
    CHECK(f98_slots_start(&slots, 3, now));
    for (; now - begun < 5 * round; now++) {
        pushed = 0;
        while (f98_slots_tick(&slots, now, push))
            ;
        if (pushed) {
            CHECK(pushed == 240 * 135 && now == due && screen[0] == (uint16_t)(seen % count * 0x1111));
            due += delays[seen++ % count];
        }
    }
    CHECK(seen == 5 * count && due == begun + 5 * round);
    /* Drawing takes time: one strip a millisecond. The average speed holds as
     * long as a frame fits. Here most do not, so every frame follows at once. */
    CHECK(f98_slots_start(&slots, 3, now));
    begun = now;
    for (uint32_t k = 0; k < 3 * count * strips; now++) {
        pushed = 0;
        f98_slots_tick(&slots, now, push);
        CHECK(pushed <= 480); /* never more than a strip */
        k += pushed != 0;
        CHECK(now - begun < 3 * count * (strips + 2) + 3 * round);
    }
    /* After a long pause it goes on from there and does not rush. */
    f98_slots_start(&slots, 3, now);
    while (f98_slots_tick(&slots, now, push))
        ;
    now += 5000;
    pushed = 0;
    while (f98_slots_tick(&slots, now, push))
        ;
    CHECK(pushed == 240 * 135);
    pushed = 0;
    f98_slots_tick(&slots, now, push);
    CHECK(!pushed);
    f98_slots_tick(&slots, now + delays[1], push);
    CHECK(pushed == 480);
    /* A single picture is drawn once. */
    blob_t still = plain(240, 135, delays, 1, 0);
    CHECK(store(3, &still) == F98_SLOTS_OK && f98_slots_start(&slots, 3, now));
    pushed = 0;
    for (uint32_t k = 0; k < 100000; k += 7)
        while (f98_slots_tick(&slots, now + k, push))
            ;
    CHECK(pushed == 240 * 135 && nor_faults == 0);
    puts("ok");
}

static void test_slots(void)
{
    static const uint16_t delays[64] = {50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50,
                                        50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50};
    screen_w = 240;
    screen_h = 135;
    blob_t small = plain(240, 135, delays, 1, 0), mid = plain(240, 135, delays, 6, 0), big = plain(240, 135, delays, 32, 0),
           odd = plain(100, 135, delays, 1, 0);
    CHECK(small.n > 2000 && small.n <= 4096 && mid.n > 3 * 4096 && mid.n <= 5 * 4096 && big.n > 20 * 4096);

    /* The region. */
    CHECK(!f98_slots_init(&slots, &nor_flash, 100, 65536, 240, 135));
    CHECK(!f98_slots_init(&slots, &nor_flash, 0, 65537, 240, 135));
    CHECK(!f98_slots_init(&slots, &nor_flash, 0, 8192, 240, 135));
    CHECK(!f98_slots_init(&slots, &nor_flash, 0xFFFFF000, 65536, 240, 135));
    CHECK(f98_slots_begin(&slots, 1, small.n) == F98_SLOTS_ARG);
    CHECK(f98_slots_init(&slots, &nor_flash, 0xFFFF0000, 65536, 240, 135) && !f98_slots_start(&slots, 1, 0));

    /* Whatever was in the region before: nothing is shown, nothing is written. */
    for (uint32_t i = 0; i < NOR_SIZE; i++)
        nor[i] = (uint8_t)nor_rand();
    nor_faults = nor_writes = 0;
    CHECK(boot());
    for (uint8_t i = 0; i <= 9; i++)
        CHECK(!f98_slots_size(&slots, i) && !f98_slots_start(&slots, i, 0));
    CHECK(f98_slots_clear(&slots, 4) == F98_SLOTS_OK && nor_writes == 0);
    CHECK(store(1, &small) == F98_SLOTS_OK && holds(1, &small));

    /* Order of calls and sizes. */
    CHECK(f98_slots_begin(&slots, 0, 500) == F98_SLOTS_ARG && f98_slots_begin(&slots, 9, 500) == F98_SLOTS_ARG);
    CHECK(f98_slots_begin(&slots, 1, 63) == F98_SLOTS_ARG && f98_slots_begin(&slots, 1, 0xFFFFFFFF) == F98_SLOTS_FULL);
    CHECK(f98_slots_write(&slots, small.p, 1) == F98_SLOTS_ARG && f98_slots_finish(&slots) == F98_SLOTS_ARG);
    CHECK(f98_slots_begin(&slots, 2, small.n) == F98_SLOTS_OK && f98_slots_begin(&slots, 3, small.n) == F98_SLOTS_ARG);
    CHECK(f98_slots_clear(&slots, 1) == F98_SLOTS_ARG && f98_slots_finish(&slots) == F98_SLOTS_ARG);
    CHECK(f98_slots_write(&slots, small.p, small.n) == F98_SLOTS_OK);
    CHECK(f98_slots_write(&slots, small.p, 1) == F98_SLOTS_ARG && f98_slots_finish(&slots) == F98_SLOTS_BUSY);
    CHECK(f98_slots_write(&slots, small.p, 0) == F98_SLOTS_ARG);
    f98_slots_abort(&slots);
    CHECK(holds(2, NULL) && holds(1, &small));

    /* Clips that are damaged or for another screen are not taken; the old one stays. */
    small.p[small.n - 1] ^= 1;
    CHECK(store(1, &small) == F98_SLOTS_BAD);
    small.p[small.n - 1] ^= 1;
    CHECK(store(1, &odd) == F98_SLOTS_BAD && holds(1, &small));

    /* Fill all slots, replace, run out of room, clear, use the gap; all of it survives a restart. */
    for (uint8_t i = 2; i <= 8; i++)
        CHECK(store(i, i < 4 ? &mid : &small) == F98_SLOTS_OK);
    CHECK(store(5, &big) == F98_SLOTS_FULL && holds(5, &small));
    for (int k = 0; k < 40; k++)
        CHECK(store(2 + (uint8_t)(k & 1), &mid) == F98_SLOTS_OK && store(1, &small) == F98_SLOTS_OK);
    CHECK(boot());
    for (uint8_t i = 1; i <= 8; i++)
        CHECK(holds(i, i == 2 || i == 3 ? &mid : &small));
    for (uint8_t i = 1; i <= 8; i++)
        CHECK(f98_slots_clear(&slots, i) == F98_SLOTS_OK && holds(i, NULL));
    CHECK(store(5, &big) == F98_SLOTS_OK);
    CHECK(boot() && holds(5, &big));
    CHECK(store(6, &small) == F98_SLOTS_OK);

    /* The number of the directory wraps. */
    nor_reset();
    boot();
    slots.number = 0xFFFFFFFD;
    for (int k = 0; k < 6; k++) {
        CHECK(store(1, k & 1 ? &small : &mid) == F98_SLOTS_OK);
        CHECK(boot() && slots.number == 0xFFFFFFFEu + (uint32_t)k && holds(1, k & 1 ? &small : &mid));
    }

    /* Writing while a slot is shown: it waits, then plays the new clip. */
    CHECK(f98_slots_start(&slots, 1, 0));
    f98_slots_tick(&slots, 0, push);
    CHECK(f98_slots_begin(&slots, 1, mid.n) == F98_SLOTS_OK);
    pushed = 0;
    CHECK(!f98_slots_tick(&slots, 1, push) && !pushed);
    CHECK(f98_slots_write(&slots, mid.p, mid.n) == F98_SLOTS_OK);
    while (f98_slots_finish(&slots) == F98_SLOTS_BUSY)
        CHECK(!f98_slots_tick(&slots, 2, push));
    CHECK(f98_slots_tick(&slots, 3, push) && slots.clip.size == mid.n && pushed == 480);
    /* Started while another is written. */
    CHECK(f98_slots_begin(&slots, 2, small.n) == F98_SLOTS_OK && f98_slots_start(&slots, 1, 5) && !f98_slots_start(&slots, 2, 5));
    CHECK(f98_slots_start(&slots, 1, 5));
    f98_slots_abort(&slots);
    CHECK(f98_slots_tick(&slots, 6, push) && !f98_slots_failed(&slots));
    /* Clearing the slot that is shown: back to the clock. */
    CHECK(f98_slots_clear(&slots, 1) == F98_SLOTS_OK && !f98_slots_tick(&slots, 7, push) && f98_slots_failed(&slots));
    f98_slots_stop(&slots);
    CHECK(!f98_slots_failed(&slots));

    /* A clip that goes bad in the flash is noticed while it plays. */
    CHECK(store(1, &mid) == F98_SLOTS_OK && f98_slots_start(&slots, 1, 0));
    nor[slots.base + f98a_get32(mid.p + 64 + 16) + 2] = 0xFF; /* leave pixels out... */
    nor[slots.base + f98a_get32(mid.p + 64 + 16) + 3] = 0xFF; /* ...more than there are */
    for (uint32_t t = 0; t < 99; t++)
        while (f98_slots_tick(&slots, t, push))
            ;
    CHECK(!f98_slots_failed(&slots));
    for (uint32_t t = 99; t < 200; t++)
        while (f98_slots_tick(&slots, t, push))
            ;
    CHECK(f98_slots_failed(&slots) && !f98_slots_tick(&slots, 300, push));
    CHECK(nor_faults == 0);
    puts("ok");
}

static void test_dirfuzz(int seed, int count, const char *clip)
{
    blob_t c = load(clip);
    unsigned shown = 0;
    nor_random = (uint32_t)seed * 2654435761u + 7;
    screen_w = f98a_get16(c.p + 8);
    screen_h = f98a_get16(c.p + 10);
    nor_reset();
    CHECK(boot());
    for (uint8_t i = 1; i < 6; i++)
        CHECK(store(i, &c) == F98_SLOTS_OK);
    static uint8_t keep[SECTORS * F98_SECTOR];
    memcpy(keep, nor + START, sizeof keep);
    for (int k = 0; k < count; k++) {
        static const uint32_t odd[] = {0, 1, 2, 3, 63, 64, 23, 24, 0x7FFFFFFF, 0x80000000, 0xFFFFF, 0xFFFFF000, 0xFFFFFFFF};
        for (uint32_t copy = 0; copy < 2; copy++) {
            uint8_t *p = nor + START + copy * F98_SECTOR;
            for (uint32_t n = rnd(4); n--;)
                put(p + 4 * rnd(37), rnd(3) ? odd[rnd(13)] : rnd(2) ? rnd(30) : nor_rand(), 4);
            if (rnd(8))
                put(p + 144, f98a_crc32(0, p, 144), 4);
        }
        CHECK(boot());
        for (uint8_t i = 1; i <= 8; i++)
            if (f98_slots_start(&slots, i, 0)) {
                shown++;
                for (uint32_t t = 0; t < 300; t += 50)
                    while (f98_slots_tick(&slots, t, push))
                        ;
            }
        uint8_t slot = (uint8_t)(1 + rnd(8)); /* writing works, or is refused */
        f98_slots_err_t e = store(slot, &c);
        CHECK((e == F98_SLOTS_OK && holds(slot, &c)) || e == F98_SLOTS_FULL);
        memcpy(nor + START, keep, sizeof keep);
        CHECK(nor_faults == 0);
    }
    printf("%d damaged directories, %u clips still shown\n", count, shown);
}

/* Cut the power at every single erase and program, start again, look, repeat. */
static void test_power(int seed, const char *a, const char *b)
{
    blob_t old = load(a), new = load(b);
    unsigned cuts = 0;
    static uint8_t before[SECTORS * F98_SECTOR];
    nor_random = (uint32_t)seed * 2654435761u + 9;
    screen_w = f98a_get16(old.p + 8);
    screen_h = f98a_get16(old.p + 10);
    enum { REPLACE, ADD, CLEAR, KINDS };
    for (int kind = 0; kind < KINDS; kind++) {
        for (int turn = 0; turn < 2; turn++) { /* either copy of the directory may be the current one */
            uint8_t slot = kind == ADD ? 5 : 2;
            nor_reset();
            for (uint32_t i = 0; i < NOR_SIZE; i++)
                nor[i] = (uint8_t)nor_rand();
            CHECK(boot());
            for (uint8_t i = 1; i < 4; i++)
                CHECK(store(i, i == 3 ? &new : &old) == F98_SLOTS_OK);
            for (int k = 0; k <= turn; k++)
                CHECK(store(7, &old) == F98_SLOTS_OK);
            memcpy(before, nor + START, sizeof before);
            for (long step = 0;; step++) {
                memcpy(nor + START, before, sizeof before);
                CHECK(boot());
                nor_steps = step;
                f98_slots_err_t e = kind == CLEAR ? f98_slots_clear(&slots, slot) : store(slot, &new);
                bool cut = nor_off;
                CHECK(cut ? e == F98_SLOTS_FLASH || e == F98_SLOTS_BAD : e == F98_SLOTS_OK);
                CHECK(boot());
                const blob_t *was = kind == ADD ? NULL : &old, *is = kind == CLEAR ? NULL : &new;
                CHECK(cut ? holds(slot, was) || holds(slot, is) : holds(slot, is));
                CHECK(holds(1, &old) && holds(3, &new) && holds(7, &old) && holds(4, NULL) && holds(8, NULL));
                if (!cut)
                    break;
                cuts++;
                /* A second cut while trying again, then it goes through. */
                nor_steps = (long)rnd((uint32_t)step + 3);
                if (kind == CLEAR)
                    f98_slots_clear(&slots, slot);
                else
                    store(slot, &new);
                CHECK(boot());
                CHECK((holds(slot, was) || holds(slot, is)) && holds(1, &old) && holds(3, &new) && holds(7, &old));
                CHECK((kind == CLEAR ? f98_slots_clear(&slots, slot) : store(slot, &new)) == F98_SLOTS_OK);
                CHECK(boot() && holds(slot, is) && holds(1, &old) && holds(3, &new) && holds(7, &old));
            }
        }
    }
    CHECK(nor_faults == 0);
    printf("%u power cuts\n", cuts);
}

int main(int argc, char **argv)
{
    const char *t = argc > 1 ? argv[1] : "";
    CHECK(f98a_crc32(0, "123456789", 9) == 0xCBF43926);
    if (!strcmp(t, "play") && argc == 4) test_play(argv[2], argv[3]);
    else if (!strcmp(t, "fuzz") && argc > 4) test_fuzz(argc - 2, argv + 2);
    else if (!strcmp(t, "prefix") && argc == 3) test_prefix(argv[2]);
    else if (!strcmp(t, "dirfuzz") && argc == 5) test_dirfuzz(atoi(argv[2]), atoi(argv[3]), argv[4]);
    else if (!strcmp(t, "timing")) test_timing();
    else if (!strcmp(t, "slots")) test_slots();
    else if (!strcmp(t, "power") && argc == 5) test_power(atoi(argv[2]), argv[3], argv[4]);
    else fail(__LINE__, "usage: see the top of this file");
    return 0;
}
