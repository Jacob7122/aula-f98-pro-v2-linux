/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_slots.h"

#include <string.h>

#define MAGIC 0x44383946u /* "F98D" */
#define HEAD 16u
#define ENTRY 16u
#define DIR_SIZE (HEAD + ENTRY * F98_SLOTS) /* the checksum follows */
#define FIRST_CLIP 2u                       /* sector */
#define LATE_MS 250 /* further behind than this, do not try to catch up */

enum { IDLE, WAIT, DRAW, PAUSED, FAILED }; /* state */

typedef struct {
    uint32_t first, size, crc, header;
} entry_t;

static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static uint32_t dir_addr(const f98_slots_t *s, uint32_t copy) { return s->start + copy * F98_SECTOR; }
static uint32_t sectors(uint32_t bytes) { return (bytes + F98_SECTOR - 1) / F98_SECTOR; }

/* ---- Directory ---------------------------------------------------------- */

static bool dir_valid(const f98_slots_t *s, uint32_t copy, uint32_t *number)
{
    uint8_t b[ENTRY];
    uint32_t crc = 0;
    for (uint32_t at = 0; at < DIR_SIZE; at += ENTRY) {
        if (!s->flash->read(dir_addr(s, copy) + at, b, ENTRY))
            return false;
        crc = f98a_crc32(crc, b, ENTRY);
        if (!at) {
            *number = f98a_get32(b + 4);
            if (f98a_get32(b) != MAGIC || f98a_get32(b + 8) != s->size)
                return false;
        }
    }
    return s->flash->read(dir_addr(s, copy) + DIR_SIZE, b, 4) && f98a_get32(b) == crc;
}

/* Entry of slot 1-8; false if it is empty or makes no sense. */
static bool entry(const f98_slots_t *s, uint32_t slot, entry_t *e)
{
    uint8_t b[ENTRY];
    uint32_t all = s->size / F98_SECTOR;
    if (s->dir > 1 || slot < 1 || slot > F98_SLOTS ||
        !s->flash->read(dir_addr(s, s->dir) + HEAD + (slot - 1) * ENTRY, b, ENTRY))
        return false;
    e->first = f98a_get32(b);
    e->size = f98a_get32(b + 4);
    e->crc = f98a_get32(b + 8);
    e->header = f98a_get32(b + 12);
    return e->first >= FIRST_CLIP && e->first < all && e->size >= F98A_HEADER &&
           e->size <= (all - e->first) * F98_SECTOR;
}

/* Write the other copy of the directory with one entry changed, then use it. */
static f98_slots_err_t commit(f98_slots_t *s, uint8_t slot, const entry_t *change)
{
    uint8_t b[ENTRY];
    uint32_t copy = s->dir == 0 ? 1 : 0, addr = dir_addr(s, copy), crc = 0, number;
    entry_t e;
    bool ok = s->flash->erase(addr);
    for (uint32_t i = 0; ok && i <= F98_SLOTS; i++) {
        memset(b, 0, sizeof b);
        if (!i) {
            put32(b, MAGIC);
            put32(b + 4, s->number + 1);
            put32(b + 8, s->size);
        } else {
            bool used = entry(s, i, &e);
            if (i == slot) {
                e = *change;
                used = e.size;
            }
            if (used) {
                put32(b, e.first);
                put32(b + 4, e.size);
                put32(b + 8, e.crc);
                put32(b + 12, e.header);
            }
        }
        crc = f98a_crc32(crc, b, ENTRY);
        ok = s->flash->program(addr + i * ENTRY, b, ENTRY);
    }
    put32(b, crc);
    if (ok)
        s->flash->program(addr + DIR_SIZE, b, 4);
    /* What the chip holds decides, as it does after the next start. */
    if (!dir_valid(s, copy, &number) || number != s->number + 1)
        return F98_SLOTS_FLASH;
    s->dir = (uint8_t)copy;
    s->number = number;
    return F98_SLOTS_OK;
}

bool f98_slots_init(f98_slots_t *s, const f98_flash_t *flash, uint32_t start, uint32_t size, uint16_t w, uint16_t h)
{
    uint32_t n0, n1;
    memset(s, 0, sizeof *s);
    s->flash = flash;
    s->start = start;
    s->size = size;
    s->w = w;
    s->h = h;
    s->dir = 2;
    if (start % F98_SECTOR || size % F98_SECTOR || size < (FIRST_CLIP + 1) * F98_SECTOR || start + size - 1 < start) {
        s->size = 0;
        return false;
    }
    bool a = dir_valid(s, 0, &n0), b = dir_valid(s, 1, &n1);
    if (a && (!b || (int32_t)(n0 - n1) > 0)) {
        s->dir = 0;
        s->number = n0;
    } else if (b) {
        s->dir = 1;
        s->number = n1;
    }
    return true;
}

uint32_t f98_slots_size(const f98_slots_t *s, uint8_t slot)
{
    entry_t e;
    return entry(s, slot, &e) ? e.size : 0;
}

/* ---- Showing ------------------------------------------------------------ */

static bool read_clip(void *ctx, uint32_t offset, void *data, uint32_t length)
{
    const f98_slots_t *s = ctx;
    return s->flash->read(s->base + offset, data, length);
}

static bool open_clip(f98_slots_t *s, uint32_t first, uint32_t size)
{
    s->base = s->start + first * F98_SECTOR;
    return f98a_open(&s->clip, read_clip, s, size) && s->clip.size == size && s->clip.w == s->w && s->clip.h == s->h;
}

static uint32_t header_crc(f98_slots_t *s)
{
    uint8_t b[4] = {0};
    return read_clip(s, 60, b, 4) ? f98a_get32(b) : 0;
}

bool f98_slots_start(f98_slots_t *s, uint8_t slot, uint32_t now)
{
    entry_t e;
    f98_slots_stop(s);
    if (!entry(s, slot, &e))
        return false;
    if (s->target) { /* shown when writing is over */
        s->slot = slot;
        s->state = PAUSED;
        return true;
    }
    if (!open_clip(s, e.first, e.size) || s->clip.crc != e.crc || header_crc(s) != e.header || !f98a_frame(&s->clip, 0))
        return false;
    s->slot = slot;
    s->state = DRAW;
    s->due = now;
    return true;
}

void f98_slots_stop(f98_slots_t *s)
{
    s->slot = 0;
    s->state = IDLE;
}

bool f98_slots_failed(const f98_slots_t *s) { return s->state == FAILED; }

bool f98_slots_tick(f98_slots_t *s, uint32_t now, f98a_push_t push)
{
    if (s->state == PAUSED && !s->target) {
        uint8_t slot = s->slot;
        if (!f98_slots_start(s, slot, now)) {
            s->slot = slot;
            s->state = FAILED;
        }
    }
    if (s->state == WAIT) {
        if (s->clip.frames < 2 || now - s->due < s->clip.delay)
            return false;
        s->due += s->clip.delay;
        if (now - s->due > LATE_MS)
            s->due = now;
        s->state = f98a_frame(&s->clip, f98a_after(&s->clip)) ? DRAW : FAILED;
    }
    if (s->state != DRAW)
        return false;
    f98a_result_t r = f98a_strip(&s->clip, push);
    if (r != F98A_MORE)
        s->state = r == F98A_DONE ? WAIT : FAILED;
    return s->state == DRAW;
}

/* ---- Writing ------------------------------------------------------------ */

/* First sector of a free piece, or 0. Free pieces start behind a clip or at the
 * beginning. */
static uint32_t find_free(const f98_slots_t *s, uint32_t need)
{
    uint32_t all = s->size / F98_SECTOR, best = 0;
    entry_t a, b;
    for (uint32_t i = 0; i <= F98_SLOTS; i++) {
        uint32_t at = FIRST_CLIP;
        if (i) {
            if (!entry(s, i, &a))
                continue;
            at = a.first + sectors(a.size);
        }
        bool ok = need <= all - at && (!best || at < best);
        for (uint32_t k = 1; ok && k <= F98_SLOTS; k++)
            if (entry(s, k, &b) && at < b.first + sectors(b.size) && b.first < at + need)
                ok = false;
        if (ok)
            best = at;
    }
    return best;
}

f98_slots_err_t f98_slots_begin(f98_slots_t *s, uint8_t slot, uint32_t size)
{
    if (s->target || slot < 1 || slot > F98_SLOTS || size < F98A_HEADER || !s->size)
        return F98_SLOTS_ARG;
    if (size > s->size)
        return F98_SLOTS_FULL;
    s->first = find_free(s, sectors(size));
    if (!s->first)
        return F98_SLOTS_FULL;
    s->length = size;
    s->done = 0;
    s->target = slot;
    if (s->slot)
        s->state = PAUSED;
    return F98_SLOTS_OK;
}

void f98_slots_abort(f98_slots_t *s) { s->target = 0; }

static f98_slots_err_t give_up(f98_slots_t *s, f98_slots_err_t why)
{
    f98_slots_abort(s);
    return why;
}

f98_slots_err_t f98_slots_write(f98_slots_t *s, const void *data, uint32_t length)
{
    const uint8_t *p = data;
    if (!s->target || s->done > s->length || length > s->length - s->done)
        return F98_SLOTS_ARG;
    while (length) {
        uint32_t addr = s->start + s->first * F98_SECTOR + s->done, n = F98_PAGE - addr % F98_PAGE;
        if (n > length)
            n = length;
        if (addr % F98_SECTOR == 0 && !s->flash->erase(addr))
            return give_up(s, F98_SLOTS_FLASH);
        if (!s->flash->program(addr, p, n))
            return give_up(s, F98_SLOTS_FLASH);
        p += n;
        length -= n;
        s->done += n;
    }
    return F98_SLOTS_OK;
}

f98_slots_err_t f98_slots_finish(f98_slots_t *s)
{
    /* `done` goes on past `length` while the clip is read back. */
    if (!s->target || s->done < s->length)
        return F98_SLOTS_ARG;
    if (s->done == s->length) {
        if (!open_clip(s, s->first, s->length))
            return give_up(s, F98_SLOTS_BAD);
        s->done = s->length + 1;
        return F98_SLOTS_BUSY;
    }
    uint32_t at = s->done - s->length - 1;
    f98a_result_t r = f98a_check(&s->clip, &at, &s->crc);
    s->done = s->length + 1 + at;
    if (r != F98A_DONE)
        return r == F98A_MORE ? F98_SLOTS_BUSY : give_up(s, F98_SLOTS_BAD);
    entry_t e = {s->first, s->length, s->clip.crc, header_crc(s)};
    return give_up(s, commit(s, s->target, &e));
}

f98_slots_err_t f98_slots_clear(f98_slots_t *s, uint8_t slot)
{
    static const entry_t none;
    entry_t e;
    if (s->target || slot < 1 || slot > F98_SLOTS)
        return F98_SLOTS_ARG;
    if (!entry(s, slot, &e))
        return F98_SLOTS_OK;
    if (s->slot == slot)
        s->state = FAILED;
    return commit(s, slot, &none);
}
