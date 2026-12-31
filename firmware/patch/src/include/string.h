/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The compiler comes without a C library; rt.c has these three. */
#ifndef PATCH_STRING_H
#define PATCH_STRING_H
#include <stddef.h>
void *memcpy(void *, const void *, size_t);
void *memmove(void *, const void *, size_t);
void *memset(void *, int, size_t);
#endif
