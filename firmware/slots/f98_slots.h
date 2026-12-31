/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Up to 8 picture slots in a region of external flash, and their player.
 *
 * The region is chosen by whoever ports this. Where the stock firmware keeps
 * its own pictures and settings is not known, so there is no default: anything
 * in the region is lost once a slot is written. Nothing is written before that.
 *
 *   sectors 0 and 1   two copies of the directory; the valid one with the
 *                     higher number counts
 *   sectors 2...      clips, each in one piece from the start of a sector
 *
 * Directory: "F98D", u32 number, u32 size of the region, u32 zero, 8 entries
 * (u32 first sector, u32 size in bytes, u32 checksum and u32 header checksum
 * of the clip; all zero if empty), u32 CRC-32 of the 144 bytes before.
 *
 * A clip goes to free sectors, so the clip it replaces stays in use while it is
 * written and checked. Only then the older directory copy is replaced. If power
 * is lost at any point, one valid directory is left and every clip in it is whole.
 * This needs enough free sectors in one piece beside the old clip; if there are
 * not, writing is refused, and emptying a slot makes room.
 */
#ifndef F98_SLOTS_H
#define F98_SLOTS_H

#include "f98a.h"

#define F98_SLOTS 8
#define F98_SECTOR 4096u /* smallest part that can be erased */
#define F98_PAGE 256u    /* largest part that can be programmed at once */

/* All addresses are chip addresses. Each function returns once the chip is
 * done, or false on failure. */
typedef struct {
    bool (*read)(uint32_t addr, void *data, uint32_t length);
    /* 1-256 bytes that do not cross a page */
    bool (*program)(uint32_t addr, const void *data, uint32_t length);
    bool (*erase)(uint32_t addr); /* one sector; takes 50 to 400 ms */
} f98_flash_t;

typedef enum {
    F98_SLOTS_OK,
    F98_SLOTS_BUSY,  /* not finished: call again */
    F98_SLOTS_ARG,   /* bad slot, size or order of calls */
    F98_SLOTS_FULL,  /* no free piece is large enough */
    F98_SLOTS_FLASH, /* the chip failed */
    F98_SLOTS_BAD    /* the clip is damaged or does not fit the screen */
} f98_slots_err_t;

typedef struct {
    const f98_flash_t *flash;
    uint32_t start, size;  /* the region */
    uint32_t number;       /* of the current directory */
    uint32_t base;         /* chip address of the clip that is open */
    uint32_t first, length, done, crc; /* clip being written */
    uint32_t due;          /* when the current frame appeared, or should have */
    uint16_t w, h;
    uint8_t dir;           /* copy in use: 0 or 1; 2 if there is none */
    uint8_t slot;          /* being shown, or 0 */
    uint8_t target;        /* slot being written, or 0 */
    uint8_t state;         /* of the player */
    f98a_t clip;
} f98_slots_t;

/* The region starts on a sector and has at least 3 of them. Clips must be
 * w x h pixels. Only reads. */
bool f98_slots_init(f98_slots_t *s, const f98_flash_t *flash, uint32_t start, uint32_t size,
                    uint16_t w, uint16_t h);

/* Size of the clip in slot 1-8, or 0. */
uint32_t f98_slots_size(const f98_slots_t *s, uint8_t slot);

/* ---- Showing ---- */

/* False if the slot is empty or its clip cannot be used. */
bool f98_slots_start(f98_slots_t *s, uint8_t slot, uint32_t now);
void f98_slots_stop(f98_slots_t *s);
/* Call often. Unpacks at most one strip, so the keyboard is never held up for
 * long; returns true if there is more to do right away. */
bool f98_slots_tick(f98_slots_t *s, uint32_t now, f98a_push_t push);
/* The clip turned out to be damaged while playing: show the clock instead. */
bool f98_slots_failed(const f98_slots_t *s);

/* ---- Writing ---- */
/* begin, then write until all `size` bytes are there, then finish until it no
 * longer returns BUSY. Playing stops; if the slot shown is still wanted after
 * finish or abort, it starts again. After any error the old clip is still there. */
f98_slots_err_t f98_slots_begin(f98_slots_t *s, uint8_t slot, uint32_t size);
f98_slots_err_t f98_slots_write(f98_slots_t *s, const void *data, uint32_t length);
f98_slots_err_t f98_slots_finish(f98_slots_t *s);
void f98_slots_abort(f98_slots_t *s);

/* Empty a slot. */
f98_slots_err_t f98_slots_clear(f98_slots_t *s, uint8_t slot);

#endif
