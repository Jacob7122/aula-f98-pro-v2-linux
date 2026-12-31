/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_link.h"

#include <string.h>

#include "../core/f98_data.h"
#include "../core/f98_os.h"
#include "../slots/f98a.h"
#if F98_LINK_SLOTS
#include "../slots/f98_slots_hal.h"
#endif

#define MAJOR 1
#define MINOR 0
#define REPLY 0x80
#define SUM_AT 30
#define BLOCK 24u /* bytes of a clip in one report */
#define IDLE_MS 30000u /* an upload without reports is given up */
#define CHIP_MS 5000u  /* no erase takes this long: the chip is broken */

enum { IDENTIFY = 1, STATUS, TIME, GET, SET, LIST, BEGIN, WRITE, FINISH, ABORT, ERASE };

/* The first six are those of f98_slots_err_t. */
enum { OK, BUSY, ARG, FULL, FLASH, BAD, GONE, STRANGER, UNKNOWN, MISSING, SUM, NO_SLOTS };

enum { IDLE, RECEIVE, DIRECTORY, CHECK, STORE, CLOSE }; /* state */

static struct {
    uint8_t reply[F98_LINK_REPORT]; /* the last one, kept in case it gets lost */
    uint8_t nonce[4];
    uint8_t tag;
    bool known; /* the computer has asked who this is */
    bool reply_due;
#if F98_LINK_SLOTS
    bool ack_due, gap_told, closing;
    uint8_t ack_session, ack_status;
    uint8_t state, result, session, slot;
    uint8_t old_dir;
    uint32_t old_number;
    uint32_t length, sum; /* of the clip, as announced */
    uint32_t got, crc;    /* received so far */
    uint32_t heard;       /* time of the last report of this upload */
    uint32_t started;     /* time of the last erase or program */
    uint32_t erased;      /* address of a sector that is ready to be written */
    uint32_t dir_at, new_at; /* addresses of the two below, if they are in use */
    bool dir_held, new_held;
    uint8_t dir[148]; /* copy of the directory, readable while the chip is busy */
    uint8_t ring[F98_LINK_RING]; /* later the new directory */
#endif
} l;

static void put16(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
}

static bool same(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    while (n && *a == *b)
        a++, b++, n--;
    return !n;
}

static void seal(uint8_t *r) { put16(r + SUM_AT, f98a_crc32(0, r, SUM_AT)); }

/* ---- Pictures ------------------------------------------------------------ */

#if F98_LINK_SLOTS

#define NOWHERE 0xFFFFFFFFu

static uint32_t get24(const uint8_t *p) { return f98a_get16(p) | (uint32_t)p[2] << 16; }
static void put24(uint8_t *p, uint32_t v)
{
    put16(p, v);
    p[2] = (uint8_t)(v >> 16);
}

_Static_assert(F98_LINK_RING % F98_PAGE == 0 && F98_LINK_RING >= 2 * F98_PAGE, "F98_LINK_RING");
_Static_assert((int)BUSY == F98_SLOTS_BUSY && (int)ARG == F98_SLOTS_ARG && (int)FULL == F98_SLOTS_FULL &&
               (int)FLASH == F98_SLOTS_FLASH && (int)BAD == F98_SLOTS_BAD, "same numbers");

/* f98_slots.c expects a flash that waits. These functions let it believe so:
 * sectors were erased before it asks, and the directory it writes goes to RAM
 * first and from there to the chip in one piece. While a job runs, f98_slots.target
 * is set, so the player pauses and never needs the chip. */
bool f98_flash_read(uint32_t addr, void *data, uint32_t length)
{
    if (l.new_held && addr - l.new_at < sizeof l.dir && length <= sizeof l.dir - (addr - l.new_at))
        memcpy(data, l.ring + (addr - l.new_at), length);
    else if (l.dir_held && addr - l.dir_at < sizeof l.dir && length <= sizeof l.dir - (addr - l.dir_at))
        memcpy(data, l.dir + (addr - l.dir_at), length);
    else
        return !f98_chip_busy() && f98_chip_read(addr, data, length);
    return true;
}

static bool start_program(uint32_t addr, const void *data, uint32_t length)
{
    l.started = f98_hal_millis();
    return !f98_chip_busy() && f98_chip_program(addr, data, length);
}

bool f98_flash_program(uint32_t addr, const void *data, uint32_t length)
{
    if (!l.new_held || addr - l.new_at >= F98_SECTOR)
        return start_program(addr, data, length);
    if (length > sizeof l.dir || addr - l.new_at > sizeof l.dir - length)
        return false;
    memcpy(l.ring + (addr - l.new_at), data, length);
    return true;
}

bool f98_flash_erase(uint32_t addr)
{
    bool ready = addr == l.erased;
    l.erased = NOWHERE;
    return ready;
}

static bool start_erase(uint32_t addr)
{
    l.started = f98_hal_millis();
    l.erased = addr;
    return f98_chip_erase(addr);
}

static uint32_t dir_address(uint32_t copy) { return f98_slots.start + copy * F98_SECTOR; }

static void end(uint8_t result)
{
    f98_slots_abort(&f98_slots);
    l.state = IDLE;
    l.result = result;
    l.new_held = false;
    l.erased = NOWHERE;
}

/* End once the chip is done with what it is doing. */
static void close(uint8_t result)
{
    l.state = CLOSE;
    l.result = result;
}

static uint32_t next_block(void) { return (l.got + BLOCK - 1) / BLOCK; }
/* The computer may send the blocks before this one. */
static uint32_t limit_block(void) { return (f98_slots.done + F98_LINK_RING) / BLOCK; }

static void receive(void)
{
    uint32_t at = f98_slots.done, addr = f98_slots.start + f98_slots.first * F98_SECTOR + at;
    if (at == l.length) {
        if (!l.closing)
            return;
        l.old_dir = f98_slots.dir;
        l.old_number = f98_slots.number;
        l.state = start_erase(dir_address(f98_slots.dir == 0)) ? DIRECTORY : CLOSE;
        if (l.state == CLOSE)
            l.result = FLASH;
        return;
    }
    if (addr % F98_SECTOR == 0 && l.erased != addr) {
        if (!start_erase(addr))
            close(FLASH);
        return;
    }
    uint32_t n = F98_PAGE - addr % F98_PAGE;
    if (n > l.length - at)
        n = l.length - at;
    if (l.got - at < n)
        return;
    uint8_t e = (uint8_t)f98_slots_write(&f98_slots, l.ring + at % F98_LINK_RING, n);
    if (e)
        close(e);
    l.ack_due = true; /* there is room again */
    l.ack_session = l.session;
    l.ack_status = OK;
}

/* The new directory is in l.ring: write it. */
static void store(f98_slots_err_t e)
{
    if (e) {
        close((uint8_t)e);
        return;
    }
    f98_slots.target = l.slot; /* the player keeps waiting */
    l.state = STORE;
    if (!start_program(l.new_at, l.ring, sizeof l.dir))
        l.started -= CHIP_MS; /* found out below, by reading */
}

static bool stored(void)
{
    uint8_t part[37];
    _Static_assert(sizeof l.dir % sizeof part == 0, "whole parts");
    for (uint32_t i = 0; i < sizeof l.dir; i += sizeof part)
        if (!f98_chip_read(l.new_at + i, part, sizeof part) || !same(part, l.ring + i, sizeof part))
            return false;
    return true;
}

static void work(void)
{
    f98_slots_err_t e;
    if (l.state == RECEIVE && !l.closing && f98_hal_millis() - l.heard >= IDLE_MS)
        close(GONE);
    if (l.state == IDLE)
        return;
    if (f98_chip_busy()) {
        if (f98_hal_millis() - l.started >= CHIP_MS) {
            if (l.state == STORE) {
                f98_slots.dir = l.old_dir;
                f98_slots.number = l.old_number;
            }
            end(FLASH);
        }
        return;
    }
    switch (l.state) {
    case RECEIVE: receive(); break;
    case DIRECTORY:
        l.new_at = l.erased;
        l.new_held = true;
        memset(l.ring, 0xFF, sizeof l.dir);
        if (l.length) {
            l.state = CHECK;
            break;
        }
        f98_slots_abort(&f98_slots);
        store(f98_slots_clear(&f98_slots, l.slot));
        break;
    case CHECK:
        e = f98_slots_finish(&f98_slots);
        if (e != F98_SLOTS_BUSY)
            store(e);
        break;
    case STORE:
        if (stored()) {
            memcpy(l.dir, l.ring, sizeof l.dir);
            l.dir_at = l.new_at;
            l.dir_held = true;
            end(OK);
        } else { /* the old directory is still valid */
            f98_slots.dir = l.old_dir;
            f98_slots.number = l.old_number;
            end(FLASH);
        }
        break;
    default: end(l.result); break;
    }
}

static uint8_t begin(const uint8_t *q, uint8_t *body)
{
    uint8_t session = q[3], slot = q[4], status = OK;
    uint32_t length = f98a_get32(q + 5), sum = f98a_get32(q + 9);
    if (!session)
        return ARG;
    if (l.state == RECEIVE && l.slot == slot && l.length == length && l.sum == sum) {
        l.heard = f98_hal_millis(); /* go on with it */
        l.gap_told = false;
    } else if (l.state != IDLE) {
        status = BUSY;
    } else if (session == l.session) {
        status = GONE; /* a late copy of a report whose upload is over */
    } else {
        status = (uint8_t)f98_slots_begin(&f98_slots, slot, length);
        if (status)
            return status;
        l.state = RECEIVE;
        l.result = BUSY;
        l.session = session;
        l.slot = slot;
        l.length = length;
        l.sum = sum;
        l.got = l.crc = 0;
        l.gap_told = l.closing = l.ack_due = false;
        l.heard = f98_hal_millis();
    }
    body[0] = l.state == CLOSE ? 0 : l.session;
    if (!status) {
        put24(body + 1, next_block());
        put24(body + 4, limit_block());
    }
    return status;
}

static void write(const uint8_t *q)
{
    uint8_t session = q[2];
    l.ack_session = session;
    if (session != l.session || l.state == IDLE || l.state == CLOSE || !l.length) {
        l.ack_status = GONE;
        l.ack_due = true;
        return;
    }
    l.ack_status = OK;
    l.heard = f98_hal_millis();
    uint32_t block = get24(q + 3), next = next_block();
    if (block != next || l.got == l.length || block >= limit_block()) {
        /* Say it once for a gap: all that is still on its way comes too early as well. */
        if (block <= next || !l.gap_told)
            l.ack_due = true;
        if (block > next)
            l.gap_told = true;
        return;
    }
    uint32_t n = l.length - l.got < BLOCK ? l.length - l.got : BLOCK;
    for (uint32_t i = 0; i < n; i++)
        l.ring[(l.got + i) % F98_LINK_RING] = q[6 + i];
    l.crc = f98a_crc32(l.crc, q + 6, n);
    l.got += n;
    l.gap_told = false;
}

static uint8_t finish(uint8_t session, uint8_t *body)
{
    if (!session || session != l.session || !l.length)
        return GONE;
    if (l.state != RECEIVE || l.closing)
        return OK; /* under way or over: STATUS tells */
    l.heard = f98_hal_millis();
    if (l.got != l.length) {
        put24(body, next_block());
        return MISSING;
    }
    if (l.crc != l.sum) {
        close(SUM);
        return SUM;
    }
    l.closing = true;
    return OK;
}

static uint8_t give_up(uint8_t session)
{
    if (!session || session != l.session || l.state == IDLE || l.state == CLOSE)
        return GONE;
    if (l.state != RECEIVE || l.closing)
        return BUSY; /* too late, and over in a moment */
    close(GONE);
    return OK;
}

static uint8_t erase(uint8_t session, uint8_t slot)
{
    if (!session || slot < 1 || slot > F98_SLOTS)
        return ARG;
    if (session == l.session)
        return GONE;
    if (l.state != IDLE)
        return BUSY;
    l.session = session;
    l.slot = slot;
    l.length = 0;
    l.result = OK;
    if (!f98_slots_size(&f98_slots, slot))
        return OK;
    uint8_t shown = f98_slots.slot;
    f98_slots.target = slot; /* pauses the player */
    if (shown)
        f98_slots_start(&f98_slots, shown, f98_hal_millis());
    l.old_dir = f98_slots.dir;
    l.old_number = f98_slots.number;
    l.result = BUSY;
    if (start_erase(dir_address(f98_slots.dir == 0)))
        l.state = DIRECTORY;
    else
        close(FLASH);
    return OK;
}

static uint8_t list(uint8_t first, uint8_t *body)
{
    body[0] = f98_hal_slot_count();
    body[1] = first;
    uint32_t v = f98_slots.size;
    for (int i = 0; i < 6; i++) {
        if (first)
            v = f98_slots_size(&f98_slots, first <= F98_SLOTS ? (uint8_t)(first + i) : 0);
        put16(body + 2 + 4 * i, v);
        put16(body + 4 + 4 * i, v >> 16);
        if (!first)
            break;
    }
    return OK;
}

static void slots_init(void)
{
    l.erased = NOWHERE;
    if (!f98_slots.size || f98_slots.dir > 1)
        return;
    l.dir_at = dir_address(f98_slots.dir);
    l.dir_held = f98_chip_read(l.dir_at, l.dir, sizeof l.dir);
}

#endif

/* ---- Requests -------------------------------------------------------------- */

static void identify(const uint8_t *q, uint8_t *body)
{
    static const char version[7] = F98_VERSION;
    memcpy(l.nonce, q + 7, 4);
    memcpy(body, "F98 OS", 6);
    memcpy(body + 6, l.nonce, 4);
    body[10] = MAJOR;
    body[11] = MINOR;
    put16(body + 12, F98_W);
    put16(body + 14, F98_H);
    body[16] = f98_hal_slot_count();
    body[17] = F98_SET_COUNT;
    body[18] = BLOCK;
    memcpy(body + 19, version, sizeof version);
}

static uint8_t status(uint8_t *body)
{
    f98_status_t st;
    memset(&st, 0, sizeof st);
    f98_hal_status(&st);
#if F98_LINK_SLOTS
    body[0] = l.state == IDLE ? 0 : l.state == RECEIVE && !l.closing ? 1 : 2;
    body[1] = l.state == IDLE ? l.result : BUSY;
    body[2] = l.session;
    body[3] = l.slot;
#endif
    put16(body + 4, st.year);
    body[6] = st.month;
    body[7] = st.day;
    body[8] = st.weekday;
    body[9] = st.hour;
    body[10] = st.minute;
    body[11] = st.second;
    body[12] = (uint8_t)(st.time_valid | st.charging << 1);
    body[13] = st.battery;
    body[14] = st.conn;
    body[15] = st.locks;
    return OK;
}

static uint8_t set_time(const uint8_t *p)
{
    uint16_t year = f98a_get16(p);
    uint8_t month = p[2], day = p[3], days = month == 2 ? (year % 4 ? 28 : 29) : (uint8_t)(30 + ((month + (month > 7)) & 1));
    if (year < 2000 || year > 2099 || month < 1 || month > 12 || day < 1 || day > days || p[4] > 23 || p[5] > 59 ||
        p[6] > 59)
        return ARG;
    return f98_link_set_time(year, month, day, p[4], p[5], p[6]) ? OK : ARG;
}

static uint8_t get_settings(uint8_t first, uint8_t *body)
{
    body[0] = F98_SET_COUNT;
    body[1] = first;
    for (int i = first, at = 2; i < F98_SET_COUNT && at < 26; i++, at += 2) {
        f98_setting_t key = (f98_setting_t)i;
        body[at] = f98_hal_get(key, f98_os_setting(key));
        body[at + 1] = f98_value_count(key);
    }
    return OK;
}

/* The core notices the change and stores it, as with a change by an Fn key. */
static uint8_t set_setting(uint8_t key, uint8_t value)
{
    if (key >= F98_SET_COUNT || key == F98_SET_PONG_LEVEL || value >= f98_value_count((f98_setting_t)key))
        return ARG;
    f98_hal_set((f98_setting_t)key, value);
    return OK;
}

static uint8_t answer(const uint8_t *q, uint8_t *body)
{
    switch (q[1]) {
    case STATUS: return status(body);
    case TIME: return set_time(q + 3);
    case GET: return get_settings(q[3], body);
    case SET: return set_setting(q[3], q[4]);
#if F98_LINK_SLOTS
    case LIST: return list(q[3], body);
    case BEGIN: return begin(q, body);
    case FINISH: return finish(q[3], body);
    case ABORT: return give_up(q[3]);
    case ERASE: return erase(q[3], q[4]);
#else
    case LIST:
    case BEGIN:
    case FINISH:
    case ABORT:
    case ERASE: return NO_SLOTS;
#endif
    default: return UNKNOWN;
    }
}

void f98_link_receive(const uint8_t *q, uint8_t length)
{
    if (length != F98_LINK_REPORT || q[0] != F98_LINK_MAGIC || q[1] & REPLY ||
        f98a_get16(q + SUM_AT) != (f98a_crc32(0, q, SUM_AT) & 0xFFFF))
        return;
    if (q[1] == WRITE) {
#if F98_LINK_SLOTS
        write(q);
#endif
        return;
    }
    uint8_t step = (uint8_t)(q[2] - l.tag);
    if (q[1] == IDENTIFY) {
        if (!same(q + 3, (const uint8_t *)"F98?", 4))
            return;
        if (l.known && same(q + 7, l.nonce, 4) && step)
            return; /* a late copy */
    } else if (l.known) {
        if (step >= 128)
            return; /* a late copy: doing it again could undo something newer */
        if (!step) {
            l.reply_due = l.reply[1] == (q[1] | REPLY);
            return;
        }
    }
    uint8_t *r = l.reply;
    memset(r, 0, sizeof l.reply);
    if (q[1] == IDENTIFY) {
        l.known = true;
        identify(q, r + 4);
    } else {
        r[3] = l.known ? answer(q, r + 4) : STRANGER;
    }
    l.tag = q[2];
    r[0] = F98_LINK_MAGIC;
    r[1] = q[1] | REPLY;
    r[2] = q[2];
    seal(r);
    l.reply_due = true;
}

/* ---- Main loop --------------------------------------------------------------- */

void f98_link_init(void)
{
    memset(&l, 0, sizeof l);
#if F98_LINK_SLOTS
    slots_init();
#endif
}

void f98_link_task(void)
{
    if (l.reply_due)
        l.reply_due = !f98_link_send(l.reply);
#if F98_LINK_SLOTS
    else if (l.ack_due) {
        uint8_t r[F98_LINK_REPORT] = {F98_LINK_MAGIC, WRITE | REPLY, l.ack_session, l.ack_status};
        if (l.ack_status == OK) {
            put24(r + 4, next_block());
            put24(r + 7, limit_block());
            r[10] = l.gap_told;
        }
        seal(r);
        l.ack_due = !f98_link_send(r);
    }
    work();
#endif
}
