/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Hostile and broken reports against the link, with sanitizers on.
 *   test_link [SEED ROUNDS]
 */
#include "board.h"

#define CHECK(x) \
    do { \
        if (!(x)) { \
            fprintf(stderr, "%s:%d: %s (seed %u)\n", __FILE__, __LINE__, #x, seed); \
            exit(1); \
        } \
    } while (0)

enum { IDENTIFY = 1, STATUS, TIME, GET, SET, LIST, BEGIN, WRITE, FINISH, ABORT, ERASE };
enum { OK, BUSY, ARG, FULL, FLASH, BAD, GONE, STRANGER, UNKNOWN, MISSING, SUM };

static unsigned seed = 1;
static uint8_t tag, session, r[32];

static uint32_t rnd(uint32_t n)
{
    static uint32_t x;
    if (!x)
        x = seed * 2654435761u | 1;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return x % n;
}

static void put(uint8_t *p, uint32_t v, int n)
{
    while (n--)
        *p++ = (uint8_t)v, v >>= 8;
}

/* A clip of one colour with a second frame that changes nothing. */
static uint32_t make_clip(uint8_t *p, uint16_t colour)
{
    uint32_t rows = (F98_H + 1) / 2, at = F98A_HEADER + 24;
    memset(p, 0, at);
    memcpy(p, "F98A\1\2", 6);
    put(p + 8, F98_W, 2);
    put(p + 10, F98_H, 2);
    put(p + 12, 2, 2);
    put(p + 64, at, 4);
    put(p + 68, 100, 2);
    for (uint32_t i = 0; i < rows; i++) {
        uint32_t left = F98_W * (i == rows - 1 && F98_H % 2 ? 1 : 2) - 1, start = at;
        at += 2;
        p[at++] = 0;
        put(p + at, colour, 2);
        at += 2;
        for (; left; left -= left > 33 ? 32 : left == 33 ? 31 : left) {
            uint32_t n = left > 33 ? 32 : left == 33 ? 31 : left;
            if (n == 1) {
                p[at++] = 0;
                put(p + at, colour, 2);
                at += 2;
            } else {
                p[at++] = (uint8_t)(0xC0 | (n - 2));
                p[at++] = 0;
            }
        }
        put(p + start, at - start - 2, 2);
    }
    put(p + 72, at, 4);
    put(p + 76, 100, 2);
    memset(p + at, 0, rows * 2);
    at += rows * 2;
    put(p + 80, at, 4);
    put(p + 16, at, 4);
    put(p + 20, f98a_crc32(0, p + 64, at - 64), 4);
    put(p + 60, f98a_crc32(0, p, 60), 4);
    return at;
}

static void seal(uint8_t *q) { put(q + 30, f98a_crc32(0, q, 30), 2); }

static void post(uint8_t cmd, uint8_t second, const void *body, size_t n)
{
    uint8_t q[32] = {F98_LINK_MAGIC, cmd, second};
    memcpy(q + 3, body, n);
    seal(q);
    f98_link_receive(q, 32);
}

/* One request; the answer is in r. Acknowledgements on the way are skipped. */
static uint8_t ask(uint8_t cmd, const void *body, size_t n)
{
    post(cmd, ++tag, body, n);
    for (int i = 0; i < 5; i++) {
        sent_count = 0;
        pass();
        if (sent_count && sent[0][1] == (cmd | 0x80)) {
            memcpy(r, sent[0], 32);
            CHECK(r[0] == F98_LINK_MAGIC && r[2] == tag && f98a_get16(r + 30) == (f98a_crc32(0, r, 30) & 0xFFFF));
            return r[3];
        }
    }
    CHECK(!"answered");
    return 0;
}

static void identify(void)
{
    uint8_t q[8] = "F98?";
    put(q + 4, rnd(1u << 30), 4);
    CHECK(ask(IDENTIFY, q, 8) == OK && !memcmp(r + 4, "F98 OS", 6) && !memcmp(r + 10, q + 4, 4));
}

static uint8_t begin(uint8_t slot, uint32_t size, uint32_t sum)
{
    uint8_t q[10] = {++session ? session : ++session, slot};
    put(q + 2, size, 4);
    put(q + 6, sum, 4);
    return ask(BEGIN, q, 10);
}

static uint8_t wait(void)
{
    for (int i = 0; i < 20000; i++) {
        CHECK(ask(STATUS, "", 0) == OK);
        if (!r[4])
            return r[5];
    }
    CHECK(!"ends");
    return 0;
}

static uint8_t upload(uint8_t slot, const uint8_t *p, uint32_t size, uint32_t sum)
{
    uint8_t e = begin(slot, size, sum);
    if (e)
        return e;
    uint32_t next = 0, limit = f98a_get16(r + 8);
    for (uint32_t end = (size + 23) / 24; next < end;) {
        if (next < limit) {
            uint8_t q[27] = {0};
            put(q, next, 3);
            memcpy(q + 3, p + next * 24, size - next * 24 < 24 ? size - next * 24 : 24);
            post(WRITE, session, q, 27);
            next++;
        }
        sent_count = 0;
        pass();
        for (unsigned i = 0; i < sent_count; i++)
            if (sent[i][1] == (WRITE | 0x80)) {
                if (sent[i][3])
                    return sent[i][3];
                limit = f98a_get16(sent[i] + 7);
            }
    }
    e = ask(FINISH, &session, 1);
    return e ? e : wait();
}

static uint8_t one[8192], two[8192], back[F98_SLOTS_SIZE];
static uint32_t n1, n2;

static bool holds(uint8_t slot, const uint8_t *p, uint32_t n)
{
    return stored_clip(slot, back) == n && !memcmp(back, p, n);
}

static void clean(void) { CHECK(!faults && !nor_faults && most_ops <= 1 && !resets); }

static void basics(void)
{
    uint8_t q[27] = {0};
    CHECK(ask(STATUS, "", 0) == STRANGER);
    CHECK(ask(ERASE, "\1\1", 2) == STRANGER);
    post(IDENTIFY, 1, "F99?", 4); /* another protocol */
    sent_count = 0;
    pass(), pass();
    CHECK(!sent_count);
    identify();

    /* time: every day of 100 years, and what is no day */
    for (int y = 1999; y <= 2100; y++)
        for (int m = 0; m <= 13; m++)
            for (int d = 0; d <= 32; d++) {
                static const uint8_t days[] = {0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31, 0};
                bool ok = y >= 2000 && y <= 2099 && d >= 1 && d <= days[m] + (m == 2 && y % 4 == 0);
                put(q, (uint32_t)y, 2), q[2] = (uint8_t)m, q[3] = (uint8_t)d, q[4] = 23;
                CHECK(ask(TIME, q, 7) == (ok ? OK : ARG));
            }
    CHECK(ask(TIME, "\xEA\x07\x01\x01\x18\0\0", 7) == ARG);
    CHECK(ask(TIME, "\xEA\x07\x0C\x1F\x17\x3B\x3A", 7) == OK && ask(STATUS, "", 0) == OK);
    CHECK(!memcmp(r + 8, "\xEA\x07\x0C\x1F", 4) && !memcmp(r + 13, "\x17\x3B\x3A\1", 4));

    /* settings: all values, and one too many */
    CHECK(ask(GET, "", 1) == OK && r[4] == F98_SET_COUNT);
    for (uint8_t k = 0; k < F98_SET_COUNT; k++) {
        if (k == F98_SET_PONG_LEVEL)
            continue;
        uint8_t count = f98_value_count((f98_setting_t)k);
        for (int v = 255; v >= 0; v--) {
            q[0] = k, q[1] = (uint8_t)v;
            CHECK(ask(SET, q, 2) == (v < count ? OK : ARG));
            CHECK(v >= count || settings[k] == v);
        }
    }
    CHECK(ask(SET, "\xFF", 2) == ARG && ask(12, "", 0) == UNKNOWN && ask(0, "", 0) == UNKNOWN && ask(127, "", 0) == UNKNOWN);

    /* wrong length, sum or first byte: silence */
    uint8_t p[33] = {F98_LINK_MAGIC, STATUS, (uint8_t)(tag + 1)};
    seal(p);
    for (int n = 0; n < 256; n++)
        if (n != 32)
            f98_link_receive(p, (uint8_t)n);
    for (int bit = 0; bit < 256; bit++) {
        p[bit / 8] ^= (uint8_t)(1 << bit % 8);
        f98_link_receive(p, 32);
        p[bit / 8] ^= (uint8_t)(1 << bit % 8);
    }
    sent_count = 0;
    pass(), pass();
    CHECK(!sent_count);

    /* a lost answer is sent again without doing the work again; old requests are ignored */
    CHECK(ask(SET, "\1\2", 2) == OK);
    settings[1] = 0;
    post(SET, tag, "\1\2", 2);
    sent_count = 0;
    pass();
    CHECK(sent_count == 1 && !memcmp(sent[0], r, 32) && settings[1] == 0);
    post(SET, (uint8_t)(tag - 1), "\1\2", 2);
    sent_count = 0;
    pass();
    CHECK(!sent_count && settings[1] == 0);

    /* the computer does not listen */
    no_send = true;
    post(STATUS, ++tag, "", 0);
    for (int i = 0; i < 100; i++)
        pass();
    no_send = false;
    sent_count = 0;
    pass(), pass();
    CHECK(sent_count == 1);
    clean();
}

static void pictures(void)
{
    uint8_t q[32] = {0};
    n1 = make_clip(one, 0x1234), n2 = make_clip(two, 0xF800);
    uint32_t c1 = f98a_crc32(0, one, n1), c2 = f98a_crc32(0, two, n2);
    CHECK(upload(2, one, n1, c1) == OK && holds(2, one, n1));

    CHECK(ask(SET, "\x07\x02", 2) == OK); /* F98_SET_SLOT */
    for (int i = 0; i < 600; i++)
        pass();
    CHECK(f98_slots.slot == 2 && !f98_slots_failed(&f98_slots));

    CHECK(begin(0, n1, c1) == ARG && begin(9, n1, c1) == ARG && begin(1, 63, 0) == ARG && begin(1, 0, 0) == ARG);
    CHECK(begin(1, F98_SLOTS_SIZE, 0) == FULL && begin(1, 0xFFFFFFFF, 0) == FULL && begin(1, 0xFFFFF001, 0) == FULL);
    CHECK(upload(2, two, n2, c1) == SUM && wait() == SUM && holds(2, one, n1)); /* wrong checksum */
    two[90] ^= 1; /* damaged before it was sent */
    CHECK(upload(2, two, n2, f98a_crc32(0, two, n2)) == BAD && holds(2, one, n1));
    two[90] ^= 1;

    /* finish too early, a second upload, wrong sessions, abort */
    CHECK(begin(3, n2, c2) == OK && ask(FINISH, &session, 1) == MISSING);
    uint8_t mine = session, other = (uint8_t)(session + 1);
    CHECK(ask(FINISH, &other, 1) == GONE && ask(ABORT, &other, 1) == GONE);
    CHECK(begin(4, n2, c2) == BUSY && r[4] == mine);
    CHECK(ask(ERASE, (uint8_t[]){77, 2}, 2) == BUSY);
    CHECK(begin(3, n2, c2) == OK && r[4] == mine); /* taken up again */
    CHECK(ask(ABORT, &mine, 1) == OK && wait() == GONE);
    q[0] = mine, q[1] = 3, put(q + 2, n2, 4), put(q + 6, c2, 4);
    CHECK(ask(BEGIN, q, 10) == GONE); /* late copy */
    session = (uint8_t)(session + 1);

    /* nothing comes any more */
    CHECK(begin(3, n2, c2) == OK);
    for (int i = 0; i < 29000; i++)
        pass();
    CHECK(ask(STATUS, "", 0) == OK && r[4] == 1);
    for (int i = 0; i < 1100; i++)
        pass();
    CHECK(wait() == GONE && f98_slots.slot == 2 && !f98_slots_failed(&f98_slots));

    /* a chip that hangs */
    uint32_t was = erase_us;
    erase_us = 60000000;
    CHECK(begin(3, n2, c2) == OK);
    for (int i = 0; i < 5100; i++)
        pass();
    CHECK(wait() == FLASH);
    for (int i = 0; i < 300; i++)
        pass();
    CHECK(settings[F98_SET_SLOT] == 0); /* it cannot be read either: back to the clock */
    busy_until = us, erase_us = was;
    CHECK(ask(SET, "\x07\x02", 2) == OK);
    for (int i = 0; i < 600; i++)
        pass();

    /* the computer does not care how much there is room for */
    CHECK(begin(3, n2, c2) == OK);
    for (uint32_t b = 0; b < (n2 + 23) / 24; b++) {
        put(q, b, 3);
        memcpy(q + 3, two + b * 24, n2 - b * 24 < 24 ? n2 - b * 24 : 24);
        post(WRITE, session, q, 27);
    }
    for (int i = 0; i < 100; i++)
        pass();
    CHECK(ask(FINISH, &session, 1) == MISSING && f98a_get16(r + 4) == F98_LINK_RING / 24);
    CHECK(ask(ABORT, &session, 1) == OK && wait() == GONE);

    /* the picture on the screen plays on after each job next to it */
    CHECK(upload(3, two, n2, c2) == OK && holds(3, two, n2) && holds(2, one, n1));
    CHECK(f98_slots.slot == 2 && !f98_slots_failed(&f98_slots));
    CHECK(upload(5, two, n2, c2) == OK && ask(ERASE, (uint8_t[]){++session, 5}, 2) == OK && wait() == OK);
    for (int i = 0; i < 300; i++)
        pass();
    CHECK(f98_slots.slot == 2 && !f98_slots_failed(&f98_slots) && settings[F98_SET_SLOT] == 2);
    CHECK(ask(LIST, "\1", 1) == OK && r[4] == 8 && f98a_get32(r + 6) == 0 && f98a_get32(r + 10) == n1 && f98a_get32(r + 14) == n2);
    CHECK(ask(LIST, "\0", 1) == OK && f98a_get32(r + 6) == F98_SLOTS_SIZE && ask(LIST, "\xFF", 1) == OK && f98a_get32(r + 6) == 0);

    /* slots can be looked up and chosen at the keyboard while the chip is busy, also
     * after a restart and whichever copy of the directory is in use */
    for (int round = 0; round < 4; round++) {
        if (round == 2) {
            power_on();
            identify();
        }
        CHECK(begin(6, n2, c2) == OK && f98_chip_busy());
        CHECK(f98_slots_size(&f98_slots, 2) == n1 && f98_hal_slot_start(2) && !f98_hal_slot_start(6));
        CHECK(f98_hal_slot_start(2) && ask(ABORT, &session, 1) == OK && wait() == GONE);
        CHECK(upload(6, two, n2, c2) == OK && ask(ERASE, (uint8_t[]){++session, 6}, 2) == OK && wait() == OK);
        if (round % 2 == 0)
            CHECK(upload(3, two, n2, c2) == OK);
    }

    /* emptying the slot on the screen brings the clock back */
    CHECK(ask(ERASE, (uint8_t[]){++session, 0}, 2) == ARG && ask(ERASE, (uint8_t[]){session, 9}, 2) == ARG);
    CHECK(ask(ERASE, (uint8_t[]){session, 2}, 2) == OK && wait() == OK && holds(2, one, 0) && holds(3, two, n2));
    for (int i = 0; i < 1000; i++)
        pass();
    CHECK(settings[F98_SET_SLOT] == 0);
    CHECK(ask(ERASE, (uint8_t[]){++session, 2}, 2) == OK && wait() == OK);
    clean();
}

/* Valid checksums, nonsense inside. Slot 3 must survive whatever does not name it. */
static void fuzz(unsigned rounds)
{
    uint8_t old[32] = {0};
    bool touched = false;
    uint8_t last_session = 0;
    for (unsigned i = 0; i < rounds; i++) {
        uint8_t q[32];
        for (int k = 0; k < 32; k++)
            q[k] = (uint8_t)rnd(256);
        if (rnd(20)) {
            q[0] = F98_LINK_MAGIC;
            q[1] = (uint8_t)rnd(13);
            if (q[1] == WRITE) {
                q[2] = rnd(8) ? last_session : q[2];
                put(q + 3, rnd(4) ? rnd(600) : rnd(1u << 24), 3);
            } else {
                q[2] = rnd(8) ? ++tag : q[2];
                q[3] = rnd(4) ? (uint8_t)rnd(14) : q[3];
                q[4] = (uint8_t)rnd(12);
            }
            if (q[1] == IDENTIFY)
                memcpy(q + 3, "F98?", 4);
            if (q[1] == BEGIN && rnd(8))
                put(q + 5, rnd(3) ? rnd(9000) : rnd(F98_SLOTS_SIZE + 9000), 4);
            if (!rnd(6))
                memcpy(q, old, 32);
            memcpy(old, q, 32);
            seal(q);
            if (q[1] == BEGIN)
                last_session = q[3];
        }
        touched |= q[1] == ERASE && q[4] == 3;
        f98_link_receive(q, 32);
        for (uint32_t k = rnd(4); k; k--) {
            pass();
            sent_count = 0;
        }
        if (!rnd(3000)) { /* a power cut */
            nor_steps = (long)rnd(6);
            for (int k = 0; k < 200 && !nor_off; k++)
                pass();
            power_on();
        }
    }
    for (int i = 0; i < 40000; i++)
        pass(), sent_count = 0;
    CHECK(touched || holds(3, two, n2));
    for (uint8_t i = 1; i <= 8; i++)
        stored_clip(i, back);
    clean();
    power_on();
    identify();
    CHECK(wait() == OK);
    CHECK(upload(1, one, n1, f98a_crc32(0, one, n1)) == OK && holds(1, one, n1));
    clean();
}

int main(int argc, char **argv)
{
    seed = argc > 1 ? (unsigned)atoi(argv[1]) : 1;
    board_init();
    basics();
    pictures();
    fuzz(argc > 2 ? (unsigned)atoi(argv[2]) : 100000);
    puts("test_link: ok");
    return 0;
}
