/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * F98 OS without a window: runs a script and writes PNG screenshots.
 *
 *   f98headless [-o DIR] [-s SCALE] [-p SLOTS] [SCRIPT]
 *
 * SCRIPT is standard input by default; SLOTS is a folder with slot1.f98a and so on.
 *
 * Commands, one per line; # starts a comment:
 *   wait MS               let time pass
 *   tap KEY [COUNT]       knobleft knobright knobpress knoblong
 *                         up down left right enter esc space
 *   down KEY / up KEY     hold or let go of a key
 *   status NAME VALUE     battery conn locks charging hour minute second valid
 *                         day month year weekday
 *   set NUMBER VALUE      change a setting as if with an Fn shortcut
 *   autoplay PIECES       play the block game with a simple strategy
 *   goto PATH             home, or menu lines to open, for example 11/0
 *   shot NAME             write NAME.png
 *   themes NAME           write NAME-THEME.png for every theme
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../core/f98_blocks.h"
#include "../core/f98_data.h"
#include "../core/f98_play.h"
#include "../core/f98_theme.h"
#include "../core/f98_ui.h"
#include "../slots/sim_slots.h"
#include "sim_hal.h"

static const char *out_dir = ".";
static int scale = 2;
static int line_no;

static void fail(const char *why, const char *what)
{
    fprintf(stderr, "line %d: %s: %s\n", line_no, why, what);
    exit(1);
}

static f98_input_t key_of(const char *name)
{
    static const char *const names[F98_IN_COUNT] = {
        "knobleft", "knobright", "knobpress", "knoblong", "up", "down",
        "left", "right", "enter", "esc", "space"};
    for (int i = 0; i < F98_IN_COUNT; i++)
        if (!strcmp(name, names[i]))
            return (f98_input_t)i;
    fail("unknown key", name);
    return F98_IN_ESC;
}

static void run(int ms)
{
    for (; ms > 0; ms -= 10)
        sim_tick(10);
}

static void shot(const char *name)
{
    char path[512];
    snprintf(path, sizeof path, "%s/%s.png", out_dir, name);
    if (!sim_write_png(path, sim.fb, F98_W, F98_H, scale))
        fail("cannot write", path);
}

/* Pick the place with the fewest holes and the lowest stack. */
static void autoplay(int pieces)
{
    while (pieces-- > 0) {
        f98_blocks_t *g = f98_play_blocks();
        while (g->state == F98_BLOCKS_CLEARING)
            run(10);
        if (g->state != F98_BLOCKS_PLAY)
            return;
        long best = -1000000;
        int want_x = g->x, want_rot = 0;
        for (int rot = 0; rot < 4; rot++) {
            for (int x = -2; x < F98_BLOCKS_COLS; x++) {
                f98_blocks_t t = *g;
                t.rot = (uint8_t)rot;
                t.x = (int8_t)x;
                if (!f98_blocks_fits(&t, t.kind, t.rot, x, t.y))
                    continue;
                f98_blocks_hard_drop(&t);
                long v = 0;
                int last = -1;
                for (int c = 0; c < F98_BLOCKS_COLS; c++) {
                    int top = 0, holes = 0;
                    while (top < F98_BLOCKS_ROWS && !t.cell[top][c])
                        top++;
                    for (int y = top; y < F98_BLOCKS_ROWS; y++)
                        holes += !t.cell[y][c];
                    int height = F98_BLOCKS_ROWS - top;
                    v -= 35 * holes + 5 * height;
                    if (last >= 0)
                        v -= 2 * abs(last - height);
                    last = height;
                }
                v += 76 * (t.lines - g->lines);
                if (v > best) {
                    best = v;
                    want_x = x;
                    want_rot = rot;
                }
            }
        }
        for (int i = 0; i < want_rot; i++)
            sim_tap(F98_IN_UP);
        for (int i = 0; i < 12 && g->x != want_x; i++)
            sim_tap(g->x < want_x ? F98_IN_RIGHT : F98_IN_LEFT);
        sim_tap(F98_IN_SPACE);
        run(20);
    }
}

static void go_to(char *path)
{
    for (int i = 0; i < 8 && f98_os_is_open(); i++) {
        if (f98_os_screen() == F98_SCR_PLAY && f98_play_active())
            sim_tap(F98_IN_ESC);
        if (f98_os_screen() == F98_SCR_PLAY) { /* choose Quit */
            sim_tap(F98_IN_UP);
            sim_tap(F98_IN_ENTER);
        } else {
            sim_tap(F98_IN_ESC);
        }
        run(300);
    }
    if (!strcmp(path, "home"))
        return;
    sim_tap(F98_IN_KNOB_LONG);
    run(300);
    for (char *p = strtok(path, "/"); p; p = strtok(NULL, "/")) {
        int want = atoi(p);
        for (int i = 0; i < 40 && f98_os_selected() != want; i++)
            sim_tap(F98_IN_DOWN);
        sim_tap(F98_IN_ENTER);
        run(300);
    }
}

static void status(const char *name, int v)
{
    f98_status_t *s = &sim.status;
    if (!strcmp(name, "battery")) s->battery = (uint8_t)v;
    else if (!strcmp(name, "conn")) s->conn = (uint8_t)v;
    else if (!strcmp(name, "locks")) s->locks = (uint8_t)v;
    else if (!strcmp(name, "charging")) s->charging = v;
    else if (!strcmp(name, "hour")) s->hour = (uint8_t)v;
    else if (!strcmp(name, "minute")) s->minute = (uint8_t)v;
    else if (!strcmp(name, "second")) s->second = (uint8_t)v;
    else if (!strcmp(name, "valid")) s->time_valid = v;
    else if (!strcmp(name, "day")) s->day = (uint8_t)v;
    else if (!strcmp(name, "month")) s->month = (uint8_t)v;
    else if (!strcmp(name, "year")) s->year = (uint16_t)v;
    else if (!strcmp(name, "weekday")) s->weekday = (uint8_t)v;
    else fail("unknown status", name);
}

int main(int argc, char **argv)
{
    FILE *in = stdin;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-o") && i + 1 < argc)
            out_dir = argv[++i];
        else if (!strcmp(argv[i], "-s") && i + 1 < argc)
            scale = atoi(argv[++i]) > 0 ? atoi(argv[i]) : 1;
        else if (!strcmp(argv[i], "-p") && i + 1 < argc) {
            if (!sim_slots_load(argv[++i]))
                return 1;
        } else if (!(in = fopen(argv[i], "r"))) {
            perror(argv[i]);
            return 1;
        }
    }
    sim_reset();
    f98_os_init();
    run(300);

    char line[256];
    while (fgets(line, sizeof line, in)) {
        char cmd[32] = "", a[128] = "", b[64] = "";
        line_no++;
        line[strcspn(line, "#\r\n")] = 0;
        if (sscanf(line, "%31s %127s %63s", cmd, a, b) < 1)
            continue;
        if (!strcmp(cmd, "wait")) run(atoi(a));
        else if (!strcmp(cmd, "tap")) {
            for (int n = *b ? atoi(b) : 1; n > 0; n--) {
                sim_tap(key_of(a));
                run(20);
            }
        } else if (!strcmp(cmd, "down")) f98_os_event(key_of(a), true);
        else if (!strcmp(cmd, "up")) f98_os_event(key_of(a), false);
        else if (!strcmp(cmd, "status")) { status(a, atoi(b)); run(200); }
        else if (!strcmp(cmd, "set")) {
            int k = atoi(a);
            if (k < 0 || k >= F98_SET_COUNT)
                fail("unknown setting", a);
            sim.set[k] = (uint8_t)atoi(b);
            run(200);
        } else if (!strcmp(cmd, "autoplay")) autoplay(atoi(a));
        else if (!strcmp(cmd, "goto")) go_to(a);
        else if (!strcmp(cmd, "shot")) shot(a);
        else if (!strcmp(cmd, "themes")) {
            const f98_theme_t *keep = f98_th;
            for (int i = 0; i < f98_theme_count; i++) {
                char name[200];
                f98_th = &f98_themes[i];
                f98_os_repaint();
                snprintf(name, sizeof name, "%s-%02d", a, i);
                shot(name);
            }
            f98_th = keep;
            f98_os_repaint();
        } else fail("unknown command", cmd);
    }
    if (sim.faults) {
        fprintf(stderr, "%u drawing faults\n", sim.faults);
        return 1;
    }
    return 0;
}
