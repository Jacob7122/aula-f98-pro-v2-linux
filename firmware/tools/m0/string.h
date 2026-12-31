/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The three functions the core needs, for compilers without a C library. */
#ifndef F98_M0_STRING_H
#define F98_M0_STRING_H
#include <stddef.h>
void *memcpy(void *, const void *, size_t);
void *memmove(void *, const void *, size_t);
void *memset(void *, int, size_t);
#endif
