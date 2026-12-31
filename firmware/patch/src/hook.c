/* SPDX-License-Identifier: GPL-2.0-or-later */
/* When F98 OS may run, and how it shares the keyboard with the stock firmware.
 * hook_main() is called once per pass of the stock main loop. */
#include "patch.h"
#include "stock.h"
#include <string.h>

#define EARLY_MS 1000  /* opens by itself: after a real power-on */
#define START_MS 10000 /* ... and after any other start; before that no gesture either */
#define ESC_MS 1000    /* Esc held this long in the first 10 s: off */
#define CHORD_MS 1500  /* the gesture */
#define LONG_MS 600    /* knob held */
#define SAFE_MS 20000  /* ran this long: the last start was fine */
#define AGAIN_MS 1500  /* the stock firmware gave the screen back this long ago */
#define MAX_FAILS 2    /* openings in a row that did not end well: then only by hand */
#define GAP_MS 3       /* one full key scan takes 2.3 ms */
#define TAP_MS 20

/* Matrix cells of the stock key table */
#define COL_ESC 0
#define BIT_ESC 0x01
#define COL_LCTRL 0
#define BIT_LCTRL 0x20
#define COL_FN 10
#define BIT_FN 0x20
#define COL_KNOB 17
#define BIT_KNOB 0x01

/* Memory, in the order in which it is trusted:
 * - .low: a few bytes at the bottom of the stock firmware's heap (0x20002790-
 *   0x2000298F). Nothing in the stock image allocates memory, so the heap is
 *   never used; the stock start code sets it to 0 at every start. This is all
 *   that is touched before the gesture, together with the stock stack.
 * - .mark: first bytes above the stock RAM, first used at the gesture.
 * - the rest and our own stack: only after ram_there() has tested it. */
#define LOW __attribute__((section(".low")))

/* The crash mark: MARK_A plus the number of openings in a row that did not end
 * well, and its complement. No start code clears it, so it outlives a restart (if
 * the chip keeps its RAM then). Pulling the cable soon after an opening looks the
 * same as a crash, so a single one only costs the early start: the next opening
 * waits 10 s, which leaves the updater its time. */
#define MARK_A 0x46393852u
__attribute__((section(".mark"))) volatile uint32_t mark[2];

enum { WAIT, OFF, READY, OPEN }; /* WAIT must be 0 */
static struct {
    uint8_t state, last_tick;
    uint8_t last_tick3;
    bool chord_done, knob_down, knob_long, usage_taken, tap_up;
    bool no_auto;          /* opening by itself: done, or not wanted */
    bool cause_read, early; /* started by power-on, so it may open early */
#ifdef STOCK_FIRST_120
    bool knob_taken;
    uint8_t knob_was;      /* ST_KNOB_MODE before that */
#endif
    uint8_t fails;         /* what the mark said before this opening */
    uint8_t usage_lo, usage_hi;
    uint8_t rest, between; /* knob contacts: last resting position, and what came since */
#ifdef KNOB_ANY_REST
    int8_t steps;          /* since the last click */
#endif
    int8_t way, turns, volume; /* last direction; clicks not yet used; clicks for the computer */
    uint16_t half, esc, chord, tap, free;
    uint32_t ms, seen_ms, opened_at, knob_at, drew_at, click_at;
} s LOW;
LOW uint8_t kept[32];
LOW bool kept_valid;

#define CANARY 0xC0DEF98Au
extern uint32_t stack_bottom[], stack_top[], bss_start[], bss_end[], data_start[], data_end[], data_load[];
uint32_t on_own_stack(uint32_t (*f)(void));

uint32_t patch_millis(void) { return s.ms; }

/* Bring the time up to date, from three counters of the stock SysTick
 * interrupt. Together they repeat after 30 ms: far longer than any pass, and
 * drawing calls this many times. The clock on the screen does not use it. */
static void keep_time(void)
{
    uint8_t hi, lo, t3;
    do {
        hi = ST_TICK2;
        lo = ST_TICK;
        t3 = ST_TICK3;
    } while (hi != ST_TICK2 || lo != ST_TICK);
    if (hi > 4 || lo > 3 || t3 > 2)
        return;
    uint8_t now = (uint8_t)(hi * 4 + lo);
    int d = now - s.last_tick, d3 = t3 - s.last_tick3;
    if (d < 0)
        d += 20;
    if (d3 < 0)
        d3 += 3;
    s.last_tick = now;
    s.last_tick3 = t3;
    for (int i = 0; i < 2 && d % 3 != d3; i++)
        d += 20;
    s.half = (uint16_t)(s.half + d);
    s.ms += s.half >> 1;
    s.half &= 1;
}

/* The knob is read from its contacts, not from the stock reader: that one wants
 * to see each position in four passes in a row and misses quick clicks when
 * passes are long. Both contacts open or both closed is a resting position;
 * a click leads from one to the other, and which contact changes first gives
 * the direction. A bouncing contact only goes back and forth between two
 * neighbours, so it cannot count twice. */
static uint8_t contacts(void) { return KNOB_ORDER(ST_KNOB_READ()); }

#ifdef KNOB_ANY_REST
/* Without knowing where the knob rests: every click is two steps the same way.
 * After a pause it must be resting, so an odd step is forgotten. */
static void watch_knob(void)
{
    static const uint8_t place[4] = {0, 1, 3, 2};
    uint8_t c = contacts();
    int d = (place[c] - place[s.rest]) & 3;
    if (!d) {
        if (s.steps && s.ms - s.click_at > 300)
            s.steps = 0;
        return;
    }
    if (s.ms - s.click_at > 300)
        s.steps = s.way = 0;
    s.rest = c;
    s.click_at = s.ms;
    s.steps = (int8_t)(s.steps + (d == 1 ? 1 : d == 3 ? -1 : 2 * s.way)); /* two at once: most likely as before */
    int8_t way = s.steps >= 2 ? 1 : s.steps <= -2 ? -1 : 0;
    if (!way)
        return;
    s.steps = (int8_t)(s.steps - 2 * way);
    s.way = way;
    if (s.turns > -100 && s.turns < 100)
        s.turns = (int8_t)(s.turns + way);
}
#else
static void watch_knob(void)
{
    uint8_t c = contacts();
    if (c == 1 || c == 2) {
        s.between = c;
        return;
    }
    if (c == s.rest)
        return;
    int8_t way = s.way; /* both changes at once: most likely as before */
    if (s.between)
        way = s.between == (s.rest ? 2 : 1) ? 1 : -1;
    else if (s.ms - s.click_at > 300)
        way = 0;
    s.rest = c;
    s.between = 0;
    if (!way)
        return;
    s.way = way;
    s.click_at = s.ms;
    if (s.turns > -100 && s.turns < 100)
        s.turns = (int8_t)(s.turns + way);
}
#endif

/* While F98 OS is open the stock reader must not count the same clicks. */
static void hold_stock_knob(void)
{
    ST_KNOB_NOW = ST_KNOB_READ();
    ST_KNOB_WAIT = 0;
}

/* Often enough for time and knob, also in the middle of drawing */
static void look(void)
{
    keep_time();
    watch_knob();
}

static bool down(int col, uint8_t bit) { return ST_KEYS[col] & bit; }

/* Exactly Fn and left Ctrl, nothing else */
static bool chord(void)
{
    for (int c = 0; c < 18; c++) {
        uint8_t want = c == COL_FN ? BIT_FN : c == COL_LCTRL ? BIT_LCTRL : 0;
        if (ST_KEYS[c] != want)
            return false;
    }
    return true;
}

/* No key is just changing, so a few milliseconds of drawing delay no key. */
static bool keys_quiet(void)
{
    uint8_t busy = 0;
    for (int c = 0; c < 18; c++)
        busy |= (uint8_t)(ST_WAIT[c] | (ST_RAW[c] ^ ST_SEEN[c]));
    return !busy;
}

/* Take the stock firmware's drawing jobs and menu events away. Its drawing
 * step then finds nothing to do. Everything is drawn anew in close(). */
static void pause_stock(void)
{
    ST_DRAW_OUT = ST_DRAW_IN;
    ST_EVENT_OUT = ST_EVENT_IN;
}

#ifdef STOCK_FIRST_120
/* Firmware 1.20 starts with the knob on its menu. Make it the volume, once, as
 * all other versions have it: then Fn + knob means the stock menu here too, and
 * the stock firmware releases the volume keys of send_volume(). */
static void take_knob(void)
{
    if (s.knob_taken)
        return;
    s.knob_taken = true;
    s.knob_was = ST_KNOB_MODE;
    ST_KNOB_MODE = 1;
}
#define MENU_OPEN (s.knob_taken && ST_MENU)
#else
#define MENU_OPEN ST_MENU
#endif

/* Nobody wants the screen, though the stock clock may just be drawing (it does every second) */
static bool screen_idle(void)
{
    return (ST_PAGE == 1 || ST_PAGE == 12) && !MENU_OPEN && !ST_DARK && !ST_UPLOAD;
}

static bool screen_free(void) { return screen_idle() && ST_COPY_DONE == 1; }

/* Is the last word of this KB of RAM real, and not lower RAM showing up a
 * second time? Leaves everything as it was. Interrupts must be off. If the chip
 * answers with a hard fault, that is a restart, and nothing else. */
static __attribute__((noinline)) bool word_there(volatile uint32_t *x)
{
    uint32_t before[16], old = *x, n = 0, pattern = (uint32_t)x ^ 0xA5C35A3Cu;
    bool good = true;
    for (volatile uint32_t *y = x - 256; (uint32_t)y >= 0x20000000; y -= 256)
        before[n++] = *y;
    for (int turn = 0; turn < 2; turn++, pattern = ~pattern) {
        *x = pattern;
        for (uint32_t i = 0; i < n; i++)
            good &= *(x - 256 * (i + 1)) == before[i];
        good &= *x == pattern;
    }
    *x = old;
    return good;
}

static bool kb_there(uint32_t kb)
{
    __asm volatile("cpsid i" ::: "memory");
    bool good = word_there((volatile uint32_t *)(kb + 0x3FC));
    __asm volatile("cpsie i" ::: "memory");
    return good;
}


static uint32_t start_app(void);

static uint8_t get_mark(void)
{
    uint32_t n = mark[0] - MARK_A;
    return n >= 1 && n <= MAX_FAILS && mark[1] == ~mark[0] ? (uint8_t)n : 0;
}

static void set_mark(uint32_t n)
{
    mark[0] = n ? MARK_A + n : 0;
    mark[1] = n ? ~mark[0] : 0;
}

/* A clean end. Earlier crashes stay counted until SAFE_MS went well. */
static void drop_mark(void) { set_mark(s.fails); }

static void open(bool by_hand)
{
    uint8_t before = s.state;
    s.no_auto = true;
    s.state = OFF; /* unless all goes well */
    if (!kb_there((uint32_t)mark & ~0x3FFu))
        return;
    s.fails = get_mark();
    if (s.fails && !by_hand && (s.fails >= MAX_FAILS || s.ms < START_MS)) {
        s.no_auto = s.fails >= MAX_FAILS; /* only by hand now, or once more after 10 s */
        s.early = false;
        s.state = before;
        return;
    }
    set_mark(s.fails < MAX_FAILS ? s.fails + 1u : MAX_FAILS);
    for (uint32_t kb = ((uint32_t)mark & ~0x3FFu) + 0x400; kb < (uint32_t)stack_top; kb += 0x400) {
        if (!kb_there(kb)) {
            drop_mark();
            return;
        }
    }
#ifdef PATCH_HANG
    for (;;) /* on purpose: the watchdog has to help */
        ;
#endif
#ifdef PATCH_CRASH
    __asm volatile("udf #0"); /* on purpose: hard fault */
#endif
    memcpy(data_start, data_load, (uint32_t)((char *)data_end - (char *)data_start));
    memset(bss_start, 0, (uint32_t)((char *)bss_end - (char *)bss_start));
    stack_bottom[0] = CANARY;
#ifdef STOCK_FIRST_120
    take_knob();
#endif
    s.state = OPEN;
    s.opened_at = s.drew_at = s.ms;
    s.knob_down = down(COL_KNOB, BIT_KNOB);
    s.knob_long = true; /* a push that began before does not count */
    s.usage_taken = false;
#ifdef KNOB_ANY_REST
    s.rest = contacts();
    s.steps = 0;
#else
    s.rest = contacts() == 3 ? 3 : 0;
    s.between = 0;
#endif
    s.way = s.turns = s.volume = 0;
    hold_stock_knob();
    pause_stock();
    on_own_stack(start_app);
}

static uint32_t start_app(void)
{
    app_start();
    return 0;
}

static uint32_t closing(void)
{
    app_closing();
    return 0;
}

static void close(bool redraw)
{
    on_own_stack(closing);
    s.state = s.ms < START_MS ? WAIT : READY;
    drop_mark();
    ST_KNOB_LAST = ST_KNOB_READ();
    hold_stock_knob();
    if (!redraw)
        return;
    pause_stock();
    if (ST_HOME == 9) {
        st_draw_picture();
    } else {
        ST_PAGE = 1;
        st_draw_home();
    }
}

/* The stock firmware has already turned a push of the knob in this pass into a
 * media key, but sends it later in the same pass. So it can still be taken back. */
static void drop_media(void)
{
    ST_MEDIA_SEND = 0;
    ST_MEDIA_LO = ST_MEDIA_HI = 0;
}

static void knob(void)
{
    while (s.turns) {
        int8_t way = s.turns > 0 ? 1 : -1;
        s.turns = (int8_t)(s.turns - way);
        st_activity();
        if (ST_CONN == 0)
            ST_AWAKE = 200;
        if (!app_knob(way > 0 ? KNOB_RIGHT : KNOB_LEFT) && s.volume > -100 && s.volume < 100)
            s.volume = (int8_t)(s.volume + way);
    }

    bool now = down(COL_KNOB, BIT_KNOB);
    if (now && !s.knob_down) {
        s.knob_at = s.ms;
        s.knob_long = false;
        s.usage_taken = ST_MEDIA_SEND && (ST_MEDIA_LO | ST_MEDIA_HI);
        if (s.usage_taken) { /* wait and see whether it becomes a long push */
            s.usage_lo = ST_MEDIA_LO;
            s.usage_hi = ST_MEDIA_HI;
            drop_media();
        }
    } else if (!now && s.knob_down) {
        if (s.usage_taken)
            drop_media();
        if (!s.knob_long && !app_knob(KNOB_SHORT) && s.usage_taken) {
            ST_MEDIA_LO = s.usage_lo; /* not ours: mute, now that it is known */
            ST_MEDIA_HI = s.usage_hi;
            ST_MEDIA_SEND = 1;
            s.tap = TAP_MS;
            s.tap_up = true;
        }
    } else if (now && !s.knob_long && s.ms - s.knob_at >= LONG_MS) {
        s.knob_long = true;
        app_knob(KNOB_LONG);
    }
    s.knob_down = now;
}

/* Clicks that F98 OS did not use, one after the other as volume keys. The stock
 * firmware sends them, and releases each after 10 ms, as with its own. */
static void send_volume(void)
{
    if (!s.volume || s.tap_up || ST_MEDIA_SEND || ST_MEDIA_UP || ST_MEDIA_LO || ST_MEDIA_HI)
        return;
    ST_MEDIA_LO = s.volume > 0 ? 0xE9 : 0xEA;
    ST_MEDIA_UP = 10;
    ST_MEDIA_SEND = 1;
    s.volume = (int8_t)(s.volume + (s.volume > 0 ? -1 : 1));
}

/* Release the mute key that knob() pressed; also after F98 OS was closed. */
static void finish_tap(uint32_t ms)
{
    if (!s.tap_up)
        return;
    s.tap = s.tap > ms ? (uint16_t)(s.tap - ms) : 0;
    if (!s.tap && !ST_MEDIA_SEND) {
        s.tap_up = false;
        ST_MEDIA_LO = ST_MEDIA_HI = 0;
        ST_MEDIA_SEND = 1;
    }
}

/* The part of a pass that runs the app, on our own stack */
static uint32_t run_app(void)
{
    knob();
    send_volume();
    if (!ST_UPLOAD && ST_COPY_DONE == 1 && s.ms - s.drew_at >= GAP_MS && keys_quiet() && app_step()) {
        look();
        s.drew_at = s.ms;
    }
    return app_wants_out();
}

__attribute__((weak)) bool app_waiting(void) { return false; }
__attribute__((weak)) void app_rest(void) {}
__attribute__((weak)) void app_closing(void) {}
static uint32_t rest(void)
{
    app_rest();
    return 0;
}

/* Answers 1 if the stock menu step must not run in this pass. Runs on the stock
 * stack, where it needs less than the stock step it stands in front of. */
uint32_t hook_main(void)
{
    if (s.state == OFF)
        return 0;
    keep_time();
    uint32_t ms = s.ms - s.seen_ms;
    s.seen_ms = s.ms;

    if (s.ms < START_MS || s.state == WAIT) {
        /* From the raw key scan: the stock firmware takes no keys for 2.6 s. */
        s.esc = ST_RAW[COL_ESC] & BIT_ESC ? (uint16_t)(s.esc + ms) : 0;
        if (s.esc >= ESC_MS) {
            if (s.state == OPEN)
                close(true);
#ifdef STOCK_FIRST_120
            if (s.knob_taken)
                ST_KNOB_MODE = s.knob_was;
#endif
            s.state = OFF;
            return 0;
        }
    }
    if (s.state == WAIT && s.ms >= START_MS && !s.esc)
        s.state = READY;
#ifdef PATCH_AUTO
#ifdef STOCK_FIRST_120
    if (s.ms >= EARLY_MS && !s.esc)
        take_knob();
#endif
    if (s.ms < EARLY_MS || s.state == OPEN || !screen_idle())
        s.free = 0;
    else if (s.free < AGAIN_MS)
        s.free = (uint16_t)(s.free + ms);
    /* The first time at once, later only when the screen was free for a while */
    if (s.state != OPEN && !s.no_auto && s.ms >= EARLY_MS && !s.esc && screen_free() &&
        (!s.opened_at || s.free >= AGAIN_MS)) {
        if (!s.cause_read) {
            /* Second guard, independent of the mark in RAM: open early only once per
             * power-on. The flag is cleared first, and that is checked, so after any
             * other restart it is missing and the updater has its 10 s. */
            s.cause_read = true;
            uint32_t cause = RSTST;
            if (cause & RST_POWER && !(cause & RST_WATCHDOG)) {
                RSTST = 0;
                s.early = !(RSTST & RST_POWER);
            }
        }
        if (s.early || s.state == READY) {
            open(false);
            if (s.state == OPEN)
                return 1;
        }
    }
#endif
    if (s.state == WAIT || s.state == OFF)
        return 0;

    finish_tap(ms);
    if (!chord()) {
        s.chord = 0;
        s.chord_done = false;
    } else if (!s.chord_done) {
        s.chord = (uint16_t)(s.chord + ms);
    }
    bool gesture = s.chord >= CHORD_MS && !s.chord_done;

    if (s.state == READY) {
        if (!gesture || !screen_free()) {
            if (app_waiting() && keys_quiet()) /* only after F98 OS was open, so the RAM is there */
                on_own_stack(rest);
            return 0;
        }
        s.chord_done = true;
        open(true);
        return s.state == OPEN;
    }

    /* Open */
    if (stack_bottom[0] != CANARY) { /* our stack ran over: restart, and stay off */
        __asm volatile("cpsid i");
        set_mark(MAX_FAILS);
        SCB_AIRCR = 0x05FA0004;
        for (;;)
            ;
    }
    if (ST_PAGE != 1 && ST_PAGE != 12) { /* test page or upload: the screen is theirs */
        close(false);
        s.no_auto = false; /* back by itself when they are done */
        s.free = 0;
        return 0;
    }
    if (mark[0] && s.ms - s.opened_at >= SAFE_MS)
        s.fails = 0, set_mark(0);
    hold_stock_knob();
    watch_knob();
    pause_stock();
    /* Fn + knob opens the stock menu */
    bool menu = !gesture && ST_MENU;
    if (gesture || menu || on_own_stack(run_app)) {
        s.chord_done = gesture;
        close(true);
        s.no_auto = !menu; /* closed by the owner: stays closed */
        s.free = 0;
        return 0;
    }
    pause_stock();
    return 1;
}

/* Pixels to the screen, byte by byte as the stock firmware does it, but with
 * the chip selected once instead of for every byte. */
void lcd_strip(int x, int y, int w, int h, const uint16_t *px, bool one_colour)
{
    st_window((uint32_t)x, (uint32_t)y, (uint32_t)(x + w - 1), (uint32_t)(y + h - 1));
    P1_CLR = LCD_CS;
    volatile uint32_t *const data = &SPI0_DATA, *const stat = &SPI0_STAT;
    uint32_t step = one_colour ? 0 : 1;
    for (uint32_t n = (uint32_t)(w * h); n; n--) {
        if (!(n & 31))
            look();
        uint32_t v = *px;
        px += step;
        *data = v >> 8;
        v &= 255;
        while (*stat & 0x10)
            ;
        (void)*data;
        *data = v;
        while (*stat & 0x10)
            ;
        (void)*data;
    }
    P1_SET = LCD_CS;
}
