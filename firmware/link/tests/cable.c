/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * The pretend keyboard at the end of a pipe; tests/test_f98os.py of the desktop app
 * is the computer. Commands on stdin, numbers little-endian:
 *   R report[32]        the report arrives
 *   T u32               time passes, in microseconds -> u32 n, n reports
 *   L i32               power fails at the n-th erase or program from now, -1 = never
 *   B                   power off (if it is not) and on again
 *   C u8 slot           -> u32 size, the clip as a restart would find it
 *   Q                   -> u32[8]: faults, most chip operations in a pass, power is off,
 *                       slot on the screen, saves, writes of the flash, settings changed, resets
 *   V u32 u32 u32       erase, program and main loop time in microseconds
 *   G u8 key            -> u8, the setting as the core has it
 *   D u8 slot           -> u32 n, then n decoded frames of F98_W * F98_H * 2 bytes
 */
#include "board.h"

static uint8_t clip[F98_SLOTS_SIZE];

static uint16_t screen[F98_W * F98_H];

static bool from_clip(void *ctx, uint32_t offset, void *data, uint32_t length)
{
    (void)ctx;
    return offset <= sizeof clip && length <= sizeof clip - offset && memcpy(data, clip + offset, length);
}

static void draw(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    for (int i = 0; i < h; i++)
        memcpy(screen + (y + i) * F98_W + x, px + i * w, (size_t)w * 2);
}

static void in(void *p, size_t n)
{
    if (fread(p, 1, n, stdin) != n)
        exit(0);
}
static void out(const void *p, size_t n) { fwrite(p, 1, n, stdout); }

static void decode(uint8_t slot)
{
    static f98a_t d;
    uint32_t size = stored_clip(slot, clip), n = 0;
    if (size && f98a_open(&d, from_clip, NULL, size))
        n = d.frames;
    out(&n, 4);
    for (uint16_t i = 0; i < n; i++) {
        if (!f98a_frame(&d, i))
            exit(3);
        f98a_result_t r;
        while ((r = f98a_strip(&d, draw)) == F98A_MORE)
            ;
        if (r != F98A_DONE)
            exit(3);
        out(screen, sizeof screen);
    }
}

int main(void)
{
    uint8_t b[F98_LINK_REPORT];
    uint32_t v[8];
    int c;
    static uint32_t rest;
    board_init();
    while ((c = getchar()) != EOF) {
        switch (c) {
        case 'R':
            in(b, sizeof b);
            if (!nor_off)
                f98_link_receive(b, sizeof b);
            break;
        case 'T':
            in(v, 4);
            for (rest += v[0]; rest >= pass_us; rest -= pass_us)
                pass();
            out(&sent_count, 4);
            out(sent, sent_count * sizeof sent[0]);
            sent_count = 0;
            break;
        case 'L':
            in(v, 4);
            nor_steps = (int32_t)v[0];
            break;
        case 'B': power_on(); break;
        case 'C':
            in(b, 1);
            v[0] = stored_clip(b[0], clip);
            out(v, 4);
            out(clip, v[0]);
            break;
        case 'Q':
            v[0] = faults + nor_faults;
            v[1] = most_ops;
            v[2] = nor_off;
            v[3] = f98_slots.slot;
            v[4] = saves;
            v[5] = nor_writes;
            v[6] = pushes;
            v[7] = resets;
            out(v, sizeof v);
            break;
        case 'V':
            in(v, 12);
            erase_us = v[0], program_us = v[1], pass_us = v[2];
            break;
        case 'G':
            in(b, 1);
            b[0] = f98_os_setting((f98_setting_t)(b[0] % F98_SET_COUNT));
            out(b, 1);
            break;
        case 'D':
            in(b, 1);
            decode(b[0]);
            break;
        default: return 2;
        }
        fflush(stdout);
    }
    return 0;
}
