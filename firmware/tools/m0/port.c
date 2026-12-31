/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Empty hardware functions, used only to link the core and measure it. This
 * is not a port: it drives nothing and must not be flashed. */
#include "../../core/f98_os.h"

volatile uint32_t sink;

void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    sink = (uint32_t)(x + y + w + h) + px[0];
}
uint32_t f98_hal_millis(void) { return sink; }
uint32_t f98_hal_entropy(void) { return sink; }
void f98_hal_status(f98_status_t *st) { st->hour = (uint8_t)sink; }
void f98_hal_set(f98_setting_t key, uint8_t value) { sink = (uint32_t)key + value; }
uint8_t f98_hal_get(f98_setting_t key, uint8_t current) { return sink == key ? 1 : current; }
void f98_hal_capture_keys(bool on) { sink = on; }
uint8_t f98_hal_slot_count(void) { return (uint8_t)sink; }
bool f98_hal_slot_start(uint8_t slot) { return sink == slot; }
void f98_hal_slot_stop(void) { sink = 0; }
bool f98_hal_load(uint8_t *data, size_t size) { data[size - 1] = (uint8_t)sink; return sink; }
void f98_hal_save(const uint8_t *data, size_t size) { sink = data[size - 1]; }
void f98_hal_factory_reset(void) { sink = 0; }

void port_main(void)
{
    f98_os_init();
    for (;;) {
        f98_os_event((f98_input_t)sink, sink & 1);
        f98_os_tick();
    }
}

#ifdef __clang__
/* clang comes without the ARM helper library, so here are the parts needed. */
#include <string.h>
__attribute__((used)) void *memcpy(void *d, const void *s, size_t n)
{
    volatile uint8_t *a = d;
    const uint8_t *b = s;
    while (n--)
        *a++ = *b++;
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
__attribute__((used)) void *memset(void *d, int c, size_t n)
{
    volatile uint8_t *a = d;
    while (n--)
        *a++ = (uint8_t)c;
    return d;
}
void __aeabi_memcpy(void *d, const void *s, size_t n) { memcpy(d, s, n); }
void __aeabi_memcpy4(void *d, const void *s, size_t n) { memcpy(d, s, n); }
void __aeabi_memset(void *d, size_t n, int c) { memset(d, c, n); }
void __aeabi_memclr(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr4(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr8(void *d, size_t n) { memset(d, 0, n); }

/* Quotient in r0, remainder in r1. */
uint64_t __aeabi_uidivmod(uint32_t n, uint32_t d)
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
uint32_t __aeabi_uidiv(uint32_t n, uint32_t d) { return (uint32_t)__aeabi_uidivmod(n, d); }
uint64_t __aeabi_idivmod(int32_t n, int32_t d)
{
    uint64_t u = __aeabi_uidivmod(n < 0 ? 0u - (uint32_t)n : (uint32_t)n,
                                  d < 0 ? 0u - (uint32_t)d : (uint32_t)d);
    uint32_t q = (uint32_t)u, r = (uint32_t)(u >> 32);
    if ((n < 0) != (d < 0))
        q = 0u - q;
    if (n < 0)
        r = 0u - r;
    return (uint64_t)r << 32 | q;
}
int32_t __aeabi_idiv(int32_t n, int32_t d) { return (int32_t)(uint32_t)__aeabi_idivmod(n, d); }
#endif
