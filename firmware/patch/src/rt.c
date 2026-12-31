/* SPDX-License-Identifier: GPL-2.0-or-later */
/* memcpy and friends, by words where possible. Built with -fno-builtin. */
#include <stdint.h>
#include <string.h>

typedef uint32_t __attribute__((may_alias)) word;

__attribute__((used)) void *memcpy(void *d, const void *s, size_t n)
{
    uint8_t *a = d;
    const uint8_t *b = s;
    if (!(((uintptr_t)a | (uintptr_t)b) & 3))
        for (; n >= 4; n -= 4, a += 4, b += 4)
            *(word *)a = *(const word *)b;
    while (n--)
        *a++ = *b++;
    return d;
}

__attribute__((used)) void *memmove(void *d, const void *s, size_t n)
{
    uint8_t *a = d;
    const uint8_t *b = s;
    if (a <= b)
        return memcpy(d, s, n);
    while (n--)
        a[n] = b[n];
    return d;
}

__attribute__((used)) void *memset(void *d, int c, size_t n)
{
    uint8_t *a = d;
    uint32_t v = (uint8_t)c;
    v |= v << 8;
    v |= v << 16;
    for (; n && ((uintptr_t)a & 3); n--)
        *a++ = (uint8_t)c;
    for (; n >= 4; n -= 4, a += 4)
        *(word *)a = v;
    while (n--)
        *a++ = (uint8_t)c;
    return d;
}
void __aeabi_memcpy(void *d, const void *s, size_t n) { memcpy(d, s, n); }
void __aeabi_memcpy4(void *d, const void *s, size_t n) { memcpy(d, s, n); }
void __aeabi_memcpy8(void *d, const void *s, size_t n) { memcpy(d, s, n); }
void __aeabi_memmove(void *d, const void *s, size_t n) { memmove(d, s, n); }
void __aeabi_memmove4(void *d, const void *s, size_t n) { memmove(d, s, n); }
void __aeabi_memset(void *d, size_t n, int c) { memset(d, c, n); }
void __aeabi_memset4(void *d, size_t n, int c) { memset(d, c, n); }
void __aeabi_memclr(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr4(void *d, size_t n) { memset(d, 0, n); }
void __aeabi_memclr8(void *d, size_t n) { memset(d, 0, n); }
