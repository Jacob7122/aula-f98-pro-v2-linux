/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * F98A: pictures and animations for a small RGB565 screen, unpacked a strip at
 * a time straight from slow memory.
 *
 * The screen keeps the previous frame, so a frame stores only what changes and
 * nothing here needs a framebuffer. A strip (two rows) is unpacked without
 * looking at any other strip. All numbers are little-endian.
 *
 *   0  "F98A"
 *   4  u8  version, 1            5  u8  rows in a strip      6  u16 zero
 *   8  u16 width                10  u16 height
 *  12  u16 frames               14  u16 frame that follows the last one
 *  16  u32 size of the file     20  u32 CRC-32 of everything after the header
 *  24  u16 step[16], the clip's 16 most common differences between neighbours
 *  56  u32 zero                 60  u32 CRC-32 of bytes 0-59
 *  64  index: for each frame    u32 offset, u16 delay in ms, u16 zero;
 *      then once more with the size of the file as the offset
 *      frames, each a row of strips from top to bottom
 *
 * Strip: u16 length, then that many bytes of codes. Pixels that the codes do
 * not reach stay as they are; frame 0 must set every pixel.
 *
 *   00nnnnnn            n+1 pixels follow, u16 each
 *   01nnnnnn            n+1 pixels follow, a byte each: ggggrrbb is added to
 *                       the pixel before as G = g-8, R = (G>>1)+r-2, B likewise
 *   10nnnnnn            n+1 pixels follow, 4 bits each, low half first: add
 *                       step[value] to the pixel before
 *   110nnnnn o [x]      copy n+2 pixels from o+1 pixels back in this strip;
 *                       if n is 31, x more
 *   111nnnnn [x]        leave n+1 pixels as they are; if n is 31, x more
 *
 * Sums are taken modulo 65536 on the whole RGB565 value. The pixel before the
 * first one is 0, and so are left out pixels when another code refers to them.
 *
 * Why these codes: measured with tests/clips.py and tests/m0sim.c, plain runs of
 * one colour leave photos at 98% of their plain size. Differences bring that to
 * 44% and copies bring dithered GIFs from 78% to 38%, in about the time that
 * unpacking plain pixels takes. A palette of 256 colours would save up to another
 * 20% on clips that have so few, but needs 512 bytes of RAM.
 *
 * Files are treated as hostile: no content can make the decoder read or write
 * outside its buffers, hang or divide by zero.
 */
#ifndef F98A_H
#define F98A_H

#include <stdbool.h>
#include <stdint.h>

#ifndef F98A_MAX_W
#ifdef F98_W
#define F98A_MAX_W F98_W
#else
#define F98A_MAX_W 240
#endif
#endif
#define F98A_MAX_ROWS 2
#define F98A_STRIP_PX (F98A_MAX_W * F98A_MAX_ROWS)

/* Read-ahead buffer; at least 132. Larger means fewer, longer reads. */
#ifndef F98A_IN
#define F98A_IN 256
#endif

#define F98A_HEADER 64u
#define F98A_VERSION 1

typedef enum { F98A_ERROR, F98A_MORE, F98A_DONE } f98a_result_t;

/* Read `length` bytes at `offset` from the start of the file. */
typedef bool (*f98a_read_t)(void *ctx, uint32_t offset, void *buffer, uint32_t length);
/* Same as f98_hal_push(). */
typedef void (*f98a_push_t)(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px);

#ifdef F98A_TEST /* room between the buffers that the tests make unusable */
#define F98A_GUARD(name) _Alignas(8) uint8_t name[32];
#else
#define F98A_GUARD(name)
#endif

typedef struct {
    f98a_read_t read;
    void *ctx;
    uint32_t size, crc;
    uint32_t next, end; /* in the file: first byte not in `in` yet, end of the frame */
    uint16_t w, h, frames, loop_to;
    uint16_t frame, delay; /* current frame, how long it is shown in ms */
    uint16_t y;            /* first row of the next strip */
    uint16_t at, fill;     /* unread part of `in` */
    uint8_t rows;
    bool ready; /* a frame is being unpacked */
    uint16_t step[16];
    F98A_GUARD(guard1)
    uint16_t px[F98A_STRIP_PX];
    F98A_GUARD(guard2)
    uint8_t in[F98A_IN];
    F98A_GUARD(guard3)
} f98a_t;

/* Check the header of a file that has at most `limit` bytes. */
bool f98a_open(f98a_t *d, f98a_read_t read, void *ctx, uint32_t limit);

/* Begin frame n and set d->delay. Play frames in order from 0; after the last
 * one goes f98a_after(). */
bool f98a_frame(f98a_t *d, uint16_t n);
uint16_t f98a_after(const f98a_t *d);

/* Unpack the next strip and send what changes to `push` (may be NULL). */
f98a_result_t f98a_strip(f98a_t *d, f98a_push_t push);

/* Go to a strip further down in the current frame without unpacking. */
bool f98a_seek(f98a_t *d, uint16_t strip);

/* Compare the checksum over the whole file, one buffer per call. Start with
 * *at = 0. The current frame is lost. */
f98a_result_t f98a_check(f98a_t *d, uint32_t *at, uint32_t *crc);

/* CRC-32 as in zlib; start with 0. */
uint32_t f98a_crc32(uint32_t crc, const void *data, uint32_t length);

static inline uint16_t f98a_get16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static inline uint32_t f98a_get32(const uint8_t *p)
{
    return f98a_get16(p) | (uint32_t)f98a_get16(p + 2) << 16;
}

#endif
