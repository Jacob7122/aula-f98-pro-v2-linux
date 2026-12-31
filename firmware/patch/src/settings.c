/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "settings.h"

#include "f98_data.h"
#include "f98_os.h"
#include "patch.h"
#include "stock.h"
#include <string.h>

#define START_MS 10000   /* nothing is written before this */
#define REST_MS 2000     /* no key, no knob, no computer for this long */
#define APART_MS 100     /* between two pages, so that the keys get a turn */
#define STUCK_MS 5000    /* a command that was never finished counts no longer */

/* Two pages of our own. They lie 4 KB apart and 4 KB from everything else, so
 * nothing else would be hit even if the chip erased in larger blocks. */
static const uint32_t own_page[2] = {0x3C000, 0x3D000};
#define PAGE 1024u

typedef struct {
    uint32_t seq;
    uint8_t len, data[41];
    uint16_t crc;
} rec_t;
#define HEAD 16u /* first 8 bytes: written after a finished erase; rest blank */
#define SLOTS ((PAGE - HEAD) / sizeof(rec_t))
_Static_assert(sizeof(rec_t) == 48 && HEAD + SLOTS * sizeof(rec_t) == PAGE, "slots must fill the page");
_Static_assert(F98_SAVE_SIZE <= sizeof((rec_t *)0)->data && F98_SAVE_SIZE <= sizeof kept, "save block too large");
static const uint8_t head[8] __attribute__((aligned(4))) = {'F', '9', '8', 'S', 'A', 'V', 'E', '1'};

enum { OWN = 1, LIGHT = 2, SLEEP = 4 };
/* In the few bytes that the stock start code clears: also right when F98 OS was
 * closed and opened again, and before it was ever opened. */
static struct {
    uint8_t todo, tries, sleep;
    uint32_t rest_at, wrote_at, usb_at;
} w __attribute__((section(".low")));

/* A light setting without regard to how the stock firmware holds it */
typedef struct {
    uint8_t effect, r, g, b, rainbow, bright, speed, way;
} light_t;

static struct {
    bool ready, restored, have_old;
    uint8_t shown;       /* the effect F98 OS shows for one it does not know */
    light_t old, last;   /* before our first unsaved change, and after our last */
    uint8_t old_mode, old_raw[11], old_shown;
} v;

static bool equal(const void *a, const void *b, uint32_t n)
{
    const uint8_t *p = a, *q = b;
    while (n--)
        if (*p++ != *q++)
            return false;
    return true;
}

/* ---- Own settings ------------------------------------------------------- */

static uint16_t crc16(const uint8_t *p, uint32_t n)
{
    uint32_t c = 0xFFFF;
    while (n--) {
        c ^= (uint32_t)*p++ << 8;
        for (int i = 0; i < 8; i++)
            c = c & 0x8000 ? c << 1 ^ 0x1021 : c << 1;
    }
    return (uint16_t)c;
}

static bool blank(uint32_t at, uint32_t n)
{
    for (; n; n -= 4, at += 4)
        if (REG(at) != 0xFFFFFFFF)
            return false;
    return true;
}

static uint32_t slot_at(uint32_t page, uint32_t slot) { return own_page[page] + HEAD + slot * sizeof(rec_t); }
static bool has_head(uint32_t page) { return equal((const void *)own_page[page], head, sizeof head); }

static bool good(const rec_t *r)
{
    return r->seq != 0xFFFFFFFF && r->len && r->len <= sizeof r->data && r->crc == crc16((const uint8_t *)r, offsetof(rec_t, crc));
}

/* The newest good record, or 0 */
static const rec_t *newest(uint32_t *page)
{
    const rec_t *best = 0;
    for (uint32_t p = 0; p < 2; p++) {
        if (!has_head(p))
            continue;
        for (uint32_t i = 0; i < SLOTS; i++) {
            const rec_t *r = (const rec_t *)slot_at(p, i);
            if (blank((uint32_t)r, sizeof *r) || !good(r) || (best && r->seq <= best->seq))
                continue;
            best = r;
            *page = p;
        }
    }
    return best;
}

/* The slot after the last used one; SLOTS if the page is full */
static uint32_t free_slot(uint32_t page)
{
    uint32_t i = SLOTS;
    while (i && blank(slot_at(page, i - 1), sizeof(rec_t)))
        i--;
    return i;
}

/* The only two places that touch the flash outside the stock pages. */
static void own_erase(uint32_t page)
{
    if (page < 2)
        st_erase(own_page[page]);
}

static bool own_program(uint32_t at, const void *data, uint32_t n)
{
    uint32_t p = at >= own_page[1];
    if (at < own_page[p] || at + n > own_page[p] + PAGE || (at | n) & 7 || !n)
        return false;
    return !st_program(at, n, data) && equal((const void *)at, data, n);
}

/* One step of writing kept[]; true if there is nothing left to do. The newest
 * record is never in the page that gets erased. */
static bool own_step(void)
{
    uint32_t page = 1, slot = SLOTS;
    const rec_t *old = newest(&page);
    if (old && old->len == F98_SAVE_SIZE && equal(old->data, kept, F98_SAVE_SIZE))
        return true;
    if (old)
        slot = free_slot(page);
    if (slot == SLOTS) { /* full, or nothing there yet: the other page */
        page ^= 1;
        slot = 0;
        if (!has_head(page) || !blank(own_page[page] + HEAD, PAGE - HEAD)) {
            if (++w.tries > 4)
                return true; /* the flash does not take it: this time in RAM only */
            if (blank(own_page[page], PAGE) && w.tries > 1)
                own_program(own_page[page], head, sizeof head);
            else
                own_erase(page);
            return false;
        }
    }
    if (++w.tries > 4)
        return true;
    rec_t r;
    memset(&r, 0, sizeof r);
    r.seq = old ? old->seq + 1 : 1;
    r.len = F98_SAVE_SIZE;
    memcpy(r.data, kept, F98_SAVE_SIZE);
    r.crc = crc16((const uint8_t *)&r, offsetof(rec_t, crc));
    own_program(slot_at(page, slot), &r, sizeof r); /* a bad one is seen in the next step */
    return false;
}

bool settings_load(uint8_t *data, size_t size)
{
    if (size != F98_SAVE_SIZE)
        return false;
    if (!kept_valid) { /* else it is newer than the flash */
        uint32_t page;
        const rec_t *r = newest(&page);
        /* A block of an older version is shorter; f98_os_unpack() can tell. */
        if (!r || r->len > size)
            return false;
        memset(kept, 0, size);
        memcpy(kept, r->data, r->len);
        kept_valid = true;
    }
    memcpy(data, kept, size);
    return true;
}

static void todo(uint8_t what)
{
    w.todo |= what;
    w.tries = 0;
    w.rest_at = patch_millis();
}

void settings_save(const uint8_t *data, size_t size)
{
    if (size != F98_SAVE_SIZE || (kept_valid && equal(kept, data, size)))
        return;
    memcpy(kept, data, size);
    kept_valid = true;
    todo(OWN);
}

/* ---- Lights and sleep ----------------------------------------------------- */

static light_t light_now(void)
{
    light_t l;
    uint8_t m = ST_MODE, e = ST_EFFECT;
    l.effect = e < 0x14 ? (uint8_t)(e + 1) : ST_LIGHT[0] == 0x80 ? 0x80 : 0;
    l.rainbow = m == 0xFF ? ST_LIGHT[7] == 1 : m > 7;
    const volatile uint8_t *c = m < 8 ? ST_PALETTE + 3 * m : ST_LIGHT + 1;
    l.r = c[0];
    l.g = c[1];
    l.b = c[2];
    l.bright = ST_BRIGHT;
    l.speed = ST_SPEED;
    l.way = ST_WAY != 0;
    return l;
}

static bool same(const light_t *a, const light_t *b) { return equal(a, b, sizeof *a); }

/* The steps of the stock routine 0x3B8A, with the values from here, not from flash */
static void light_apply(const light_t *l)
{
    ST_MODE = 0xFF;
    ST_LIGHT[0] = l->effect;
    ST_LIGHT[1] = l->r;
    ST_LIGHT[2] = l->g;
    ST_LIGHT[3] = l->b;
    ST_LIGHT[7] = l->rainbow;
    ST_LIGHT[8] = l->bright;
    ST_LIGHT[9] = l->speed;
    ST_LIGHT[10] = l->way;
    ST_WAY = l->way;
    ST_EFFECT = l->effect && l->effect != 0x80 ? (uint8_t)(l->effect - 1) : 0x14;
    ST_BRIGHT = l->bright;
    st_light_bright();
    st_light_effect();
    ST_SPEED = l->speed;
    ST_SPEED_NEW = 1;
    st_light_speed();
}

static uint8_t nearest_color(const light_t *l)
{
    uint8_t best = 0;
    uint32_t least = ~0u;
    for (uint8_t i = 0; i < f98_color_count; i++) {
        const f98_color_t *c = &f98_colors[i];
        if (c->rainbow || l->rainbow) {
            if (c->rainbow && l->rainbow)
                return i;
            continue;
        }
        int r = c->r - l->r, g = c->g - l->g, b = c->b - l->b;
        uint32_t far = (uint32_t)(r * r + g * g + b * b);
        if (far < least) {
            least = far;
            best = i;
        }
    }
    return best;
}

/* As F98 OS numbers it; 0xFF if it has no number for it */
static uint8_t light_value(const light_t *l, f98_setting_t key)
{
    switch (key) {
    case F98_SET_EFFECT:
        for (uint8_t i = 0; i < f98_effect_count; i++)
            if (f98_effects[i].id == l->effect)
                return i;
        return 0xFF;
    case F98_SET_BRIGHTNESS: return l->bright;
    case F98_SET_SPEED: return l->speed;
    case F98_SET_COLOR: return nearest_color(l);
    default: return l->way;
    }
}

static bool is_light(f98_setting_t key)
{
    return key == F98_SET_EFFECT || key == F98_SET_BRIGHTNESS || key == F98_SET_SPEED || key == F98_SET_COLOR ||
           key == F98_SET_DIRECTION;
}

uint8_t settings_get(f98_setting_t key, uint8_t current)
{
    uint8_t x = current;
    if (key == F98_SET_SLEEP)
        x = w.todo & SLEEP ? w.sleep : ST_SLEEP;
    else if (is_light(key) && ST_LIGHT_STEP) {
        light_t l = light_now();
        x = light_value(&l, key);
        if (key == F98_SET_EFFECT && x == 0xFF)
            v.shown = current;
    }
    return x < f98_value_count(key) ? x : current;
}

void settings_set(f98_setting_t key, uint8_t value)
{
    if (!v.ready || value >= f98_value_count(key))
        return;
    if (key == F98_SET_SLEEP) {
        w.sleep = value; /* the stock firmware takes it from flash ten times a second, so it waits until then */
        todo(SLEEP);
        return;
    }
    if (!is_light(key) || !ST_LIGHT_STEP)
        return;

    light_t l = light_now();
    if (!v.have_old || !same(&l, &v.last)) { /* first change, or someone else made one meanwhile */
        v.have_old = true;
        v.old = l;
        v.old_mode = ST_MODE;
        v.old_shown = v.shown;
        for (int i = 0; i < 11; i++)
            v.old_raw[i] = ST_LIGHT[i];
    }
    /* Back to where it was: then exactly so, also a colour or the per-key
     * picture that F98 OS has no name for. */
    uint8_t was = light_value(&v.old, key);
    bool back = value == (was == 0xFF ? v.old_shown : was);
    switch (key) {
    case F98_SET_EFFECT: l.effect = back ? v.old.effect : f98_effects[value].id; break;
    case F98_SET_BRIGHTNESS: l.bright = value; break;
    case F98_SET_SPEED: l.speed = value; break;
    case F98_SET_COLOR: {
        const f98_color_t *c = &f98_colors[value];
        l.r = back ? v.old.r : c->r;
        l.g = back ? v.old.g : c->g;
        l.b = back ? v.old.b : c->b;
        l.rainbow = back ? v.old.rainbow : c->rainbow;
        break;
    }
    default: l.way = value; break;
    }
    light_apply(&l);
    if (same(&l, &v.old) && v.old_mode != 0xFF) { /* a colour of the stock palette again */
        ST_MODE = v.old_mode;
        for (int i = 0; i < 11; i++)
            ST_LIGHT[i] = v.old_raw[i];
        st_light_effect();
    }
    v.last = light_now(); /* some effects put the direction back */
    todo(LIGHT);
}

void settings_reset(void)
{
    static const uint8_t keys[] = {F98_SET_EFFECT, F98_SET_BRIGHTNESS, F98_SET_SPEED, F98_SET_COLOR, F98_SET_DIRECTION};
    for (unsigned i = 0; i < sizeof keys; i++) {
        v.have_old = false;
        settings_set((f98_setting_t)keys[i], f98_settings[keys[i]].initial);
    }
}

/* After a start the stock firmware takes effect, brightness and speed of an own
 * colour from bytes 20h-26h of its page. It never writes these, so they hold the
 * factory's 10h and 0Ch, far outside the tables, and the lights stay dark. The right
 * values are all there: colour and direction in the page of command 13h,
 * brightness and speed next to the effect. Firmware 1.20 of the first F98 Pro
 * takes them all from the page of command 13h instead: right after that command,
 * but a brightness or speed set with the Fn keys since then is lost. */
static void light_restore(void)
{
    const uint8_t *st = (const uint8_t *)ST_PAGE_STATE, *li = (const uint8_t *)ST_PAGE_LIGHT;
    if (ST_MODE != 0xFF || st[0] != 0xA5 || st[2] != 0xFF || li[14] != 0xAA || li[15] != 0x55)
        return;
#ifdef STOCK_FIRST_120
    for (int i = 0; i < 3; i++) /* changed since the start: leave it */
        if (ST_LIGHT[1 + i] != li[1 + i])
            return;
    for (int i = 0; i < 4; i++)
        if (ST_LIGHT[7 + i] != li[8 + i])
            return;
    if (ST_BRIGHT != li[9] || ST_SPEED != li[10])
        return;
#else
    for (int i = 0; i < 3; i++) /* changed since the start: leave it */
        if (ST_LIGHT[1 + i] != st[0x20 + i])
            return;
    if (ST_LIGHT[7] != st[0x23] || ST_LIGHT[8] != st[0x24] || ST_LIGHT[9] != st[0x25] || ST_LIGHT[10] != st[0x26] ||
        ST_BRIGHT != st[0x24] || ST_SPEED != st[0x25])
        return;
#endif
    light_t l = {li[0], li[1], li[2], li[3], li[8] == 1, st[4], st[5], li[11] == 1 || li[11] == 2};
    uint8_t e = l.effect && l.effect != 0x80 ? (uint8_t)(l.effect - 1) : 0x14;
    if (e > 0x14 || e != ST_EFFECT || e != st[1] || l.bright > 5 || l.speed > 5)
        return;
    ST_LIGHT[0] = l.effect; /* the stock start forgets this too; it tells the picture from "off" */
    light_t now = light_now();
    if (!same(&l, &now))
        light_apply(&l);
}

/* true if the page already holds this */
static bool holds(uint32_t page, const uint8_t *data, uint32_t n) { return equal((const void *)page, data, n); }

/* One page; true if there is nothing left to do */
static bool light_step(void)
{
    /* What command F0h saves, in its order (stock routine 0xDEC2) */
    static const uint16_t from[] = {ST_SAVED_FROM};
    light_t l = light_now();
    bool own = ST_MODE == 0xFF;
    if (own) {
        const uint8_t d[16] = {l.effect, l.r, l.g, l.b, 0, 0, 0, 0, l.rainbow, l.bright, l.speed, l.way, 0, 0, 0xAA, 0x55};
        if (!holds(ST_PAGE_LIGHT, d, sizeof d)) {
            st_page_write(ST_PAGE_LIGHT, d, 0, sizeof d);
            return false;
        }
    }
    uint8_t s[0x27];
    memcpy(s, (const void *)ST_PAGE_STATE, sizeof s);
#ifdef STOCK_FIRST_120
    uint8_t knob = s[0] == 0xA5 ? s[16] : 0; /* what the owner chose, not what take_knob() made of it */
#endif
    s[0] = 0xA5;
    for (unsigned i = 0; i < sizeof from / sizeof from[0]; i++)
        s[1 + i] = B8(0x20000000 + from[i]);
#ifdef STOCK_FIRST_120
    s[16] = knob;
#endif
    if (own) { /* where the stock start looks for them, see light_restore() */
        const uint8_t d[7] = {l.r, l.g, l.b, l.rainbow, l.bright, l.speed, l.way};
        memcpy(s + 0x20, d, sizeof d);
    }
    if (!holds(ST_PAGE_STATE, s, sizeof s))
        st_page_write(ST_PAGE_STATE, s, 0, sizeof s);
    v.have_old = false;
    return true;
}

static void sleep_step(void)
{
    uint8_t x = w.sleep;
    if (((const uint8_t *)ST_PAGE_OPTIONS)[6] != x)
        st_page_write(ST_PAGE_OPTIONS, &x, 6, 1);
    ST_SLEEP = x;
    st_activity(); /* restarts the waiting time with the new length */
}

/* ---- When --------------------------------------------------------------------- */

void settings_begin(void) { memset(&v, 0, sizeof v); }
void settings_ready(void) { v.ready = true; }
bool settings_waiting(void) { return w.todo != 0; }

/* Keys, knob or computer in use, or about to be */
static bool in_use(uint32_t now)
{
    uint8_t k = 0;
    for (int c = 0; c < 18; c++)
        k |= (uint8_t)(ST_KEYS[c] | ST_RAW[c] | ST_SEEN[c] | ST_WAIT[c]);
    if (!ST_USB_STEP)
        w.usb_at = now;
    return k || ST_UPLOAD || ST_LIVE_USB || ST_LIVE_AIR || ST_MEDIA_SEND || ST_MEDIA_UP ||
           (ST_USB_STEP && now - w.usb_at < STUCK_MS) || (ST_PAGE != 1 && ST_PAGE != 12) || ST_MENU;
}

bool settings_step(bool hold)
{
    uint32_t now = patch_millis();
    if (!v.restored && ST_LIGHT_STEP && !ST_UPLOAD) {
        v.restored = true;
        light_restore();
        return true;
    }
    if (in_use(now)) {
        w.rest_at = now;
        return false;
    }
    if (ST_COPY_DONE != 1) /* only for a moment, but every second: must not restart the pause */
        return false;
    if (!w.todo || hold || now < START_MS || now - w.rest_at < REST_MS || now - w.wrote_at < APART_MS)
        return false;
    /* Nearly empty and no cable: a stock page that is cut off in the middle costs
     * more than a light setting. Our own block has a second copy. */
    bool weak = ST_BATTERY < 10 && !ST_CABLE;
    if (weak && !(w.todo & OWN))
        return false;
    if (w.todo & OWN) {
        if (own_step())
            w.todo &= (uint8_t)~OWN;
    } else if (w.todo & LIGHT) {
        if (light_step())
            w.todo &= (uint8_t)~LIGHT;
    } else {
        sleep_step();
        w.todo = 0;
    }
    w.wrote_at = patch_millis();
    return true;
}
