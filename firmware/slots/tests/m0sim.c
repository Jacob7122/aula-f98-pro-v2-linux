/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Runs the slot player compiled for a Cortex-M0 and counts its cycles.
 *
 *   m0sim PROGRAM.elf FLASH.img WIDTH HEIGHT [PIXELS.raw]
 *
 * Covers the ARMv6-M instructions a compiler uses. Cycles are those of the
 * Cortex-M0 manual with a one-cycle multiplier and memory without wait states.
 * If PIXELS.raw is given, the screen after each frame must equal it.
 */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RAM 0x20000000u
#define DEVICE 0x40000000u

static uint8_t rom[1 << 16], ram[32768];
static uint32_t r[16], dev[16], low_sp = RAM + sizeof ram;
static int N, Z, C, V;
static uint64_t cycles, start;
static uint8_t *flash, *want;
static uint16_t screen[512 * 512];
static long flash_size, want_size;
static unsigned reads, pushes;
static unsigned long read_bytes, pixels;

static _Noreturn void die(const char *f, ...)
{
    va_list a;
    va_start(a, f);
    fprintf(stderr, "m0sim: pc %08x: ", r[15]);
    vfprintf(stderr, f, a);
    fputc('\n', stderr);
    exit(1);
}

static uint8_t *load_file(const char *path, long *size)
{
    FILE *f = fopen(path, "rb");
    if (!f)
        die("cannot read %s", path);
    fseek(f, 0, SEEK_END);
    *size = ftell(f);
    rewind(f);
    uint8_t *p = malloc((size_t)*size + 1);
    if (!p || fread(p, 1, (size_t)*size, f) != (size_t)*size)
        die("cannot read %s", path);
    fclose(f);
    return p;
}

static uint8_t *mem(uint32_t a, uint32_t n, int write)
{
    if (a % (n > 4 ? 1 : n))
        die("unaligned access to %08x", a);
    if (a >= RAM && a - RAM <= sizeof ram - n)
        return ram + (a - RAM);
    if (!write && a <= sizeof rom - n)
        return rom + a;
    die("bad access to %08x", a);
}

static void end_frame(void)
{
    if (!start)
        return;
    printf("%u %lu %lu %u %lu %u\n", dev[5], (unsigned long)(cycles - start), read_bytes, reads, pixels, pushes);
    long size = (long)(dev[7] * dev[8] * 2), at = (long)dev[5] * size;
    if (want && at + size <= want_size && memcmp(want + at, screen, (size_t)size))
        die("frame %u is wrong", dev[5]);
}

static void device(uint32_t n, uint32_t v)
{
    if (n == 3) {
        if (dev[0] > (uint32_t)flash_size || dev[2] > (uint32_t)flash_size - dev[0])
            die("read past the end of the flash");
        memcpy(mem(dev[1], dev[2] < 5 ? 1 : dev[2], 1), flash + dev[0], dev[2]);
        reads++;
        read_bytes += dev[2];
    } else if (n == 4) {
        uint32_t w = dev[2] >> 16, h = dev[2] & 65535;
        const uint8_t *px = mem(dev[0], w * h * 2 < 5 ? 1 : w * h * 2, 0);
        if (!w || !h || dev[1] % dev[7] + w > dev[7] || dev[1] / dev[7] + h > dev[8])
            die("drawing outside the screen");
        for (uint32_t y = 0; y < h; y++)
            memcpy(screen + dev[1] + y * dev[7], px + y * w * 2, w * 2);
        pushes++;
        pixels += w * h;
    } else if (n == 5) {
        end_frame();
        read_bytes = pixels = reads = pushes = 0;
        start = cycles;
    } else if (n == 6) {
        if (v)
            die("the player gave up (%u)", v);
        end_frame();
        printf("stack %u\n", (unsigned)(RAM + sizeof ram - low_sp));
        exit(0);
    }
    dev[n] = v;
}

static uint32_t rd(uint32_t a, uint32_t n)
{
    if (a >= DEVICE && a < DEVICE + 64 && n == 4)
        return dev[(a - DEVICE) / 4];
    const uint8_t *p = mem(a, n, 0);
    return n == 1 ? p[0] : n == 2 ? (uint32_t)(p[0] | p[1] << 8) : (uint32_t)(p[0] | p[1] << 8 | p[2] << 16) | (uint32_t)p[3] << 24;
}

static void wr(uint32_t a, uint32_t n, uint32_t v)
{
    if (a >= DEVICE && a < DEVICE + 64 && n == 4) {
        device((a - DEVICE) / 4, v);
        return;
    }
    uint8_t *p = mem(a, n, 1);
    for (uint32_t i = 0; i < n; i++)
        p[i] = (uint8_t)(v >> 8 * i);
}

static uint32_t nz(uint32_t v)
{
    N = v >> 31;
    Z = !v;
    return v;
}
static uint32_t add(uint32_t a, uint32_t b, uint32_t c)
{
    uint64_t s = (uint64_t)a + b + c;
    uint32_t v = (uint32_t)s;
    C = s >> 32 != 0;
    V = (~(a ^ b) & (a ^ v)) >> 31;
    return nz(v);
}
static uint32_t shift(int kind, uint32_t v, uint32_t n)
{
    if (!n)
        return nz(v);
    switch (kind) {
    case 0: C = n <= 32 ? v >> (32 - n) & 1 : 0; return nz(n < 32 ? v << n : 0);
    case 1: C = n <= 32 ? v >> (n - 1) & 1 : 0; return nz(n < 32 ? v >> n : 0);
    case 2: n = n > 32 ? 32 : n; C = (uint32_t)((int64_t)(int32_t)v >> (n - 1)) & 1; return nz((uint32_t)((int64_t)(int32_t)v >> n));
    default: n &= 31; v = n ? v >> n | v << (32 - n) : v; C = v >> 31; return nz(v);
    }
}
static int holds(uint32_t c)
{
    int t = (const int[]){Z, C, N, V, C && !Z, N == V, !Z && N == V, 1}[c >> 1];
    return c & 1 ? !t : t;
}
static void jump(uint32_t a) { r[15] = a & ~1u; }

/* One instruction; the program counter reads as its address plus 4. */
static void step(void)
{
    uint32_t pc = r[15], op = rd(pc, 2), d = op & 7, a = op >> 3 & 7, b = op >> 6 & 7, i5 = op >> 6 & 31, i8 = op & 255, D = op >> 8 & 7;
    r[15] = pc + 2;
    cycles++;
    switch (op >> 12) {
    case 0: r[d] = shift(op >> 11 & 1, r[a], op >> 11 & 1 && !i5 ? 32 : i5); break;
    case 1:
        if (!(op & 0x800))
            r[d] = shift(2, r[a], i5 ? i5 : 32);
        else {
            uint32_t v = op & 0x400 ? b : r[b];
            r[d] = op & 0x200 ? add(r[a], ~v, 1) : add(r[a], v, 0);
        }
        break;
    case 2: if (op & 0x800) add(r[D], ~i8, 1); else r[D] = nz(i8); break;
    case 3: r[D] = op & 0x800 ? add(r[D], ~i8, 1) : add(r[D], i8, 0); break;
    case 4:
        if (op & 0x800) {
            r[D] = rd(((pc + 4) & ~3u) + i8 * 4, 4);
            cycles++;
        } else if (op & 0x400) {
            uint32_t h = (op >> 4 & 8) | d, m = op >> 3 & 15, v = m == 15 ? pc + 4 : r[m];
            switch (op >> 8 & 3) {
            case 0: v += h == 15 ? pc + 4 : r[h]; /* fall through */
            case 2: if (h == 15) { jump(v); cycles += 2; } else r[h] = v; break;
            case 1: add(r[h], ~v, 1); break;
            default:
                if (!(v & 1))
                    die("jump to ARM code");
                if (op & 0x80)
                    r[14] = (pc + 2) | 1;
                jump(v);
                cycles += 2;
            }
        } else {
            uint32_t x = r[d], y = r[a];
            switch (op >> 6 & 15) {
            case 0: r[d] = nz(x & y); break;
            case 1: r[d] = nz(x ^ y); break;
            case 2: r[d] = shift(0, x, y & 255); break;
            case 3: r[d] = shift(1, x, y & 255); break;
            case 4: r[d] = shift(2, x, y & 255); break;
            case 5: r[d] = add(x, y, (uint32_t)C); break;
            case 6: r[d] = add(x, ~y, (uint32_t)C); break;
            case 7: r[d] = shift(3, x, y & 255); break;
            case 8: nz(x & y); break;
            case 9: r[d] = add(0, ~y, 1); break;
            case 10: add(x, ~y, 1); break;
            case 11: add(x, y, 0); break;
            case 12: r[d] = nz(x | y); break;
            case 13: r[d] = nz(x * y); break;
            case 14: r[d] = nz(x & ~y); break;
            default: r[d] = nz(~y);
            }
        }
        break;
    case 5: {
        uint32_t at = r[a] + r[b];
        cycles++;
        switch (op >> 9 & 7) {
        case 0: wr(at, 4, r[d]); break;
        case 1: wr(at, 2, r[d]); break;
        case 2: wr(at, 1, r[d]); break;
        case 3: r[d] = (uint32_t)(int8_t)rd(at, 1); break;
        case 4: r[d] = rd(at, 4); break;
        case 5: r[d] = rd(at, 2); break;
        case 6: r[d] = rd(at, 1); break;
        default: r[d] = (uint32_t)(int16_t)rd(at, 2);
        }
        break;
    }
    case 6: case 7: case 8: {
        uint32_t n = op >> 12 == 6 ? 4 : op >> 12 == 7 ? 1 : 2, at = r[a] + i5 * n;
        cycles++;
        if (op & 0x800) r[d] = rd(at, n); else wr(at, n, r[d]);
        break;
    }
    case 9:
        cycles++;
        if (op & 0x800) r[D] = rd(r[13] + i8 * 4, 4); else wr(r[13] + i8 * 4, 4, r[D]);
        break;
    case 10: r[D] = (op & 0x800 ? r[13] : (pc + 4) & ~3u) + i8 * 4; break;
    case 11:
        switch (op >> 8 & 15) {
        case 0: r[13] += (op & 127) * (op & 128 ? -4u : 4u); break;
        case 2: r[d] = op & 128 ? (op & 64 ? r[a] & 255 : r[a] & 65535) : op & 64 ? (uint32_t)(int8_t)r[a] : (uint32_t)(int16_t)r[a]; break;
        case 4: case 5:
            for (int i = 8; i >= 0; i--)
                if (op >> i & 1) {
                    r[13] -= 4;
                    wr(r[13], 4, r[i == 8 ? 14 : i]);
                    cycles++;
                }
            break;
        case 10:
            if ((op >> 6 & 3) == 0) r[d] = __builtin_bswap32(r[a]);
            else if ((op >> 6 & 3) == 1) r[d] = (r[a] & 0xFF00FF) << 8 | (r[a] >> 8 & 0xFF00FF);
            else die("instruction %04x", op);
            break;
        case 12: case 13:
            for (int i = 0; i < 9; i++)
                if (op >> i & 1) {
                    uint32_t v = rd(r[13], 4);
                    r[13] += 4;
                    cycles++;
                    if (i < 8) r[i] = v; else { jump(v); cycles += 3; }
                }
            break;
        case 15: break; /* nop */
        default: die("instruction %04x", op);
        }
        if (r[13] < low_sp)
            low_sp = r[13];
        break;
    case 12: {
        uint32_t at = r[D];
        for (int i = 0; i < 8; i++)
            if (op >> i & 1) {
                if (op & 0x800) r[i] = rd(at, 4); else wr(at, 4, r[i]);
                at += 4;
                cycles++;
            }
        if (!(op & 0x800) || !(op >> D & 1))
            r[D] = at;
        break;
    }
    case 13:
        if (D == 7 || (op >> 8 & 15) == 14)
            die("trap %04x", op);
        if (holds(op >> 8 & 15)) {
            jump(pc + 4 + (uint32_t)(int8_t)i8 * 2);
            cycles += 2;
        }
        break;
    case 14:
        if (op & 0x800)
            die("instruction %04x", op);
        jump(pc + 4 + (uint32_t)((int32_t)(op << 21) >> 20));
        cycles += 2;
        break;
    default: {
        uint32_t lo = rd(pc + 2, 2), s = op >> 10 & 1;
        if ((op & 0xF800) != 0xF000 || (lo & 0xD000) != 0xD000)
            die("instruction %04x %04x", op, lo);
        uint32_t off = (op & 1023) << 12 | (lo & 2047) << 1 | (lo >> 13 & 1 ? s : !s) << 23 | (lo >> 11 & 1 ? s : !s) << 22 | (s ? 0xFF000000u : 0);
        r[14] = (pc + 4) | 1;
        jump(pc + 4 + off);
        cycles += 3;
    }
    }
}

int main(int argc, char **argv)
{
    long size;
    if (argc < 5)
        die("usage: m0sim PROGRAM.elf FLASH.img WIDTH HEIGHT [PIXELS.raw]");
    uint8_t *e = load_file(argv[1], &size);
    flash = load_file(argv[2], &flash_size);
    dev[7] = (uint32_t)atoi(argv[3]);
    dev[8] = (uint32_t)atoi(argv[4]);
    dev[9] = (uint32_t)flash_size;
    if (!dev[7] || !dev[8] || dev[7] * dev[8] > sizeof screen / 2)
        die("screen size");
    if (argc > 5)
        want = load_file(argv[5], &want_size);
#define U32(p) ((uint32_t)((p)[0] | (p)[1] << 8 | (p)[2] << 16) | (uint32_t)(p)[3] << 24)
    uint32_t ph = U32(e + 28);
    for (int i = 0; i < (e[44] | e[45] << 8); i++) {
        const uint8_t *h = e + ph + 32 * i;
        uint32_t to = U32(h + 12), n = U32(h + 16);
        if (U32(h) != 1 || !n)
            continue;
        if (to > sizeof rom || n > sizeof rom - to || U32(h + 4) + n > (uint32_t)size)
            die("the program does not fit");
        memcpy(rom + to, e + U32(h + 4), n);
    }
    jump(U32(e + 24));
    r[13] = low_sp;
    r[14] = 0xFFFFFFFF;
    for (;;)
        step();
}
