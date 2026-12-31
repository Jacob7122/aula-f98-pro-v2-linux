/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Between f98_light.c and the effects in rgb_matrix_kb.inc. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    F98_MOVE_STILL,   /* rainbow that stands still */
    F98_MOVE_X,       /* left and right */
    F98_MOVE_Y,       /* up and down */
    F98_MOVE_ANGLE,   /* around the middle */
    F98_MOVE_OUT,     /* from the middle outwards */
    F98_MOVE_TILT,    /* diagonal */
    F98_MOVE_SNAKE,   /* row by row, turning at the ends */
    F98_MOVE_SHUTTLE, /* a bar that runs to and fro */
    F98_MOVE_FALL,    /* drops, each column on its own */
    F98_MOVE_PULSE,   /* everything at once, in double beats */
} f98_move_t;

typedef struct {
    f98_move_t kind;
    bool reverse;
    bool rainbow;
} f98_move_state_t;

extern f98_move_state_t f98_move;
