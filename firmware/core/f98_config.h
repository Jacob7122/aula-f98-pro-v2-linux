/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Compile-time settings of F98 OS. Override with -DF98_W=... -DF98_H=... */
#ifndef F98_CONFIG_H
#define F98_CONFIG_H

/* Most likely size of the F98 Pro screen; not yet confirmed on a V2. */
#ifndef F98_W
#define F98_W 240
#endif
#ifndef F98_H
#define F98_H 135
#endif

#if F98_W < 128 || F98_H < 96 || F98_W > 320 || F98_H > 320
#error "F98 OS layouts need a screen between 128x96 and 320x320"
#endif

/* Rows of pixels held in RAM at once, for a full-width area. */
#ifndef F98_STRIP_ROWS
#define F98_STRIP_ROWS 8
#endif

/* Pong modes in the menu. 3 leaves out "Two players", for keyboards whose keys
 * the port cannot hold back from the computer. */
#ifndef F98_PONG_MODES
#define F98_PONG_MODES 4
#endif

/* Interface scale: text and icons are double size on the larger panels. */
#if F98_W >= 220 && F98_H >= 130
#define F98_S 2
#else
#define F98_S 1
#endif

/* Landscape panels put things side by side instead of on top of each other. */
#define F98_WIDE (F98_W * 2 >= F98_H * 3)

#define F98_VERSION "0.1.0"

#endif
