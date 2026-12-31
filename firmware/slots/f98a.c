/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98a.h"

#include <stddef.h>
#include <string.h>

#define LONGEST_CODE 129u /* 1 + 64 pixels of 2 bytes */

_Static_assert(F98A_IN >= LONGEST_CODE + 3 && F98A_IN <= 4096, "F98A_IN");
_Static_assert(F98A_MAX_W >= 1 && F98A_MAX_W <= 1024, "F98A_MAX_W");

uint32_t f98a_crc32(uint32_t crc, const void *data, uint32_t length)
{
    static const uint32_t t[16] = {
        0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
        0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C};
    const uint8_t *p = data;
    crc = ~crc;
    while (length--) {
        crc ^= *p++;
        crc = crc >> 4 ^ t[crc & 15];
        crc = crc >> 4 ^ t[crc & 15];
    }
    return ~crc;
}

bool f98a_open(f98a_t *d, f98a_read_t read, void *ctx, uint32_t limit)
{
    const uint8_t *h = d->in;
    memset(d, 0, offsetof(f98a_t, step));
    d->read = read;
    d->ctx = ctx;
    if (limit < F98A_HEADER || !read(ctx, 0, d->in, F98A_HEADER))
        return false;
    if (f98a_get32(h) != 0x41383946u || h[4] != F98A_VERSION || f98a_get16(h + 6) || f98a_get32(h + 56) ||
        f98a_get32(h + 60) != f98a_crc32(0, h, 60))
        return false;
    d->rows = h[5];
    d->w = f98a_get16(h + 8);
    d->h = f98a_get16(h + 10);
    d->frames = f98a_get16(h + 12);
    d->loop_to = f98a_get16(h + 14);
    d->size = f98a_get32(h + 16);
    d->crc = f98a_get32(h + 20);
    for (int i = 0; i < 16; i++)
        d->step[i] = f98a_get16(h + 24 + 2 * i);
    return d->rows >= 1 && d->rows <= F98A_MAX_ROWS && d->w >= 1 && d->w <= F98A_MAX_W && d->h >= 1 &&
           d->h <= INT16_MAX && d->loop_to < d->frames && d->size <= limit &&
           d->size >= F98A_HEADER + 8u * (d->frames + 1u);
}

uint16_t f98a_after(const f98a_t *d)
{
    return d->frame + 1u < d->frames ? (uint16_t)(d->frame + 1) : d->loop_to;
}

bool f98a_frame(f98a_t *d, uint16_t n)
{
    d->ready = false;
    if (n >= d->frames || !d->read(d->ctx, F98A_HEADER + 8u * n, d->in, 12))
        return false;
    d->next = f98a_get32(d->in);
    d->end = f98a_get32(d->in + 8);
    d->delay = f98a_get16(d->in + 4);
    if (d->next < F98A_HEADER + 8u * (d->frames + 1u) || d->next > d->end || d->end > d->size ||
        (!d->delay && d->frames > 1))
        return false;
    d->frame = n;
    d->y = d->at = d->fill = 0;
    return d->ready = true;
}

/* Have at least n unread bytes of the frame in `in`, n <= LONGEST_CODE + 2. */
static bool need(f98a_t *d, uint32_t n)
{
    uint32_t have = (uint32_t)(d->fill - d->at), more;
    if (have >= n)
        return true;
    memmove(d->in, d->in + d->at, have);
    d->at = 0;
    d->fill = (uint16_t)have;
    more = F98A_IN - have;
    if (more > d->end - d->next)
        more = d->end - d->next;
    if (have + more < n || !d->read(d->ctx, d->next, d->in + have, more))
        return false;
    d->next += more;
    d->fill = (uint16_t)(have + more);
    return true;
}

/* Send pixels from..to-1 of the strip. */
static void send(const f98a_t *d, f98a_push_t push, uint32_t from, uint32_t to)
{
    uint32_t w = d->w, x = from, y = d->y;
    const uint16_t *px = d->px + from;
    if (!push)
        return;
    while (x >= w) {
        x -= w;
        y++;
    }
    while (from < to) {
        uint32_t n = to - from, rows = 1;
        if (x || n < w) {
            if (n > w - x)
                n = w - x;
        } else {
            for (n = w; from + n + w <= to; n += w)
                rows++;
        }
        push((int16_t)x, (int16_t)y, (int16_t)(rows > 1 ? w : n), (int16_t)rows, px);
        y += rows;
        x = 0;
        px += n;
        from += n;
    }
}

/* Unpack codes of `length` bytes. Returns false if they are not valid. */
static bool unpack(f98a_t *d, uint32_t length, uint32_t total, f98a_push_t push)
{
    static const uint16_t high[16] = {/* G = -8..7: G << 5, plus G >> 1 for red and blue */
        0xDEFC, 0xDF1C, 0xE73D, 0xE75D, 0xEF7E, 0xEF9E, 0xF7BF, 0xF7DF,
        0x0000, 0x0020, 0x0841, 0x0861, 0x1082, 0x10A2, 0x18C3, 0x18E3};
    static const uint16_t low[16] = {/* red and blue -2..1 */
        0xEFFE, 0xEFFF, 0xF000, 0xF001, 0xF7FE, 0xF7FF, 0xF800, 0xF801,
        0xFFFE, 0xFFFF, 0x0000, 0x0001, 0x07FE, 0x07FF, 0x0800, 0x0801};
    uint16_t *px = d->px;
    uint32_t p = 0, sent = 0;
    const uint8_t *next = d->in + d->at, *top = d->in + d->fill;

    while (length) {
        if ((uint32_t)(top - next) < LONGEST_CODE && (uint32_t)(top - next) < length) {
            d->at = (uint16_t)(next - d->in);
            if (!need(d, length < LONGEST_CODE ? length : LONGEST_CODE))
                return false;
            next = d->in + d->at;
            top = d->in + d->fill;
        }
        const uint8_t *in = next;
        uint32_t code = *in++, n = (code & 63) + 1, used;
        uint16_t *out = px + p, c = p ? out[-1] : 0;

        if (code < 0xC0) {
            used = 1 + (code < 0x40 ? 2 * n : code < 0x80 ? n : (n + 1) / 2);
            if (used > length || n > total - p)
                return false;
            p += n;
            if (code < 0x40) {
                do {
                    *out++ = f98a_get16(in);
                    in += 2;
                } while (--n);
            } else if (code < 0x80) {
                do {
                    uint32_t b = *in++;
                    *out++ = c = (uint16_t)(c + high[b >> 4] + low[b & 15]);
                } while (--n);
            } else {
                for (; n > 1; n -= 2) {
                    uint32_t b = *in++;
                    *out++ = c = (uint16_t)(c + d->step[b & 15]);
                    *out++ = c = (uint16_t)(c + d->step[b >> 4]);
                }
                if (n)
                    *out = (uint16_t)(c + d->step[*in & 15]);
            }
        } else {
            bool copy = code < 0xE0, more = (code & 31) == 31;
            used = 1u + copy + more;
            if (used > length)
                return false;
            n = (code & 31) + 1 + copy + (more ? in[copy] : 0);
            if (n > total - p)
                return false;
            if (copy) {
                uint32_t back = *in + 1u;
                if (back > p)
                    return false;
                const uint16_t *from = out - back;
                p += n;
                do
                    *out++ = *from++;
                while (--n);
            } else {
                if (d->frame == 0)
                    return false;
                send(d, push, sent, p);
                memset(out, 0, 2 * n);
                sent = p += n;
            }
        }
        next += used;
        length -= used;
    }
    d->at = (uint16_t)(next - d->in);
    if (d->frame == 0 && p != total)
        return false;
    send(d, push, sent, p);
    return true;
}

static bool strip_length(f98a_t *d, uint32_t *length)
{
    if (!need(d, 2))
        return false;
    *length = f98a_get16(d->in + d->at);
    d->at = (uint16_t)(d->at + 2);
    return *length <= d->end - d->next + (uint32_t)(d->fill - d->at);
}

f98a_result_t f98a_strip(f98a_t *d, f98a_push_t push)
{
    uint32_t length, rows = d->rows;
    if (!d->ready)
        return F98A_ERROR;
    if (d->y >= d->h) {
        d->ready = false;
        return d->next == d->end && d->at == d->fill ? F98A_DONE : F98A_ERROR;
    }
    if (rows > (uint32_t)(d->h - d->y))
        rows = (uint32_t)(d->h - d->y);
    if (!strip_length(d, &length) || !unpack(d, length, d->w * rows, push)) {
        d->ready = false;
        return F98A_ERROR;
    }
    d->y = (uint16_t)(d->y + rows);
    return F98A_MORE;
}

bool f98a_seek(f98a_t *d, uint16_t strip)
{
    uint32_t length;
    while (d->ready && d->y < (uint32_t)strip * d->rows) {
        if (d->y >= d->h || !strip_length(d, &length)) {
            d->ready = false;
            break;
        }
        uint32_t have = (uint32_t)(d->fill - d->at);
        if (length <= have) {
            d->at = (uint16_t)(d->at + length);
        } else {
            d->next += length - have;
            d->at = d->fill = 0;
        }
        d->y = (uint16_t)(d->y + d->rows);
    }
    return d->ready;
}

f98a_result_t f98a_check(f98a_t *d, uint32_t *at, uint32_t *crc)
{
    uint32_t n = d->size - F98A_HEADER - *at;
    d->ready = false;
    if (!*at)
        *crc = 0;
    if (n > F98A_IN)
        n = F98A_IN;
    if (!d->read(d->ctx, F98A_HEADER + *at, d->in, n))
        return F98A_ERROR;
    *crc = f98a_crc32(*crc, d->in, n);
    *at += n;
    if (*at < d->size - F98A_HEADER)
        return F98A_MORE;
    return *crc == d->crc ? F98A_DONE : F98A_ERROR;
}
