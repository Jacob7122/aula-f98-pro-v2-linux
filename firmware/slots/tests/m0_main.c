/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Program for m0sim: plays a clip once through and reports each frame. The
 * "external flash" and the "screen" are devices of the simulator and take no
 * time, so the cycles counted are those of the decoder and player alone. */
#include <stddef.h>

#include "../f98_slots.h"

#define REG(n) (((volatile uint32_t *)0x40000000)[n])
enum { SRC, DST, LEN, READ, PUSH, FRAME, END, WIDTH, HEIGHT, SIZE };

static f98_slots_t slots;

static bool rd(uint32_t addr, void *data, uint32_t length)
{
    REG(SRC) = addr;
    REG(DST) = (uint32_t)(uintptr_t)data;
    REG(LEN) = length;
    REG(READ) = 1;
    return true;
}
static bool program(uint32_t addr, const void *data, uint32_t length)
{
    (void)addr, (void)data, (void)length;
    return false;
}
static bool erase(uint32_t addr) { return addr == 1; }

static void push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    REG(SRC) = (uint32_t)(uintptr_t)px;
    REG(DST) = (uint32_t)(y * (int32_t)REG(WIDTH) + x);
    REG(LEN) = (uint32_t)w << 16 | (uint32_t)h;
    REG(PUSH) = 1;
}

void _start(void)
{
    static const f98_flash_t flash = {rd, program, erase};
    uint32_t now = 0;
    if (!f98_slots_init(&slots, &flash, 0, REG(SIZE), (uint16_t)REG(WIDTH), (uint16_t)REG(HEIGHT)) ||
        !f98_slots_start(&slots, 1, now))
        REG(END) = 1;
    for (uint32_t n = 0;; n++) {
        REG(FRAME) = n; /* counted from here */
        while (f98_slots_tick(&slots, now, push))
            ;
        if (f98_slots_failed(&slots))
            REG(END) = 2;
        if (n + 1 == slots.clip.frames)
            REG(END) = 0;
        now += slots.clip.delay;
    }
}

__attribute__((used)) void *memset(void *d, int c, size_t n)
{
    volatile uint8_t *a = d;
    while (n--)
        *a++ = (uint8_t)c;
    return d;
}
__attribute__((used)) void *memmove(void *d, const void *s, size_t n)
{
    volatile uint8_t *a = d;
    const uint8_t *b = s;
    if ((const uint8_t *)d < b)
        while (n--)
            *a++ = *b++;
    else
        while (n--)
            a[n] = b[n];
    return d;
}
__attribute__((used)) void *memcpy(void *d, const void *s, size_t n) { return memmove(d, s, n); }
void __aeabi_memcpy(void *d, const void *s, size_t n) { memmove(d, s, n); }
void __aeabi_memcpy4(void *d, const void *s, size_t n) { memmove(d, s, n); }
void __aeabi_memmove(void *d, const void *s, size_t n) { memmove(d, s, n); }
void __aeabi_memset(void *d, size_t n, int c) { memset(d, c, n); }
void __aeabi_memclr(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr4(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr8(void *d, size_t n) { memset(d, 0, n); }

/* Only for the 32-bit remainders by constants that clang does not expand. */
__attribute__((used)) uint64_t __aeabi_uidivmod(uint32_t n, uint32_t d)
{
    uint32_t q = 0, r = 0;
    for (int i = 31; i >= 0; i--) {
        r = r << 1 | ((n >> i) & 1);
        if (r >= d) {
            r -= d;
            q |= 1ul << i;
        }
    }
    return (uint64_t)r << 32 | q;
}
