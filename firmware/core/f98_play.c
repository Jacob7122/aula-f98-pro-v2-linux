/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_play.h"

#include "f98_blocks.h"
#include "f98_breakout.h"
#include "f98_maze.h"
#include "f98_mazeview.h"
#include "f98_pong.h"
#include "f98_ui.h"

#define U F98_S
#define WAIT_MS 60000 /* then a game that waits for the player is paused */

static struct {
    union { /* only one game runs at a time */
        f98_blocks_t blocks;
        f98_pong_t pong;
        f98_breakout_t breakout;
        struct {
            f98_maze_t maze;
            f98_mazeview_t view;
        } m;
    } g;
    uint32_t best;
    uint8_t game, mode;
    bool paused, record;
    uint8_t choice;
    /* Keys that repeat sideways moves in the block game. */
    int8_t side;
    int16_t side_ms;
    /* What is on the screen now, to find out what has to be redrawn. */
    struct {
        int8_t x, y, ghost;
        uint8_t kind, rot, next, level, closed;
        uint16_t revision, lines;
        uint32_t score;
    } b;
    struct {
        int16_t ball_x, ball_y, pad[2];
        uint8_t score[2], state;
        bool ball;
    } p;
    struct {
        int16_t ball_x, ball_y, pad;
        uint16_t bricks[F98_BREAKOUT_ROWS];
        uint32_t score;
        uint8_t lives, level, state;
    } k;
    uint16_t seconds; /* shown in the maze */
    uint16_t idle_ms; /* since the last input */
} s;

#define BL (&s.g.blocks)
#define PO (&s.g.pong)
#define BR (&s.g.breakout)
#define MA (&s.g.m.maze)

#ifdef F98_TEST
f98_blocks_t *f98_play_blocks(void) { return BL; }
f98_pong_t *f98_play_pong(void) { return PO; }
f98_breakout_t *f98_play_breakout(void) { return BR; }
f98_maze_t *f98_play_maze(void) { return MA; }
#endif

/* ---- Block game: layout ---------------------------------------------------- */

#define CELL ((F98_H - 6) / 20)
#define WELL_W (F98_BLOCKS_COLS * CELL)
#define WELL_H (20 * CELL)
#define TWO_SIDES (F98_W - WELL_W >= 2 * 40 * F98_S + 12)
#define BLADES_X(n) (F98_BLADES ? (n) * U : 0) /* moved by the blades */
#define WELL_X (TWO_SIDES ? (F98_W - WELL_W) / 2 - BLADES_X(9) : 4 + BLADES_X(6))
#define WELL_Y ((F98_H - WELL_H) / 2)
#define SIDE_W (TWO_SIDES ? (F98_W - WELL_W) / 2 - 2 * U - 4 : F98_W - WELL_W - 13 - BLADES_X(14))
#define LEFT_X (TWO_SIDES ? 2 * U + BLADES_X(8) : WELL_X + WELL_W + 6)
#define RIGHT_X (TWO_SIDES ? F98_W - SIDE_W - 2 * U - BLADES_X(9) : LEFT_X)
#define NEXT_W (SIDE_W - (TWO_SIDES ? BLADES_X(17) : 0))
#define SIDE_Y (WELL_Y - 1)
#define SIDE_H (WELL_H + 2)
#define NEXT_H (5 * U + 5 * U + 2 * NEXT_CELL + 4 * U)
#define NEXT_CELL (F98_S == 2 ? 10 : 7)
#define STAT_H (14 * U + 1) /* caption and number */

#define PANES (f98_th->frame == F98_FRAME_PANE)

/* Where statistic i (level, lines, score, best) is drawn. */
static void stat_pos(int i, int *x, int *y)
{
    if (TWO_SIDES) {
        /* Level below the next piece; score, best and lines on the right. */
        static const uint8_t row[4] = {0, 2, 0, 1};
        *x = i ? RIGHT_X : LEFT_X;
        *y = i ? SIDE_Y + row[i] * (SIDE_H - STAT_H) / 2 : SIDE_Y + SIDE_H - STAT_H - BLADES_X(12);
    } else {
        *x = LEFT_X;
        *y = SIDE_Y + NEXT_H + 2 * U + i * (SIDE_H - NEXT_H - 2 * U) / 4;
    }
    if (PANES) /* room for the frame around it */
        *y += !TWO_SIDES || i == 2 ? 2 * U : i == 3 ? 0 : -U;
}

static void draw_cell(int x, int y, int c, uint8_t kind)
{
    uint16_t col = f98_th->pieces[kind];
    switch (f98_th->cell) {
    case F98_CELL_FLAT: f98_gfx_fill(x, y, c - 1, c - 1, col); break;
    case F98_CELL_BEVEL:
        f98_gfx_fill(x, y, c, c, f98_mix(col, 0, 110));
        f98_gfx_fill(x, y, c - 1, c - 1, f98_mix(col, 0xFFFF, 110));
        f98_gfx_fill(x + 1, y + 1, c - 2, c - 2, col);
        break;
    case F98_CELL_HOLLOW:
        f98_gfx_fill(x, y, c - 1, c - 1, col);
        f98_gfx_fill(x + 1, y + 1, c - 3, c - 3, f98_mix(f98_th->panel, col, 110));
        break;
    case F98_CELL_DOT:
        f98_gfx_box(x, y, c - 1, c - 1, 1, f98_th->border);
        f98_gfx_fill(x + 1, y + 1, c - 3, c - 3, f98_mix(f98_th->panel, col, 90));
        if (c >= 6)
            f98_gfx_fill(x + 2, y + 2, c - 5, c - 5, col);
        break;
    case F98_CELL_REPLY:
        f98_gfx_fill(x, y, c - 1, c - 1, f98_mix(col, 0, 90));
        f98_gfx_fill(x, y, c - 2, c - 2, col);
        break;
    case F98_CELL_SOFT:
        f98_gfx_round(x, y, c - 1, c - 1, 1, col);
        f98_gfx_fill(x + 1, y + 1, c - 3, 1, f98_mix(col, 0xFFFF, 120));
        break;
    case F98_CELL_TILE:
        f98_gfx_fill(x, y, c - 1, c - 1, f98_mix(col, 0, 80));
        f98_gfx_fill(x + 1, y + 1, c - 3, c - 3, col);
        f98_gfx_fill(x + 1, y + 1, c - 4, 1, f98_mix(col, 0xFFFF, 130));
        break;
    case F98_CELL_GLASS:
        f98_gfx_fill(x, y, c - 1, c - 1, f98_mix(col, 0xFFFF, 110));
        f98_gfx_fill(x + 1, y + 1, c - 2, c - 2, col);
        f98_gfx_fill(x + 1, y + 1, c - 3, c - 3, f98_mix(f98_th->panel, col, 170));
        break;
    }
}

static void draw_shape(int x, int y, int c, uint8_t kind, uint8_t rot, bool ghost, int skip_rows)
{
    uint16_t m = f98_blocks_shape(kind, rot);
    for (int i = 0; i < 16; i++) {
        int row = i >> 2;
        if (!(m & (0x8000u >> i)) || row < skip_rows)
            continue;
        int cx = x + (i & 3) * c, cy = y + row * c;
        if (!f98_gfx_visible(cx, cy, c, c))
            continue;
        if (ghost)
            f98_gfx_box(cx, cy, c - 1, c - 1, 1, f98_mix(f98_th->panel, f98_th->pieces[kind], 150));
        else
            draw_cell(cx, cy, c, kind);
    }
}

static void draw_stat(int i, const char *label, uint32_t v, uint16_t c)
{
    char num[12];
    int x, y;
    stat_pos(i, &x, &y);
    if (PANES)
        f98_ui_panel(x, y - 2 * U, SIDE_W, STAT_H + 3 * U);
    if (!f98_gfx_visible(x, y, SIDE_W, STAT_H))
        return;
    if (F98_ARTWORK)
        f98_gfx_fill(x, y, SIDE_W, STAT_H, f98_th->panel);
    if (f98_th->background == F98_BG_RING) /* keep the ring out of the small text */
        f98_gfx_fill(x + U, y, SIDE_W - 2 * U, STAT_H - 2 * U, f98_th->panel);
    f98_utoa(v, num);
    f98_ui_label(x + 3 * U, y, label, F98_FACE_TINY, f98_th->dim);
    uint8_t font = f98_th->font;
    if (f98_gfx_text_w(num, font) > SIDE_W - 3 * U)
        font &= (uint8_t)~F98_FONT_BOLD; /* six digits */
    if (f98_th->background == F98_BG_CORE)
        f98_ui_label(x + 3 * U, y + 7 * U, num, font, c);
    else
        f98_gfx_text_fit(x + 3 * U, y + 7 * U, SIDE_W - 3 * U, num, font, c);
}

/* A full row flashes, then closes from both sides: pixels gone on each side. */
static int row_closed(const f98_blocks_t *g)
{
    return g->state == F98_BLOCKS_CLEARING ? g->clear_ms * (WELL_W / 2) / F98_BLOCKS_CLEAR_MS : 0;
}

static void paint_blocks(void)
{
    const f98_theme_t *t = f98_th;
    f98_blocks_t *g = BL;
    const int well_x = WELL_X;

    f98_ui_background();
    const int tube = t->frame == F98_FRAME_CAPSULE ? 8 : 0; /* room beside the well */
    if (tube) {
        f98_ui_conduit(WELL_X + WELL_W + 1);
        if (TWO_SIDES)
            f98_ui_conduit(WELL_X - 2 - 7);
    }
    /* Well */
    if (f98_gfx_visible(well_x - 2, WELL_Y - 2, WELL_W + 4, WELL_H + 4)) {
        f98_gfx_box(well_x - 2, WELL_Y - 2, WELL_W + 3, WELL_H + 3, 1, t->border);
        f98_gfx_fill(well_x - 1, WELL_Y - 1, WELL_W + 1, WELL_H + 1, t->panel);
        uint16_t line = f98_mix(t->panel, t->dim, 40);
        for (int y = 1; y < 20; y++)
            for (int x = 1; x < F98_BLOCKS_COLS; x++)
                f98_gfx_pixel(well_x + x * CELL - 1, WELL_Y + y * CELL - 1, line);
        for (int y = F98_BLOCKS_HIDDEN; y < F98_BLOCKS_ROWS; y++) {
            int py = WELL_Y + (y - F98_BLOCKS_HIDDEN) * CELL;
            if (!f98_gfx_visible(well_x, py, WELL_W, CELL))
                continue;
            if (g->full_rows & (1ul << y)) {
                int in = row_closed(g);
                f98_gfx_fill(well_x + in, py, WELL_W - 2 * in - 1, CELL - 1, t->accent);
                continue;
            }
            for (int x = 0; x < F98_BLOCKS_COLS; x++)
                if (g->cell[y][x])
                    draw_cell(well_x + x * CELL, py, CELL, (uint8_t)(g->cell[y][x] - 1));
        }
        if (g->state != F98_BLOCKS_CLEARING) {
            int px = well_x + g->x * CELL, hid = F98_BLOCKS_HIDDEN;
            int gy = f98_blocks_ghost_y(g);
            if (g->state == F98_BLOCKS_PLAY && gy != g->y)
                draw_shape(px, WELL_Y + (gy - hid) * CELL, CELL, g->kind, g->rot, true, hid - gy);
            draw_shape(px, WELL_Y + (g->y - hid) * CELL, CELL, g->kind, g->rot, false, hid - g->y);
        }
    }
    /* Next piece */
    if (f98_gfx_visible(LEFT_X, SIDE_Y, NEXT_W, NEXT_H)) {
        if (TWO_SIDES)
            f98_ui_panel(LEFT_X, SIDE_Y, NEXT_W - tube, NEXT_H);
        else
            f98_ui_panel(LEFT_X + tube / 4, SIDE_Y, NEXT_W - tube / 4, NEXT_H);
        f98_gfx_text(LEFT_X + 4 * U, SIDE_Y + 3 * U, "NEXT", F98_FACE_TINY, t->dim);
        int cols = g->next == 0 ? 4 : g->next == 1 ? 2 : 3;
        int nx = LEFT_X + (NEXT_W - cols * NEXT_CELL) / 2 - (g->next == 1 ? NEXT_CELL : 0);
        int ny = SIDE_Y + 11 * U - (g->next == 0 ? NEXT_CELL / 2 : 0);
        draw_shape(nx, ny, NEXT_CELL, g->next, 0, false, 0);
    }
    draw_stat(0, "LEVEL", g->level, t->text);
    draw_stat(1, "LINES", g->lines, t->text);
    draw_stat(2, "SCORE", g->score, t->accent);
    draw_stat(3, "BEST", f98_play_best(), t->text);
}

static void dirty_piece(int well_x, int x, int y)
{
    f98_gfx_dirty(well_x + x * CELL, WELL_Y + (y - F98_BLOCKS_HIDDEN) * CELL, 4 * CELL, 4 * CELL);
}

static void dirty_stat(int i)
{
    int x, y;
    stat_pos(i, &x, &y);
    f98_gfx_dirty(x, y, SIDE_W, STAT_H);
}

/* Mark what differs from the last call. */
static void track_blocks(void)
{
    f98_blocks_t *g = BL;
    const int well_x = WELL_X;
    int closed = row_closed(g);
    if (g->revision != s.b.revision || closed != s.b.closed) {
        f98_gfx_dirty(well_x, WELL_Y, WELL_W, WELL_H);
        s.b.revision = g->revision;
        s.b.closed = (uint8_t)closed;
    }
    int ghost = f98_blocks_ghost_y(g);
    if (g->x != s.b.x || g->y != s.b.y || g->rot != s.b.rot || g->kind != s.b.kind ||
        ghost != s.b.ghost) {
        dirty_piece(well_x, s.b.x, s.b.y);
        dirty_piece(well_x, g->x, g->y);
        if (g->x != s.b.x || g->rot != s.b.rot || g->kind != s.b.kind || ghost != s.b.ghost ||
            g->y == ghost) {
            dirty_piece(well_x, s.b.x, s.b.ghost);
            dirty_piece(well_x, g->x, ghost);
        }
        s.b.x = g->x;
        s.b.y = g->y;
        s.b.rot = g->rot;
        s.b.kind = g->kind;
        s.b.ghost = (int8_t)ghost;
    }
    if (g->next != s.b.next)
        f98_gfx_dirty(LEFT_X, SIDE_Y, NEXT_W, NEXT_H);
    if (g->level != s.b.level)
        dirty_stat(0);
    if (g->lines != s.b.lines)
        dirty_stat(1);
    if (g->score != s.b.score) {
        dirty_stat(2);
        dirty_stat(3);
    }
    s.b.next = g->next;
    s.b.level = g->level;
    s.b.lines = g->lines;
    s.b.score = g->score;
}

/* ---- Paddle game ------------------------------------------------------------- */

#define HEAD (F98_S == 2 ? 24 : 16) /* score line above the field */
#define FIELD_H (F98_H - HEAD - 1)
#define BALL (F98_S == 2 ? 6 : 4)

static int ball_x(void) { return PO->x >> 8; }
static int ball_y(void) { return HEAD + (PO->y >> 8); }
static int pad_x(int p) { return p ? F98_W - PO->pad_x - PO->pad_w : PO->pad_x; }
static int pad_y(int p) { return HEAD + (PO->paddle[p] >> 8); }

/* Paddle or ball; light with a dark edge where it passes over the blades. */
static void game_piece(int x, int y, int w, int h, int r, uint16_t c)
{
    f98_gfx_round(x, y, w, h, r, F98_BLADES ? f98_th->text : c);
    if (F98_BLADES)
        f98_gfx_round(x + 1, y + 1, w - 2, h - 2, r - 1, f98_mix(c, 0xFFFF, 170));
}

/* Background, score line and frame of a field that is as wide as the screen. */
static void paint_field(bool floor)
{
    const f98_theme_t *t = f98_th;
    f98_ui_background();
    if (PANES) /* the court is the squared paper */
        f98_gfx_fill(0, 0, F98_W, HEAD - 1, t->panel);
    else if (F98_ARTWORK)
        f98_ui_shade(HEAD, FIELD_H, 210); /* a hint of it remains */
    else if (!F98_BLADES && !F98_SHELF)
        f98_gfx_fill(0, HEAD, F98_W, FIELD_H, t->panel);
    f98_gfx_fill(0, HEAD - 1, F98_W, 1, t->border);
    if (t->frame == F98_FRAME_CAPSULE) {
        f98_ui_conduit(-2);
        f98_ui_conduit(F98_W - 5);
        f98_ui_conduit_across(HEAD - 5);
    }
    if (floor)
        f98_gfx_fill(0, F98_H - 1, F98_W, 1, t->border);
    if (F98_SHELF)
        f98_ui_rule(HEAD - 1 - U);
}

/* Piece corners: rounded in the themes that round everything. */
static int soft_r(void)
{
    return f98_th->frame == F98_FRAME_ROUND || f98_th->frame == F98_FRAME_GLOSS || F98_SHELF ? U : 0;
}

#define HEAD_EDGE (F98_BLADES ? 16 * U : 4 * U) /* text in the score line */
#define HEAD_TEXT_Y ((HEAD - 1 - 7 * U) / 2)

static void paint_pong(void)
{
    const f98_theme_t *t = f98_th;
    f98_pong_t *g = PO;
    paint_field(true);
    uint16_t net = f98_mix(t->panel, t->dim, 130);
    for (int y = HEAD + 2 * U; y < F98_H - 2 * U; y += 6 * U)
        f98_gfx_fill(F98_W / 2 - U / 2, y, U, 3 * U, net);

    if (f98_gfx_visible(0, 0, F98_W, HEAD)) {
        char n[2] = {0, 0};
        uint8_t f = F98_FACE_ARCADE;
        int y = HEAD_TEXT_Y;
        n[0] = (char)('0' + g->score[0]);
        f98_gfx_text(F98_W / 2 - 14 * U, y, n, f, t->accent2);
        n[0] = (char)('0' + g->score[1]);
        f98_gfx_text(F98_W / 2 + 8 * U, y, n, f, t->accent);
        f98_gfx_text(F98_W / 2 - 2 * U, y, "-", F98_FACE_SANS, t->dim);
        static const char *const names[4] = {"EASY", "NORMAL", "HARD", "KNOB"};
        const char *right = g->mode == F98_PONG_TWO ? "ARROWS" : "YOU";
        int edge = HEAD_EDGE;
        f98_ui_label(edge, y + U, names[g->mode], F98_FACE_TINY, t->dim);
        f98_ui_label(F98_W - edge - f98_gfx_text_w(right, F98_FACE_TINY), y + U, right,
                     F98_FACE_TINY, t->dim);
    }
    int r = soft_r();
    game_piece(pad_x(0), pad_y(0), g->pad_w, g->pad_h, r, t->accent2);
    game_piece(pad_x(1), pad_y(1), g->pad_w, g->pad_h, r, t->accent);
    if (s.p.ball && g->state != F98_PONG_OVER)
        game_piece(ball_x(), ball_y(), g->ball, g->ball, r, t->text);
}

static void track_pong(void)
{
    f98_pong_t *g = PO;
    int bx = ball_x(), by = ball_y();
    /* The ball blinks before a serve. */
    bool ball = g->state != F98_PONG_SERVE || (g->serve_ms / 150) % 2 == 0;
    if (bx != s.p.ball_x || by != s.p.ball_y || ball != s.p.ball) {
        f98_gfx_dirty(s.p.ball_x, s.p.ball_y, BALL, BALL);
        f98_gfx_dirty(bx, by, BALL, BALL);
        s.p.ball_x = (int16_t)bx;
        s.p.ball_y = (int16_t)by;
        s.p.ball = ball;
    }
    for (int p = 0; p < 2; p++) {
        int y = pad_y(p), old = s.p.pad[p];
        if (y != old) {
            f98_gfx_dirty(pad_x(p), y < old ? y : old, g->pad_w,
                          g->pad_h + (y < old ? old - y : y - old));
            s.p.pad[p] = (int16_t)y;
        }
        if (g->score[p] != s.p.score[p]) {
            f98_gfx_dirty(0, 0, F98_W, HEAD);
            s.p.score[p] = g->score[p];
        }
    }
}

/* ---- Brick game ---------------------------------------------------------------- */

/* "LEVEL 3" at the left of the score line. */
static void paint_level(int level)
{
    char num[12];
    int y = HEAD_TEXT_Y + U;
    f98_ui_label(HEAD_EDGE, y, "LEVEL", F98_FACE_TINY, f98_th->dim);
    f98_utoa((uint32_t)level, num);
    f98_ui_label(HEAD_EDGE + f98_gfx_text_w("LEVEL ", F98_FACE_TINY), y, num, F98_FACE_TINY,
                 f98_th->text);
}

#define HINT_Y (HEAD + FIELD_H * 5 / 8)

static void paint_breakout(void)
{
    const f98_theme_t *t = f98_th;
    f98_breakout_t *g = BR;
    int r = soft_r();
    paint_field(false);
    if (f98_gfx_visible(0, 0, F98_W, HEAD)) {
        char num[12];
        paint_level(g->level);
        f98_utoa(g->score, num);
        f98_ui_text_center(0, F98_W, HEAD_TEXT_Y, num, F98_FACE_ARCADE, t->accent);
        for (int i = 0; i < g->lives; i++)
            f98_gfx_round(F98_W - HEAD_EDGE - (i + 1) * (BALL + U) + U, (HEAD - 1 - BALL) / 2, BALL, BALL,
                          U, t->text);
    }
    for (int row = 0; row < F98_BREAKOUT_ROWS; row++) {
        int y = HEAD + g->brick_y + row * g->brick_h;
        if (!f98_gfx_visible(0, y, F98_W, g->brick_h))
            continue;
        uint16_t c = t->pieces[row], light = f98_mix(c, 0xFFFF, 100);
        for (int col = 0; col < F98_BREAKOUT_COLS; col++) {
            if (!(g->bricks[row] & (1u << col)))
                continue;
            int x = g->brick_x + col * g->brick_w;
            f98_gfx_round(x, y, g->brick_w - 1, g->brick_h - 1, r, c);
            f98_gfx_fill(x + r, y, g->brick_w - 1 - 2 * r, 1, light);
        }
    }
    if (g->state == F98_BREAKOUT_SERVE)
        f98_ui_text_center(0, F98_W, HINT_Y, "PUSH TO START", F98_FACE_TINY, t->dim);
    game_piece(g->paddle >> 8, HEAD + g->pad_y, g->pad_w, g->pad_h, r, t->accent);
    if (g->state != F98_BREAKOUT_OVER)
        game_piece(g->x >> 8, HEAD + (g->y >> 8), g->ball, g->ball, U, t->text);
}

static void track_breakout(void)
{
    f98_breakout_t *g = BR;
    int bx = g->x >> 8, by = HEAD + (g->y >> 8), pad = g->paddle >> 8, old = s.k.pad;
    if (bx != s.k.ball_x || by != s.k.ball_y || g->state != s.k.state) {
        f98_gfx_dirty(s.k.ball_x, s.k.ball_y, BALL, BALL);
        f98_gfx_dirty(bx, by, BALL, BALL);
        s.k.ball_x = (int16_t)bx;
        s.k.ball_y = (int16_t)by;
    }
    if (pad != old) {
        f98_gfx_dirty(pad < old ? pad : old, HEAD + g->pad_y, g->pad_w + (pad < old ? old - pad : pad - old),
                      g->pad_h);
        s.k.pad = (int16_t)pad;
    }
    for (int row = 0; row < F98_BREAKOUT_ROWS; row++) {
        uint16_t gone = g->bricks[row] ^ s.k.bricks[row];
        for (int col = 0; gone; col++, gone >>= 1)
            if (gone & 1)
                f98_gfx_dirty(g->brick_x + col * g->brick_w, HEAD + g->brick_y + row * g->brick_h,
                              g->brick_w, g->brick_h);
        s.k.bricks[row] = g->bricks[row];
    }
    if (g->score != s.k.score || g->lives != s.k.lives || g->level != s.k.level)
        f98_gfx_dirty(0, 0, F98_W, HEAD);
    if (g->state != s.k.state)
        f98_gfx_dirty(0, HINT_Y, F98_W, 7 * U);
    s.k.score = g->score;
    s.k.lives = g->lives;
    s.k.level = g->level;
    s.k.state = g->state;
}

/* ---- Maze ------------------------------------------------------------------------ */

#define VIEW_H (F98_H - HEAD)

static void paint_maze(void)
{
    if (f98_gfx_visible(0, 0, F98_W, HEAD)) {
        paint_field(false); /* the view covers the rest */
        char time[16];
        int n = f98_utoa(s.seconds / 60u, time);
        time[n++] = ':';
        time[n++] = (char)('0' + s.seconds % 60 / 10);
        time[n++] = (char)('0' + s.seconds % 10);
        time[n] = 0;
        paint_level(s.mode + 1);
        f98_ui_text_center(0, F98_W, HEAD_TEXT_Y, time, F98_FACE_ARCADE, f98_th->accent);
    }
    f98_mazeview_paint(&s.g.m.view, HEAD, VIEW_H);
}

static void track_maze(void)
{
    uint32_t seconds = MA->time_ms / 1000;
    if (seconds > 5999)
        seconds = 5999;
    if (seconds != s.seconds) {
        s.seconds = (uint16_t)seconds;
        f98_gfx_dirty(0, 0, F98_W, HEAD);
    }
    /* The next picture has to wait until this one is on the screen. */
    if (f98_mazeview_old(&s.g.m.view, MA) && !f98_gfx_is_dirty()) {
        f98_mazeview_look(&s.g.m.view, MA);
        f98_gfx_dirty(0, HEAD, F98_W, VIEW_H);
    }
}

/* ---- Pause and result ----------------------------------------------------------- */

static bool finished(void)
{
    switch (s.game) {
    case F98_PLAY_BLOCKS: return BL->state == F98_BLOCKS_OVER;
    case F98_PLAY_PONG: return PO->state == F98_PONG_OVER;
    case F98_PLAY_BREAKOUT: return BR->state == F98_BREAKOUT_OVER;
    default: return MA->done;
    }
}

static bool dialog(f98_dialog_t *d)
{
    d->sel = s.choice;
    d->line = 0;
    if (finished()) {
        d->options[0] = "Play again";
        d->options[1] = "Quit";
        d->count = 2;
        if (s.game == F98_PLAY_BLOCKS) {
            d->title = "Game over";
            d->line = s.record ? "New best!" : 0;
        } else if (s.game == F98_PLAY_BREAKOUT) {
            d->title = "Game over";
        } else if (s.game == F98_PLAY_MAZE) {
            d->title = "You got out!";
            d->options[0] = "Next maze";
        } else {
            bool right = PO->score[1] > PO->score[0];
            if (PO->mode == F98_PONG_TWO)
                d->title = right ? "Arrows win!" : "Knob wins!";
            else
                d->title = right ? "You win!" : "You lose";
        }
        return true;
    }
    d->title = "Paused";
    d->options[0] = "Resume";
    d->options[1] = "Restart";
    d->options[2] = "Quit";
    d->count = 3;
    return s.paused;
}

static void release_keys(void)
{
    s.side = 0;
    if (s.game == F98_PLAY_BLOCKS)
        BL->soft = false;
    else if (s.game == F98_PLAY_BREAKOUT)
        BR->dir = 0;
    else if (s.game == F98_PLAY_PONG)
        PO->dir[0] = PO->dir[1] = 0;
}

static void open_dialog(bool pause)
{
    f98_dialog_t d;
    s.paused = pause;
    s.choice = 0;
    release_keys();
    dialog(&d);
    f98_ui_dialog_dirty(&d);
}

/* ---- Interface -------------------------------------------------------------------- */

void f98_play_start(f98_play_t game, uint8_t mode, uint32_t seed, uint32_t best)
{
    s.game = (uint8_t)game;
    s.mode = mode;
    s.best = best;
    s.paused = s.record = false;
    s.choice = 0;
    s.idle_ms = 0;
    if (game == F98_PLAY_BLOCKS) {
        f98_blocks_init(BL, seed);
        s.b.revision = 0;
        track_blocks();
    } else if (game == F98_PLAY_BREAKOUT) {
        f98_breakout_init(BR, F98_W, F98_H - HEAD, BALL, seed);
        track_breakout();
    } else if (game == F98_PLAY_MAZE) {
        f98_maze_init(MA, mode, seed);
        f98_mazeview_look(&s.g.m.view, MA);
        s.seconds = 0;
    } else {
        f98_pong_init(PO, mode, F98_W, FIELD_H, BALL, seed);
        track_pong();
    }
    release_keys();
    f98_gfx_dirty_all();
}

uint32_t f98_play_best(void)
{
    return s.game == F98_PLAY_BLOCKS && BL->score > s.best ? BL->score : s.best;
}

bool f98_play_active(void) { return s.game != F98_PLAY_NONE && !s.paused && !finished(); }
int f98_play_pairs(void) { return s.game == F98_PLAY_MAZE && f98_play_active() ? HEAD : 0; }

static bool dialog_event(f98_input_t in)
{
    f98_dialog_t d;
    dialog(&d);
    switch (in) {
    case F98_IN_UP:
    case F98_IN_LEFT:
    case F98_IN_KNOB_LEFT: s.choice = (uint8_t)((s.choice + d.count - 1) % d.count); break;
    case F98_IN_DOWN:
    case F98_IN_RIGHT:
    case F98_IN_KNOB_RIGHT: s.choice = (uint8_t)((s.choice + 1) % d.count); break;
    case F98_IN_ESC:
    case F98_IN_KNOB_LONG:
        if (finished())
            return false;
        s.paused = false;
        f98_ui_dialog_dirty(&d);
        return true;
    case F98_IN_ENTER:
    case F98_IN_SPACE:
    case F98_IN_KNOB_PRESS:
        if (s.choice == d.count - 1)
            return false;
        if (!finished() && s.choice == 0) {
            s.paused = false;
        } else {
            uint32_t seed = s.game == F98_PLAY_BLOCKS     ? BL->rng
                            : s.game == F98_PLAY_PONG     ? PO->rng
                            : s.game == F98_PLAY_BREAKOUT ? BR->rng
                                                          : MA->rng;
            if (s.game == F98_PLAY_MAZE && finished() && s.mode < 98)
                s.mode++;
            f98_play_start((f98_play_t)s.game, s.mode, seed ^ f98_hal_entropy(), f98_play_best());
        }
        f98_ui_dialog_dirty(&d);
        return true;
    default: return true;
    }
    f98_ui_dialog_dirty(&d);
    return true;
}

static void blocks_event(f98_input_t in, bool down)
{
    f98_blocks_t *g = BL;
    if (!down) {
        if (in == F98_IN_DOWN)
            g->soft = false;
        if ((in == F98_IN_LEFT && s.side < 0) || (in == F98_IN_RIGHT && s.side > 0))
            s.side = 0;
        return;
    }
    switch (in) {
    case F98_IN_KNOB_LEFT: f98_blocks_move(g, -1); break;
    case F98_IN_KNOB_RIGHT: f98_blocks_move(g, 1); break;
    case F98_IN_LEFT:
    case F98_IN_RIGHT:
        s.side = in == F98_IN_LEFT ? -1 : 1;
        s.side_ms = 170; /* wait before repeating */
        f98_blocks_move(g, s.side);
        break;
    case F98_IN_UP:
    case F98_IN_KNOB_PRESS: f98_blocks_rotate(g, 1); break;
    case F98_IN_ENTER: f98_blocks_rotate(g, -1); break;
    case F98_IN_DOWN: g->soft = true; break;
    case F98_IN_KNOB_LONG:
    case F98_IN_SPACE: f98_blocks_hard_drop(g); break;
    default: break;
    }
}

static void pong_event(f98_input_t in, bool down)
{
    f98_pong_t *g = PO;
    switch (in) {
    /* Alone, knob and arrows move the same paddle. */
    case F98_IN_KNOB_LEFT: f98_pong_nudge(g, g->mode == F98_PONG_TWO ? 0 : 1, -1); break;
    case F98_IN_KNOB_RIGHT: f98_pong_nudge(g, g->mode == F98_PONG_TWO ? 0 : 1, 1); break;
    case F98_IN_UP:
    case F98_IN_LEFT:
        if (down)
            g->dir[1] = -1;
        else if (g->dir[1] < 0)
            g->dir[1] = 0;
        break;
    case F98_IN_DOWN:
    case F98_IN_RIGHT:
        if (down)
            g->dir[1] = 1;
        else if (g->dir[1] > 0)
            g->dir[1] = 0;
        break;
    default: break;
    }
}

static void breakout_event(f98_input_t in, bool down)
{
    f98_breakout_t *g = BR;
    int8_t way = in == F98_IN_LEFT ? -1 : 1;
    switch (in) {
    case F98_IN_KNOB_LEFT: f98_breakout_nudge(g, -1); break;
    case F98_IN_KNOB_RIGHT: f98_breakout_nudge(g, 1); break;
    case F98_IN_LEFT:
    case F98_IN_RIGHT:
        if (down)
            g->dir = way;
        else if (g->dir == way)
            g->dir = 0;
        break;
    case F98_IN_UP:
    case F98_IN_ENTER:
    case F98_IN_SPACE:
    case F98_IN_KNOB_PRESS:
        if (down)
            f98_breakout_launch(g);
        break;
    default: break;
    }
}

static void maze_event(f98_input_t in, bool down)
{
    if (!down)
        return;
    switch (in) {
    case F98_IN_LEFT:
    case F98_IN_KNOB_LEFT: f98_maze_turn(MA, -1); break;
    case F98_IN_RIGHT:
    case F98_IN_KNOB_RIGHT: f98_maze_turn(MA, 1); break;
    case F98_IN_DOWN: f98_maze_turn(MA, 2); break;
    case F98_IN_UP:
    case F98_IN_ENTER:
    case F98_IN_SPACE:
    case F98_IN_KNOB_PRESS: f98_maze_walk(MA); break;
    default: break;
    }
}

/* Does this key stop the running game? */
static bool pauses(f98_input_t in)
{
    if (in == F98_IN_ESC)
        return true;
    if (in == F98_IN_KNOB_LONG)
        return s.game != F98_PLAY_BLOCKS; /* there it drops the piece */
    if (in != F98_IN_KNOB_PRESS && in != F98_IN_SPACE && in != F98_IN_ENTER)
        return false;
    return s.game == F98_PLAY_PONG || (s.game == F98_PLAY_BREAKOUT && BR->state == F98_BREAKOUT_PLAY);
}

bool f98_play_event(f98_input_t in, bool down)
{
    s.idle_ms = 0;
    if (s.paused || finished())
        return down ? dialog_event(in) : true;
    if (down && pauses(in)) {
        open_dialog(true);
        return true;
    }
    if (s.game == F98_PLAY_BLOCKS) {
        blocks_event(in, down);
        track_blocks();
        if (finished()) {
            s.record = BL->score > s.best;
            open_dialog(false);
        }
    } else if (s.game == F98_PLAY_BREAKOUT) {
        breakout_event(in, down);
        track_breakout();
    } else if (s.game == F98_PLAY_MAZE) {
        maze_event(in, down);
    } else {
        pong_event(in, down);
    }
    return true;
}

void f98_play_tick(uint16_t ms)
{
    if (!f98_play_active())
        return;
    if (s.game == F98_PLAY_BLOCKS) {
        if (s.side) {
            s.side_ms = (int16_t)(s.side_ms - (ms > 200 ? 200 : ms));
            while (s.side_ms <= 0) {
                s.side_ms = (int16_t)(s.side_ms + 45);
                f98_blocks_move(BL, s.side);
            }
        }
        f98_blocks_tick(BL, ms);
        track_blocks();
    } else if (s.game == F98_PLAY_BREAKOUT) {
        f98_breakout_tick(BR, ms);
        track_breakout();
    } else if (s.game == F98_PLAY_MAZE) {
        f98_maze_tick(MA, ms);
        track_maze();
    } else {
        f98_pong_tick(PO, ms);
        track_pong();
    }
    if (finished()) {
        s.record = s.game == F98_PLAY_BLOCKS && BL->score > s.best;
        open_dialog(false);
    }
    /* These two wait for the player for ever; a pause gives the keys back. */
    if (s.game == F98_PLAY_MAZE || (s.game == F98_PLAY_BREAKOUT && BR->state == F98_BREAKOUT_SERVE)) {
        s.idle_ms = (uint16_t)(s.idle_ms + ms);
        if (s.idle_ms >= WAIT_MS && f98_play_active())
            open_dialog(true);
    }
}

void f98_play_paint(void)
{
    f98_dialog_t d;
    if (s.game == F98_PLAY_BLOCKS)
        paint_blocks();
    else if (s.game == F98_PLAY_BREAKOUT)
        paint_breakout();
    else if (s.game == F98_PLAY_MAZE)
        paint_maze();
    else
        paint_pong();
    if (dialog(&d))
        f98_ui_dialog(&d);
}
