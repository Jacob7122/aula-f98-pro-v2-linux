/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef F98_THEME_H
#define F98_THEME_H

#include "f98_font.h"

enum { /* background */
    F98_BG_PLAIN,
    F98_BG_DOTS,
    F98_BG_SCANLINES,
    F98_BG_HORIZON, /* perspective grid */
    F98_BG_CHECKER,
    F98_BG_STRIPES,
    F98_BG_GRID,
    F98_BG_STARS,
    F98_BG_HATCH,
    F98_BG_LCD, /* faint unlit pixel cells */
    F98_BG_RING, /* ring world and a planet among stars */
    F98_BG_FADE, /* the gradient ends at a third of the height */
    F98_BG_BLADES, /* curved coloured blades at both sides */
    F98_BG_CORE, /* glowing core with ribbed conduits */
    F98_BG_SHELF, /* faint lines; the home screen has a curved shelf below */
    F98_BG_GRAPH, /* fine lines, like squared paper */
    F98_BG_TOWERS, /* glass towers rising out of fog, and drifting lights */
    F98_BG_WAVE, /* silky ribbons across the middle */
};
enum { /* panels */
    F98_FRAME_FLAT,
    F98_FRAME_ROUND,
    F98_FRAME_BRACKET,
    F98_FRAME_DOUBLE,
    F98_FRAME_THICK,
    F98_FRAME_NOTCH,
    F98_FRAME_TICKS,
    F98_FRAME_VISOR, /* cut corners, thin angled lines; battery as a shield bar */
    F98_FRAME_REPLY, /* edges right and below; the home screen becomes a post */
    F98_FRAME_GLOSS, /* rounded and shiny; the title sits on a blade */
    F98_FRAME_CAPSULE, /* rounded capsules; conduits beside the games */
    F98_FRAME_TILE, /* white tiles with a thin outline */
    F98_FRAME_PANE, /* thin outline and a bar at the top; dial and calendar on the home screen */
    F98_FRAME_MIST, /* a slab with a lit upper edge that fades downwards */
    F98_FRAME_SILK, /* thin lines above and below; lists get a row of categories */
};
enum { /* selected row */
    F98_SEL_FILL,
    F98_SEL_PILL,
    F98_SEL_BAR,
    F98_SEL_CARET,
    F98_SEL_OUTLINE,
    F98_SEL_PLATE, /* slanted plate with lit edges */
    F98_SEL_REPLY, /* every row is a box, the selected one is highlighted */
    F98_SEL_GLOSS, /* shiny bar in the colour of the screen */
    F98_SEL_GLOW, /* every row is a capsule, the selected one glows */
    F98_SEL_HALO, /* every row is a tile, the selected one has a halo */
    F98_SEL_MARKS, /* every row is a tile, the selected one has a frame with corner marks */
    F98_SEL_TRAIL, /* a point of light and its trail under the text */
    F98_SEL_SHINE, /* heavier text in a soft light, no box */
};
enum { /* clock digits */
    F98_CLOCK_THIN,
    F98_CLOCK_BOLD,
    F98_CLOCK_SEGMENT,
    F98_CLOCK_PIXEL,
    F98_CLOCK_MATRIX,
};
enum { /* cells of the block game */
    F98_CELL_FLAT,
    F98_CELL_BEVEL,
    F98_CELL_HOLLOW,
    F98_CELL_DOT,
    F98_CELL_REPLY, /* darker edges right and below */
    F98_CELL_SOFT, /* rounded, lit from above */
    F98_CELL_TILE, /* dark outline, lighter inside */
    F98_CELL_GLASS, /* clear inside, light from the upper left */
};

typedef struct {
    const char *name;
    uint8_t font;       /* body text */
    uint8_t title_font; /* headings */
    uint8_t background, frame, select, clock, cell;
    uint16_t bg_top, bg_bottom; /* vertical gradient */
    uint16_t pattern;
    uint16_t panel, border;
    uint16_t text, dim, accent, accent2;
    uint16_t sel_bg, sel_text;
    uint16_t good, warn, bad;
    uint16_t clock_top, clock_bottom, clock_ghost;
    const uint16_t *pieces; /* 7 colours */
} f98_theme_t;

extern const f98_theme_t f98_themes[];
extern const uint8_t f98_theme_count;

#endif
