/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef F98_FONT_H
#define F98_FONT_H

#include <stdint.h>

#include "f98_config.h"

typedef struct {
    const uint8_t *widths;
    const uint8_t *bits;   /* `rows` bytes per glyph, top first, MSB left */
    const uint8_t *smooth; /* double size, 2 bits per pixel; 0 if there is none */
    uint8_t first, last;
    uint8_t rows;
    uint8_t cap;           /* height of a capital letter */
    uint8_t smooth_stride; /* bytes per row of `smooth` */
} f98_face_t;

enum { F98_FACE_SANS, F98_FACE_ARCADE, F98_FACE_TINY, F98_FACE_ICONS, F98_FACE_COUNT };

/* A font is a face plus these style bits. */
enum {
    F98_FONT_FACE = 0x03,
    F98_FONT_PIXEL = 0x08, /* keep hard pixels at double size */
    F98_FONT_BOLD = 0x10,  /* one pixel heavier */
    F98_FONT_MONO = 0x20,  /* fixed pitch */
    F98_FONT_CAPS = 0x40,  /* capitals only */
    F98_FONT_SLANT = 0x80, /* leaning */
};

extern const f98_face_t f98_faces[F98_FACE_COUNT];

/* Clock digits: [0] thin, [1] bold; two bits per pixel. */
#if F98_S == 2
#define F98_DIGIT_W 34
#define F98_DIGIT_H 52
#define F98_DIGIT_STRIDE 9
#else
#define F98_DIGIT_W 22
#define F98_DIGIT_H 32
#define F98_DIGIT_STRIDE 6
#endif
extern const uint8_t *const f98_digits[2];

#endif
