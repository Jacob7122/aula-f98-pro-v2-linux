/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_os.h"

#include <string.h>

#include "f98_blocks.h"
#include "f98_data.h"
#include "f98_play.h"
#include "f98_ui.h"

#define U F98_S

#define STATUS_MS 100
#define ANIM_MS 50
#define IDLE_MS 30000u /* the menu closes by itself */
#define SAVE_MS 2000u  /* settings are stored this long after the last change */
#define TOAST_MS 1800u
#define WIPE_STEPS 8
#define WIPE_MS 16

/* Menu lines after the settings. */
enum { ACT_GAMES = F98_SET_COUNT, ACT_ABOUT, ACT_RESET, ACT_EXIT };

static const uint8_t menu_items[] = {
    F98_SET_EFFECT, F98_SET_COLOR, F98_SET_BRIGHTNESS, F98_SET_SPEED, F98_SET_DIRECTION,
    F98_SET_THEME,  F98_SET_SCREEN, F98_SET_CLOCK,     F98_SET_SLOT,  F98_SET_SLEEP,
    F98_SET_OS_MODE, ACT_GAMES,    ACT_ABOUT,          ACT_RESET,     ACT_EXIT,
};
#define MENU_COUNT ((int)sizeof menu_items)

static struct {
    uint8_t set[F98_SET_COUNT];
    uint32_t best;
    f98_status_t st;

    uint8_t screen;
    uint8_t sel[F98_SCR_PLAY + 1], top[F98_SCR_PLAY + 1]; /* per list screen */
    uint8_t edit, old;                                    /* setting being edited */
    bool confirm;                                         /* reset question is open */
    uint8_t confirm_sel;
    bool picture; /* the port is showing a slot */

    uint16_t phase; /* of the lighting preview */
    uint16_t held;  /* keys that are down */
    bool keys_free; /* a paused game gave the keys back */
    uint8_t repeat_key;
    int16_t repeat_ms;

    uint32_t now, tick_at, status_at, anim_at, input_at, changed_at, toast_at, wipe_at;
    bool changed;
    const char *toast;

    uint8_t wipe;     /* steps left */
    int16_t wipe_pos; /* pixels shown so far */
    bool wipe_back;
} os;

static const f98_dialog_t reset_dialog = {
    "Reset all?", "Clears settings", {"Cancel", "Reset"}, 2, 0};

/* ---- Saving ----------------------------------------------------------------- */

static uint16_t checksum(const uint8_t *p, int n)
{
    uint16_t a = 0xF9, b = 0x80;
    while (n--) {
        a = (uint16_t)((a + *p++) & 0xFF);
        b = (uint16_t)((b + a) & 0xFF);
    }
    return (uint16_t)(b << 8 | a);
}

void f98_os_pack(uint8_t *d, const uint8_t *settings, uint32_t best)
{
    d[0] = 'F';
    d[1] = '9';
    d[2] = 1; /* format */
    d[3] = F98_SET_COUNT;
    memcpy(d + 4, settings, F98_SET_COUNT);
    d += 4 + F98_SET_COUNT;
    for (int i = 0; i < 4; i++)
        d[i] = (uint8_t)(best >> (8 * i));
    uint16_t c = checksum(d - 4 - F98_SET_COUNT, F98_SAVE_SIZE - 2);
    d[4] = (uint8_t)c;
    d[5] = (uint8_t)(c >> 8);
}

bool f98_os_unpack(const uint8_t *d, uint8_t *settings, uint32_t *best)
{
    /* An older version had fewer settings: those added since keep their value. New
     * settings, and new entries in any list, must therefore go at the end. */
    int n = d[3];
    if (d[0] != 'F' || d[1] != '9' || d[2] != 1 || n < 1 || n > F98_SET_COUNT)
        return false;
    uint16_t c = checksum(d, 4 + n + 4);
    if (d[4 + n + 4] != (c & 0xFF) || d[4 + n + 5] != c >> 8)
        return false;
    for (int i = 0; i < n; i++) /* lists may have become shorter */
        if (d[4 + i] < f98_value_count((f98_setting_t)i))
            settings[i] = d[4 + i];
    d += 4 + n;
    *best = (uint32_t)d[0] | (uint32_t)d[1] << 8 | (uint32_t)d[2] << 16 | (uint32_t)d[3] << 24;
    if (*best > F98_BLOCKS_MAX_SCORE)
        *best = F98_BLOCKS_MAX_SCORE;
    return true;
}

static void save_now(void)
{
    uint8_t d[F98_SAVE_SIZE];
    f98_os_pack(d, os.set, os.best);
    f98_hal_save(d, sizeof d);
    os.changed = false;
}

static void touch(void)
{
    os.changed = true;
    os.changed_at = os.now;
}

static void load_defaults(void)
{
    for (int i = 0; i < F98_SET_COUNT; i++)
        os.set[i] = f98_settings[i].initial;
    os.best = 0;
}

static void apply(f98_setting_t key, uint8_t value)
{
    os.set[key] = value;
    f98_hal_set(key, value);
    if (key == F98_SET_THEME) {
        f98_th = &f98_themes[value];
        f98_gfx_dirty_all();
    }
}

/* ---- Home screen --------------------------------------------------------------- */

/* This frame dresses the screen as a post, with the date above the clock. */
#define HOME_POST (f98_th->frame == F98_FRAME_REPLY)
/* This background needs the room right of the clock; the lock keys move down. */
#define HOME_CORE (F98_WIDE && f98_th->background == F98_BG_CORE)
/* Clock over a curved shelf; round buttons carry the connection and the battery. */
#define HOME_SHELF F98_SHELF
/* This frame puts a dial and a calendar below a slim bar. */
#define HOME_DUAL (f98_th->frame == F98_FRAME_PANE)
#define BAR_H (8 * U + 1)
#define DUAL_CLOCK_Y (BAR_H + 2)
#define CAL_X (2 * U)
#define CAL_Y (F98_WIDE ? F98_H - F98_CAL_H - 2 : DUAL_CLOCK_Y + F98_DIGIT_H + 3)
#define DUAL_EFFECT_H (F98_WIDE ? F98_CAL_H - 10 * U - 1 : 11 * U)
#define DUAL_EFFECT_Y (F98_H - 2 - DUAL_EFFECT_H)
#define DUAL_DATE_Y (DUAL_EFFECT_Y - 10 * U)
#define DUAL_X (F98_WIDE ? CAL_X + F98_CAL_W + 2 * U : CAL_X) /* date and effect */
#define DUAL_PM_X (2 * U + F98_CLOCK_W - 3)
#define DUAL_PM_Y (DUAL_CLOCK_Y + F98_DIGIT_H + 1 - 5 * U)
#define DIAL_X0 (F98_WIDE ? 180 : CAL_X + F98_CAL_W) /* room for the dial */
#define DIAL_Y0 (F98_WIDE ? BAR_H : CAL_Y)
#define DIAL_Y1 (F98_WIDE ? CAL_Y : DUAL_DATE_Y)
#define DIAL_ROOM (F98_W - DIAL_X0 < DIAL_Y1 - DIAL_Y0 ? F98_W - DIAL_X0 : DIAL_Y1 - DIAL_Y0)
#define DIAL_R ((DIAL_ROOM - 3) / 2)
#define DIAL_X ((F98_W + DIAL_X0) / 2)
#define DIAL_Y ((DIAL_Y0 + DIAL_Y1) / 2)
#if F98_WIDE
#define HOME_GAP ((F98_H - 26 * U - F98_DIGIT_H) / 5)
#define CHIP_W (F98_BLADES || HOME_DUAL ? 18 * U : HOME_SHELF ? 20 * U : 26 * U)
#define CLOCK_X (F98_BLADES ? 9 * U : HOME_DUAL ? 2 * U : HOME_SHELF \
    ? (F98_W - F98_CLOCK_W + F98_DIGIT_GAP) / 2 : (F98_W - F98_CLOCK_W - CHIP_W) / 3)
#define CHIP_GAP (F98_S == 2 ? 3 : 2)
#define CHIP_H (HOME_SHELF || HOME_DUAL ? 7 * U : (F98_DIGIT_H - 2 * CHIP_GAP) / 3)
#define CHIP_X(i) (HOME_DUAL ? DUAL_CHIP_X(i) : HOME_SHELF \
    ? F98_W / 2 + 23 * U * ((i) - 1) - 10 * U : HOME_CORE \
    ? F98_W - CLOCK_X - 19 * U * (3 - (i)) + U : F98_W - CHIP_W - CLOCK_X)
#define CHIP_Y(i) (HOME_DUAL ? U / 2 : HOME_SHELF ? F98_H - 9 * U : HOME_CORE ? DATE_Y - U / 2 \
    : CLOCK_Y + (i) * (CHIP_H + CHIP_GAP))
#else
#define HOME_GAP ((F98_H - 37 * U - F98_DIGIT_H) / 6)
#define CHIP_SIDE (F98_BLADES ? 11 * U : 4 * U)
#define CHIP_W (HOME_DUAL ? 18 * U : HOME_SHELF ? 17 * U : (F98_W - 8 * U - 2 * CHIP_SIDE) / 3)
#define CLOCK_X ((F98_W - F98_CLOCK_W + F98_DIGIT_GAP) / 2)
#define CHIP_H (HOME_DUAL ? 7 * U : 11 * U)
#define CHIP_X(i) (HOME_DUAL ? DUAL_CHIP_X(i) : HOME_SHELF \
    ? F98_W / 2 + 19 * U * ((i) - 1) - 8 * U \
    : CHIP_SIDE + (i) * (CHIP_W + 4 * U))
#define CHIP_Y(i) (HOME_DUAL ? U / 2 : HOME_SHELF ? F98_BUTTON_Y - 5 * U \
    : STATUS_Y + 15 * U + 3 * HOME_GAP + F98_DIGIT_H)
#endif
#define DUAL_CHIP_X(i) (F98_W / 2 - 31 * U + (i) * 19 * U)
#define STATUS_Y (HOME_DUAL ? 0 : HOME_GAP)
#define SHELF_GAP ((F98_SHELF_Y - EFFECT_Y - 11 * U - F98_DIGIT_H - 7 * U) / 3)
#define CLOCK_Y (HOME_DUAL ? DUAL_CLOCK_Y : HOME_SHELF ? (F98_WIDE ? F98_SHELF_Y - F98_DIGIT_H - U \
    : EFFECT_Y + 11 * U + SHELF_GAP) : STATUS_Y + 8 * U + HOME_GAP + (HOME_POST \
    ? 7 * U + 3 : 0))
#define DATE_Y (HOME_DUAL ? DUAL_DATE_Y : HOME_SHELF ? (F98_WIDE ? F98_SHELF_Y + 7 * U - 1 \
    : CLOCK_Y + F98_DIGIT_H + SHELF_GAP) : HOME_POST ? STATUS_Y + 9 * U \
    : CLOCK_Y + F98_DIGIT_H + HOME_GAP)
#define EFFECT_H (HOME_DUAL ? DUAL_EFFECT_H : 11 * U)
#define EFFECT_Y (HOME_DUAL ? DUAL_EFFECT_Y : HOME_SHELF ? U + 1 : F98_H - HOME_GAP - 11 * U)
#define EFFECT_X (HOME_DUAL ? DUAL_X : F98_EDGE)
#define EFFECT_W (HOME_DUAL ? F98_W - CAL_X - DUAL_X : F98_W - 2 * F98_EDGE)
#define STRIP_BELOW (F98_WIDE && HOME_DUAL) /* and not beside the name */
#define STRIP_W (STRIP_BELOW ? EFFECT_W - 8 * U : STRIP_SIDE_W)
#define STRIP_X (EFFECT_X + EFFECT_W - STRIP_W - (STRIP_BELOW ? 4 : 3) * U)
#define STRIP_Y (EFFECT_Y + (STRIP_BELOW ? 12 * U : 3 * U))
#define STRIP_SIDE_W (F98_S == 2 ? (F98_BLADES ? 42 : 82) : (F98_BLADES ? 23 : 41))
#define STRIP_H (5 * U)

/* Without a leading digit the clock moves over, unless its unlit parts show. */
static int clock_x(const f98_status_t *st)
{
    bool blank = os.set[F98_SET_CLOCK] && st->time_valid && (st->hour + 11) % 12 + 1 < 10;
    if (!blank || f98_th->clock == F98_CLOCK_SEGMENT || f98_th->clock == F98_CLOCK_MATRIX)
        return CLOCK_X;
    return CLOCK_X - (F98_DIGIT_W + F98_DIGIT_GAP) / (F98_WIDE && !HOME_SHELF && !HOME_DUAL ? 1 : 2);
}

static char *put(char *p, const char *s)
{
    while (*s)
        *p++ = *s++;
    *p = 0;
    return p;
}

static const char *const conn[] = {"USB", "2.4G", "BT 1", "BT 2", "BT 3"};
static const char days[] = "Sun\0Mon\0Tue\0Wed\0Thu\0Fri\0Sat";

static char *put2(char *p, int v)
{
    *p++ = (char)('0' + v / 10 % 10);
    *p++ = (char)('0' + v % 10);
    return p;
}

/* Name, connection and battery; date and number; the line between two posts. */
static void paint_post(void)
{
    const f98_theme_t *t = f98_th;
    const f98_status_t *st = &os.st;
    char text[28], *p = text;

    f98_gfx_fill(2 * U, EFFECT_Y - 3 * U, F98_W - 4 * U, 1, t->border);
    if (f98_gfx_visible(0, STATUS_Y, F98_W, 9 * U)) {
        int x = F98_W - 4 * U, y = STATUS_Y + U;
        f98_gfx_text(4 * U, STATUS_Y, "Anonymous", t->title_font, t->good);
        if (st->battery != F98_BATTERY_UNKNOWN) {
            uint8_t b = st->battery > 100 ? 100 : st->battery;
            p += f98_utoa(b, p);
            *p++ = '%';
            *p = 0;
            x -= F98_BATTERY_W - U;
            f98_ui_battery(x, STATUS_Y, b, st->charging);
            x -= 2 * U + f98_gfx_text_w(text, F98_FACE_TINY);
            f98_gfx_text(x, y, text, F98_FACE_TINY, t->text);
            x -= 3 * U;
        }
        const char *c = conn[st->conn < F98_CONN_COUNT ? st->conn : 0];
        x -= f98_gfx_text_w("[]", t->font) + f98_gfx_text_w(c, F98_FACE_TINY);
        x = f98_gfx_text(x, STATUS_Y, "[", t->font, t->text);
        x = f98_gfx_text(x, y, c, F98_FACE_TINY, t->accent2);
        f98_gfx_text(x, STATUS_Y, "]", t->font, t->text);
    }
    if (f98_gfx_visible(0, DATE_Y, F98_W, 9 * U)) {
        if (st->time_valid) {
            int h = st->hour % 24;
            p = put2(text, (st->month + 11) % 12 + 1);
            *p++ = '/';
            p = put2(p, st->day);
            if (!os.set[F98_SET_CLOCK]) {
                *p++ = '/';
                p = put2(p, st->year % 100);
            }
            *p++ = '(';
            p = put(p, &days[(st->weekday % 7) * 4]);
            *p++ = ')';
            if (os.set[F98_SET_CLOCK])
                p = put(p, h >= 12 ? "PM" : "AM");
            p = put(p, " No.");
            /* Four digits, one more every minute. */
            f98_utoa((uint32_t)(1000 + st->day % 6 * 1440 + h * 60 + st->minute % 60), p);
        } else {
            put(text, "Clock not set");
        }
        f98_gfx_text_fit(4 * U, DATE_Y, F98_W - 8 * U, text, t->font, t->text);
    }
}

static void paint_buttons(void)
{
    const f98_theme_t *t = f98_th;
    const f98_status_t *st = &os.st;
    const int x = F98_BUTTON_X, right = F98_W - 1 - x, y = F98_BUTTON_Y, w = 2 * F98_BUTTON_R;
    char text[12];
    if (!f98_gfx_visible(0, y - F98_BUTTON_R - 1, F98_W, 2 * F98_BUTTON_R + 3))
        return;
    f98_ui_button(x);
    f98_ui_button(right);
    uint8_t c = st->conn < F98_CONN_COUNT ? st->conn : 0;
    f98_gfx_icon(x - 4 * U, y - 8 * U, c == F98_CONN_USB ? F98_ICON_USB : F98_ICON_RADIO, t->font,
                 t->accent);
    f98_ui_text_center(x - w / 2, w, y + U + 1, conn[c], F98_FACE_TINY, t->text);
    int n = 1;
    text[0] = '-';
    if (st->battery != F98_BATTERY_UNKNOWN) {
        uint8_t b = st->battery > 100 ? 100 : st->battery;
        f98_ui_battery(right - 6 * U, y - 7 * U, b, st->charging);
        n = f98_utoa(b, text);
        text[n++] = '%';
    }
    text[n] = 0;
    f98_ui_text_center(right - w / 2, w, y + U + 1, text, F98_FACE_TINY, t->text);
}

/* The parts that no other theme has. */
static void paint_dual(void)
{
    const f98_theme_t *t = f98_th;
    const f98_status_t *st = &os.st;
    int day = 0, days_n = 0, first = 0;

    f98_gfx_fill(0, 0, F98_W, BAR_H - 1, t->panel);
    f98_gfx_fill(0, BAR_H - 1, F98_W, 1, t->border);
    f98_ui_dial(DIAL_X, DIAL_Y, DIAL_R, st->time_valid ? st->hour % 24 : -1, st->minute % 60);
    if (st->time_valid) {
        day = st->day;
        days_n = f98_month_days(st->year, (st->month + 11) % 12 + 1);
        first = f98_month_start(st->weekday, day);
    }
    f98_ui_calendar(CAL_X, CAL_Y, first, days_n, day);
}

static void paint_home(void)
{
    static const char *const chip[] = {"CAPS", "NUM", "WIN"};
    static const char months[] = "Jan\0Feb\0Mar\0Apr\0May\0Jun\0Jul\0Aug\0Sep\0Oct\0Nov\0Dec";
    const f98_theme_t *t = f98_th;
    const f98_status_t *st = &os.st;
    char text[24];

    f98_ui_background();
    if (HOME_POST)
        paint_post();
    else if (HOME_SHELF)
        paint_buttons();
    if (HOME_DUAL)
        paint_dual();
    if (!HOME_POST && !HOME_SHELF && f98_gfx_visible(0, STATUS_Y, F98_W, 9 * U)) {
        const int edge = HOME_DUAL ? U : F98_EDGE, ty = STATUS_Y + (HOME_DUAL ? 3 * U : U) / 2;
        const uint8_t font = HOME_DUAL ? F98_FACE_TINY : t->font;
        uint8_t c = st->conn < F98_CONN_COUNT ? st->conn : 0;
        f98_gfx_icon(edge, STATUS_Y, c == F98_CONN_USB ? F98_ICON_USB : F98_ICON_RADIO, t->font,
                     t->accent);
        int x = f98_gfx_text(edge + F98_ICON + (HOME_DUAL ? 2 : 3) * U, ty, conn[c], font, t->text);
        if (HOME_CORE && os.set[F98_SET_CLOCK] && st->time_valid)
            f98_gfx_text(x + 8 * U, STATUS_Y + U / 2, st->hour >= 12 ? "PM" : "AM", t->font,
                         t->accent);
        if (st->battery != F98_BATTERY_UNKNOWN) {
            uint8_t b = st->battery > 100 ? 100 : st->battery;
            int bx = F98_W - edge - F98_BATTERY_W + U;
            int n = f98_utoa(b, text);
            text[n] = '%';
            text[n + 1] = 0;
            f98_ui_battery(bx, STATUS_Y + U / 2, b, st->charging);
            f98_gfx_text(bx - (HOME_DUAL ? 2 : 3) * U - f98_gfx_text_w(text, font), ty, text, font,
                         t->text);
        }
    }

    bool half = os.set[F98_SET_CLOCK];
    int8_t d[4] = {-2, -2, -2, -2};
    if (st->time_valid) {
        int h = st->hour % 24, m = st->minute % 60;
        if (half)
            h = (h + 11) % 12 + 1;
        d[0] = (int8_t)(h / 10);
        if (half && !d[0])
            d[0] = -1;
        d[1] = (int8_t)(h % 10);
        d[2] = (int8_t)(m / 10);
        d[3] = (int8_t)(m % 10);
    }
    f98_ui_clock(clock_x(st), CLOCK_Y, d, !st->time_valid || st->second % 2 == 0);

#if F98_WIDE
    if ((HOME_SHELF || HOME_DUAL) && half && st->time_valid)
        f98_gfx_text(HOME_DUAL ? DUAL_PM_X : clock_x(st) + F98_CLOCK_W + U,
                     HOME_DUAL ? DUAL_PM_Y : CLOCK_Y + F98_DIGIT_H - 9 * U,
                     st->hour >= 12 ? "PM" : "AM", HOME_DUAL ? F98_FACE_TINY : t->font, t->accent);
#endif

    if (!F98_WIDE || t->background == F98_BG_TOWERS)
        f98_ui_shade(DATE_Y - U, 9 * U, F98_SHADE);
    if (!HOME_POST && f98_gfx_visible(0, DATE_Y, F98_W, 9 * U)) {
        if (st->time_valid) {
            char *p = put(text, &days[(st->weekday % 7) * 4]);
            *p++ = ' ';
            p += f98_utoa(st->day, p);
            *p++ = ' ';
            p = put(p, &months[((st->month + 11) % 12) * 4]);
            if (HOME_CORE || STRIP_BELOW || (HOME_SHELF && F98_WIDE)) {
                *p = 0; /* no room for the year */
            } else if (F98_WIDE || !half) {
                *p++ = ' ';
                f98_utoa(st->year, p);
            } else {
                put(p, st->hour >= 12 ? "  PM" : "  AM");
            }
        } else {
            put(text, STRIP_BELOW ? "Not set" : "Clock not set");
        }
#if F98_WIDE
        int side = F98_BLADES ? F98_EDGE : HOME_DUAL ? DUAL_X : CLOCK_X;
        if (HOME_SHELF)
            f98_ui_text_center(0, F98_W, DATE_Y, text, t->font, t->text);
        else
            f98_gfx_text(side, DATE_Y, text, t->font, t->text);
        if (half && st->time_valid && !HOME_CORE && !HOME_SHELF && !HOME_DUAL) {
            const char *s = st->hour >= 12 ? "PM" : "AM";
            f98_gfx_text(F98_W - side - f98_gfx_text_w(s, t->font), DATE_Y, s, t->font,
                         t->accent);
        }
#else
        f98_ui_text_center(0, F98_W, DATE_Y, text, t->font, t->text);
#endif
    }

    if (t->frame == F98_FRAME_VISOR && F98_WIDE)
        f98_ui_tracker(F98_W * 78 / 100, DATE_Y + 4 * U, 5 * U);

    for (int i = 0; i < 3; i++)
        f98_ui_chip(CHIP_X(i), CHIP_Y(i), HOME_CORE ? 18 * U : CHIP_W, CHIP_H, chip[i],
                    (st->locks >> i) & 1);

    if (f98_gfx_visible(0, EFFECT_Y - U, F98_W, EFFECT_H + 2 * U)) {
        f98_ui_panel(EFFECT_X, EFFECT_Y, EFFECT_W, EFFECT_H);
        int x = EFFECT_X + 4 * U;
        uint16_t c = HOME_POST ? t->good : t->text;
        if (HOME_POST)
            x = f98_gfx_text(x, EFFECT_Y + 2 * U - 1, ">", t->font, c);
        f98_gfx_text_fit(x, EFFECT_Y + 2 * U - 1, (STRIP_BELOW ? F98_W : STRIP_X) - 3 * U - x,
                         f98_effects[os.set[F98_SET_EFFECT]].name, t->font, c);
        f98_ui_preview(STRIP_X, STRIP_Y, STRIP_W, STRIP_H, os.set, os.phase);
    }
}

/* Mark the parts of the home screen that changed between two states. */
static void track_status(const f98_status_t *a, const f98_status_t *b)
{
    if (a->conn != b->conn || a->battery != b->battery || a->charging != b->charging ||
        ((HOME_CORE || HOME_SHELF) && a->hour != b->hour) || /* AM or PM */
        a->time_valid != b->time_valid)
        f98_gfx_dirty(0, HOME_SHELF ? 0 : STATUS_Y, F98_W, HOME_SHELF ? F98_H : 9 * U);
    if (a->time_valid != b->time_valid || a->hour != b->hour || a->minute != b->minute) {
        f98_gfx_dirty(CLOCK_X - 1, CLOCK_Y - 1, F98_CLOCK_W + 2, F98_DIGIT_H + 2);
        if (HOME_DUAL)
            f98_gfx_dirty(F98_WIDE ? DUAL_PM_X : DIAL_X - DIAL_R, DIAL_Y - DIAL_R, F98_W,
                          2 * DIAL_R + 1);
    } else if (a->second != b->second)
        f98_gfx_dirty(clock_x(b) + 2 * (F98_DIGIT_W + F98_DIGIT_GAP), CLOCK_Y, F98_COLON_W,
                      F98_DIGIT_H);
    if (a->time_valid != b->time_valid || a->day != b->day || a->month != b->month ||
        a->year != b->year || a->weekday != b->weekday || (a->hour >= 12) != (b->hour >= 12)) {
        f98_gfx_dirty(0, DATE_Y, F98_W, 9 * U);
        if (HOME_DUAL)
            f98_gfx_dirty(CAL_X, CAL_Y, F98_CAL_W, F98_CAL_H);
    }
    if (HOME_POST && (a->hour != b->hour || a->minute != b->minute)) /* post number */
        f98_gfx_dirty(0, DATE_Y, F98_W, 9 * U);
    for (int i = 0; i < 3; i++)
        if ((a->locks ^ b->locks) >> i & 1)
            f98_gfx_dirty(CHIP_X(i), CHIP_Y(i), CHIP_W, CHIP_H);
}

/* ---- Lists ------------------------------------------------------------------------ */

static bool is_lighting(uint8_t key) { return key <= F98_SET_DIRECTION; }

static bool is_slider(void)
{
    return os.screen == F98_SCR_EDIT && f98_settings[os.edit].slider;
}

/* Editing a lighting setting shows the preview strip below the list. */
#define PREVIEW_H (F98_S == 2 ? 20 : 14)
static int list_rows(void)
{
    int h = F98_H - F98_TITLE_H;
    if (os.screen == F98_SCR_EDIT && is_lighting(os.edit))
        h -= PREVIEW_H;
    return h / F98_ROW_H;
}

static int list_count(void)
{
    switch (os.screen) {
    case F98_SCR_MENU: return MENU_COUNT;
    case F98_SCR_EDIT: return f98_value_count((f98_setting_t)os.edit);
    case F98_SCR_GAMES: return 4;
    case F98_SCR_PONG_MODE: return F98_PONG_MODES;
    default: return 0;
    }
}

static void color_swatch(uint8_t color, uint16_t out[4])
{
    for (int i = 0; i < 4; i++)
        out[i] = f98_color_rgb(color, (uint8_t)(i * 64 + 8));
}

static void list_item(int i, f98_row_t *r, char *buf, uint16_t swatch[4])
{
    static const char *const actions[] = {"Games", "About", "Factory reset", "Exit"};
    static const uint8_t icons[] = {F98_ICON_PAD, F98_ICON_INFO, F98_ICON_RESET, F98_ICON_PLAY};
    static const char *const modes[] = {"Easy", "Normal", "Hard", "Two players"};
    static const char *const games[] = {"Blocks", "Pong", "Breakout", "3D maze"};
    static const uint8_t game_icons[] = {F98_ICON_BLOCKS, F98_ICON_PADDLE, F98_ICON_BREAKOUT, F98_ICON_MAZE};
    const uint8_t effect = os.set[F98_SET_EFFECT];

    memset(r, 0, sizeof *r);
    r->selected = i == os.sel[os.screen];
    switch (os.screen) {
    case F98_SCR_MENU: {
        uint8_t m = menu_items[i];
        if (m >= F98_SET_COUNT) {
            r->label = actions[m - F98_SET_COUNT];
            r->icon = icons[m - F98_SET_COUNT];
            break;
        }
        f98_setting_t key = (f98_setting_t)m;
        r->label = f98_settings[m].label;
        r->icon = f98_settings[m].icon;
        r->faded = !f98_effect_uses(effect, key);
        r->value = r->faded ? "-" : f98_value_name(key, os.set[m], effect, buf);
        if (key == F98_SET_COLOR && !r->faded) {
            color_swatch(os.set[m], swatch);
            r->swatch = swatch;
        }
        break;
    }
    case F98_SCR_EDIT:
        r->label = f98_value_name((f98_setting_t)os.edit, (uint8_t)i, effect, buf);
        if (os.edit == F98_SET_COLOR) {
            color_swatch((uint8_t)i, swatch);
            r->swatch = swatch;
        }
        if (i == os.old)
            r->value_icon = F98_ICON_CHECK;
        break;
    case F98_SCR_GAMES:
        r->label = games[i];
        r->icon = game_icons[i];
        if (!i && os.best) {
            f98_utoa(os.best, buf);
            r->value = buf;
        }
        break;
    case F98_SCR_PONG_MODE:
        r->label = modes[i];
        r->icon = i == 3 ? F98_ICON_PLAYERS : F98_ICON_PADDLE;
        break;
    }
}

static const char *list_title(void)
{
    switch (os.screen) {
    case F98_SCR_MENU: return "Menu";
    case F98_SCR_EDIT: return f98_settings[os.edit].label;
    case F98_SCR_GAMES: return "Games";
    case F98_SCR_PONG_MODE: return "Pong";
    default: return "F98 OS";
    }
}

/* This frame has a row of categories instead of a heading. */
#define CATEGORIES (f98_th->frame == F98_FRAME_SILK)

static void paint_title(const char *title, const char *right)
{
    static const char *const names[] = {"Light", "Screen", "System", "Games", "About"};
    static const uint8_t category[ACT_EXIT + 1] = {
        [F98_SET_SLEEP] = 2, [F98_SET_OS_MODE] = 2, [F98_SET_SLOT] = 1, [F98_SET_THEME] = 1,
        [F98_SET_SCREEN] = 1, [F98_SET_CLOCK] = 1, [ACT_GAMES] = 3, [ACT_ABOUT] = 4,
        [ACT_RESET] = 4, [ACT_EXIT] = 4,
    };
    int c = category[os.screen == F98_SCR_MENU    ? menu_items[os.sel[F98_SCR_MENU]]
                     : os.screen == F98_SCR_EDIT  ? os.edit
                     : os.screen == F98_SCR_ABOUT ? ACT_ABOUT
                                                  : ACT_GAMES];
    if (CATEGORIES)
        f98_ui_categories(c, os.screen == F98_SCR_MENU ? names[c] : title, right);
    else
        f98_ui_title(title, right);
}

#define PREVIEW_X (F98_BLADES ? 15 * U : F98_S == 2 ? 13 : 5)

static void preview_dirty(void)
{
    f98_gfx_dirty(PREVIEW_X, F98_H - PREVIEW_H + 3 * U, F98_W - 2 * PREVIEW_X, PREVIEW_H - 5 * U);
}

static void paint_list(void)
{
    char pos[12], buf[12];
    uint16_t swatch[4];
    int count = list_count(), rows = list_rows(), top = os.top[os.screen];

    int n = f98_utoa((uint32_t)os.sel[os.screen] + 1, pos);
    pos[n++] = '/';
    f98_utoa((uint32_t)count, pos + n);
    paint_title(list_title(), is_slider() ? 0 : pos);

    if (is_slider()) {
        bool from_one = os.edit == F98_SET_SCREEN;
        int value = os.set[os.edit] + from_one, area = F98_H - F98_TITLE_H;
        if (is_lighting(os.edit))
            area -= PREVIEW_H;
        int y = F98_TITLE_H + (area - F98_DIGIT_H) / 2, x = 12 * U;
        f98_ui_digit(x, y, value);
        x += F98_DIGIT_W + 12 * U;
        f98_ui_slider(x, y + U, F98_W - x - 12 * U, F98_DIGIT_H - 2 * U, value,
                      count - 1 + from_one);
    } else {
        bool bar = count > rows;
        for (int i = 0; i < rows && top + i < count; i++) {
            f98_row_t r;
            int y = F98_TITLE_H + i * F98_ROW_H;
            if (!f98_gfx_visible(0, y, F98_W, F98_ROW_H))
                continue;
            list_item(top + i, &r, buf, swatch);
            f98_ui_row(y, F98_W - (bar ? 2 * U : 0), &r);
        }
        if (bar)
            f98_ui_scrollbar(F98_TITLE_H, rows * F98_ROW_H, top, rows, count);
    }
    if (os.screen == F98_SCR_EDIT && is_lighting(os.edit))
        f98_ui_preview(PREVIEW_X, F98_H - PREVIEW_H + 3 * U, F98_W - 2 * PREVIEW_X,
                       PREVIEW_H - 5 * U, os.set, os.phase);
}

static void paint_about(void)
{
    static const char *const lines[] = {("Version " F98_VERSION), "Open source GPL2+",
                                        "Turn: choose", "Press: select", "Hold: go back"};
    const f98_theme_t *t = f98_th;
    int h = (F98_H - F98_TITLE_H - 4 * U) / 5;
    paint_title("F98 OS", 0);
    f98_ui_shade(F98_TITLE_H, F98_H, F98_SHADE);
    for (int i = 0; i < 5; i++)
        f98_gfx_text_fit(F98_EDGE, F98_TITLE_H + 2 * U + i * h + (h - 9 * U) / 2, F98_W - 2 * F98_EDGE,
                         lines[i], t->font, i < 2 ? t->text : t->dim);
}

/* Bring the selected line into view; redraw only what changed. */
static void list_select(int sel)
{
    uint8_t *s = &os.sel[os.screen], *top = &os.top[os.screen];
    int rows = list_rows(), old = *s, old_top = *top, count = list_count();
    *s = (uint8_t)sel;
    if (sel < old_top)
        *top = (uint8_t)sel;
    else if (sel >= old_top + rows)
        *top = (uint8_t)(sel - rows + 1);
    if (*top + rows > count)
        *top = (uint8_t)(count > rows ? count - rows : 0);
    if (*top != old_top) {
        f98_gfx_dirty_all();
        return;
    }
    f98_gfx_dirty(CATEGORIES ? 0 : F98_W / 2, 0, F98_W, F98_TITLE_H); /* position */
    f98_gfx_dirty(0, F98_TITLE_H + (old - *top) * F98_ROW_H, F98_W, F98_ROW_H);
    f98_gfx_dirty(0, F98_TITLE_H + (sel - *top) * F98_ROW_H, F98_W, F98_ROW_H);
}

/* ---- Moving between screens ----------------------------------------------------- */

static void toast(const char *text)
{
    os.toast = text;
    os.toast_at = os.now;
    f98_ui_toast_dirty();
}

static void paint(void)
{
    if (os.screen == F98_SCR_HOME) {
        paint_home();
    } else if (os.screen == F98_SCR_PLAY) {
        f98_play_paint();
    } else {
        f98_ui_background();
        if (os.screen == F98_SCR_ABOUT)
            paint_about();
        else
            paint_list();
    }
    if (os.confirm) {
        f98_dialog_t d = reset_dialog;
        d.sel = os.confirm_sel;
        f98_ui_dialog(&d);
    }
    if (os.toast)
        f98_ui_toast(os.toast);
    if (os.wipe) /* bright edge of the transition */
        f98_gfx_fill(os.wipe_back ? os.wipe_pos - 2 * U : F98_W - os.wipe_pos, 0, 2 * U, F98_H,
                     f98_th->accent);
}

static void stop_wipe(void)
{
    if (os.wipe) {
        os.wipe = 0;
        f98_gfx_dirty_all();
    }
}

static void go(uint8_t screen, bool back)
{
    bool was_open = os.screen != F98_SCR_HOME, open = screen != F98_SCR_HOME;
    if (os.picture) {
        f98_hal_slot_stop();
        os.picture = false;
    }
    os.screen = screen;
    os.confirm = false;
    os.toast = 0;
    os.held = 0;
    os.keys_free = false;
    os.repeat_ms = 0;
    if (open != was_open)
        f98_hal_capture_keys(open);
    if (!open) {
        if (os.changed)
            save_now();
        if (os.set[F98_SET_SLOT]) {
            os.picture = f98_hal_slot_start(os.set[F98_SET_SLOT]);
            if (!os.picture)
                os.toast = "Slot is empty";
            os.toast_at = os.now;
        }
    }
    /* The new screen is uncovered in bands, so every pixel is sent once. */
    f98_gfx_dirty_none();
    os.wipe = WIPE_STEPS;
    os.wipe_pos = 0;
    os.wipe_back = back;
    os.wipe_at = os.now - WIPE_MS;
}

static void wipe_tick(void)
{
    if (os.now - os.wipe_at < WIPE_MS)
        return;
    os.wipe_at = os.now;
    int left = --os.wipe, old = os.wipe_pos;
    /* Fast at first, then slower. */
    int pos = F98_W - F98_W * left * left / (WIPE_STEPS * WIPE_STEPS);
    os.wipe_pos = (int16_t)pos;
    int from = old > 2 * U ? old - 2 * U : 0; /* also the previous edge */
    f98_gfx_dirty(os.wipe_back ? from : F98_W - pos, 0, pos - from, F98_H);
}

static void open_list(uint8_t screen, int sel, bool back)
{
    go(screen, back);
    os.sel[screen] = 0;
    os.top[screen] = 0;
    list_select(sel);
    f98_gfx_dirty_none();
}

static void open_edit(uint8_t key)
{
    os.edit = key;
    os.old = os.set[key];
    open_list(F98_SCR_EDIT, os.old, false);
}

static void start_game(f98_play_t game, uint8_t mode)
{
    f98_play_start(game, mode, f98_hal_entropy() ^ (os.now * 2654435761u), os.best);
    go(F98_SCR_PLAY, false);
    if (game == F98_PLAY_PONG && mode == 3) {
        os.toast = "Knob vs Arrows";
        os.toast_at = os.now;
    }
}

static void keep_best(void)
{
    uint32_t b = f98_play_best();
    if (b > os.best) {
        os.best = b;
        touch();
    }
}

static void factory_reset(void)
{
    load_defaults();
    for (int i = 0; i < F98_SET_COUNT; i++)
        apply((f98_setting_t)i, os.set[i]);
    f98_hal_factory_reset();
    save_now();
    go(F98_SCR_HOME, true);
    os.toast = "Reset done";
    os.toast_at = os.now;
}

/* ---- Input --------------------------------------------------------------------------- */

static void go_back(void)
{
    switch (os.screen) {
    case F98_SCR_EDIT: /* leaving without a press puts the old value back */
        if (os.set[os.edit] != os.old)
            apply((f98_setting_t)os.edit, os.old);
        go(F98_SCR_MENU, true);
        break;
    case F98_SCR_GAMES:
    case F98_SCR_ABOUT: go(F98_SCR_MENU, true); break;
    case F98_SCR_PONG_MODE: go(F98_SCR_GAMES, true); break;
    default: go(F98_SCR_HOME, true); break;
    }
}

/* Settings that take effect while scrolling through the values. */
static bool is_live(uint8_t key)
{
    return is_lighting(key) || key == F98_SET_THEME || key == F98_SET_SCREEN;
}

static void turn(int step)
{
    int count = list_count(), sel = os.sel[os.screen] + step;
    if (is_slider()) {
        if (sel < 0 || sel >= count)
            return;
        os.sel[os.screen] = (uint8_t)sel;
        apply((f98_setting_t)os.edit, (uint8_t)sel);
        f98_gfx_dirty(0, F98_TITLE_H, F98_W, F98_H - F98_TITLE_H);
        return;
    }
    sel = sel < 0 ? count - 1 : sel >= count ? 0 : sel;
    list_select(sel);
    if (os.screen == F98_SCR_EDIT && is_live(os.edit)) {
        apply((f98_setting_t)os.edit, (uint8_t)sel);
        if (is_lighting(os.edit))
            preview_dirty();
    }
}

static void choose(void)
{
    uint8_t sel = os.sel[os.screen];
    switch (os.screen) {
    case F98_SCR_MENU: {
        uint8_t m = menu_items[sel];
        if (m < F98_SET_COUNT) {
            if (f98_effect_uses(os.set[F98_SET_EFFECT], (f98_setting_t)m))
                open_edit(m);
            else
                toast("Not used here");
        } else if (m == ACT_GAMES) {
            open_list(F98_SCR_GAMES, 0, false);
        } else if (m == ACT_ABOUT) {
            go(F98_SCR_ABOUT, false);
        } else if (m == ACT_RESET) {
            os.confirm = true;
            os.confirm_sel = 0;
            f98_ui_dialog_dirty(&reset_dialog);
        } else {
            go(F98_SCR_HOME, true);
        }
        break;
    }
    case F98_SCR_EDIT:
        if (sel != os.set[os.edit])
            apply((f98_setting_t)os.edit, sel);
        if (sel != os.old)
            touch();
        go(F98_SCR_MENU, true);
        break;
    case F98_SCR_GAMES:
        if (sel == 1)
            open_list(F98_SCR_PONG_MODE, os.set[F98_SET_PONG_LEVEL], false);
        else
            start_game(sel == 0 ? F98_PLAY_BLOCKS : sel == 2 ? F98_PLAY_BREAKOUT : F98_PLAY_MAZE, 0);
        break;
    case F98_SCR_PONG_MODE:
        if (os.set[F98_SET_PONG_LEVEL] != sel) {
            os.set[F98_SET_PONG_LEVEL] = sel;
            touch();
        }
        start_game(F98_PLAY_PONG, sel);
        break;
    default: go_back(); break;
    }
}

static void confirm_event(f98_input_t in)
{
    switch (in) {
    case F98_IN_ESC:
    case F98_IN_KNOB_LONG: os.confirm = false; break;
    case F98_IN_ENTER:
    case F98_IN_SPACE:
    case F98_IN_KNOB_PRESS:
        if (os.confirm_sel) {
            factory_reset();
            return;
        }
        os.confirm = false;
        break;
    case F98_IN_UP:
    case F98_IN_LEFT:
    case F98_IN_KNOB_LEFT: os.confirm_sel = 0; break;
    default: os.confirm_sel = 1; break;
    }
    f98_ui_dialog_dirty(&reset_dialog);
}

static void press(f98_input_t in)
{
    if (os.confirm) {
        confirm_event(in);
        return;
    }
    switch (in) {
    case F98_IN_KNOB_LEFT:
    case F98_IN_UP: turn(-1); break;
    case F98_IN_KNOB_RIGHT:
    case F98_IN_DOWN: turn(1); break;
    case F98_IN_LEFT:
        if (is_slider())
            turn(-1);
        else
            go_back();
        break;
    case F98_IN_RIGHT:
        if (is_slider())
            turn(1);
        else if (os.screen != F98_SCR_ABOUT)
            choose();
        break;
    case F98_IN_KNOB_PRESS:
    case F98_IN_ENTER:
    case F98_IN_SPACE: choose(); break;
    default: go_back(); break;
    }
}

bool f98_os_event(f98_input_t in, bool down)
{
    if ((unsigned)in >= F98_IN_COUNT)
        return false;
    uint16_t bit = (uint16_t)(1u << in);
    os.now = f98_hal_millis();
    if (os.screen == F98_SCR_HOME) {
        if (in != F98_IN_KNOB_LONG || !down)
            return false;
        os.input_at = os.now;
        open_list(F98_SCR_MENU, 0, false);
        return true;
    }
    os.input_at = os.now;
    bool key = in >= F98_IN_UP;
    if (os.keys_free && !key) {
        os.keys_free = false;
        f98_hal_capture_keys(true);
    }
    if (key) {
        if (down == ((os.held & bit) != 0))
            return true; /* nothing new */
        os.held ^= bit;
    } else if (!down) {
        return true;
    }
    if (os.toast && down) {
        os.toast = 0;
        f98_ui_toast_dirty();
    }
    stop_wipe();
    if (os.screen == F98_SCR_PLAY) {
        if (!f98_play_event(in, down)) {
            keep_best();
            go(F98_SCR_GAMES, true);
        } else if (!f98_play_active()) {
            keep_best(); /* a hard drop may have ended the game */
        }
        return true;
    }
    if (!down) {
        if (os.repeat_key == in)
            os.repeat_ms = 0;
        return true;
    }
    os.repeat_ms = 0;
    if (in == F98_IN_UP || in == F98_IN_DOWN ||
        ((in == F98_IN_LEFT || in == F98_IN_RIGHT) && is_slider())) {
        os.repeat_key = (uint8_t)in;
        os.repeat_ms = 400;
    }
    press(in);
    return true;
}

/* ---- Time --------------------------------------------------------------------------------- */

static void read_keyboard(void)
{
    f98_status_t st;
    memset(&st, 0, sizeof st);
    f98_hal_status(&st);
    if (os.screen == F98_SCR_HOME && !os.picture)
        track_status(&os.st, &st);
    os.st = st;

    for (int i = 0; i < F98_SET_COUNT; i++) {
        if (i == F98_SET_PONG_LEVEL || (os.screen == F98_SCR_EDIT && i == os.edit))
            continue;
        uint8_t v = f98_hal_get((f98_setting_t)i, os.set[i]);
        if (v == os.set[i] || v >= f98_value_count((f98_setting_t)i))
            continue;
        os.set[i] = v;
        touch();
        if (i == F98_SET_THEME)
            f98_th = &f98_themes[v];
        if (i == F98_SET_SLOT && os.screen == F98_SCR_HOME)
            go(F98_SCR_HOME, true);
        else if (os.screen != F98_SCR_PLAY || i == F98_SET_THEME)
            f98_gfx_dirty_all();
    }
}

static void animate(void)
{
    os.phase = (uint16_t)(os.phase + 3 + os.set[F98_SET_SPEED] * 4);
    if (os.set[F98_SET_EFFECT] == 0)
        return;
    if (os.screen == F98_SCR_HOME)
        f98_gfx_dirty(STRIP_X, STRIP_Y, STRIP_W, STRIP_H);
    else if (os.screen == F98_SCR_EDIT && is_lighting(os.edit))
        preview_dirty();
}

void f98_os_tick(void)
{
    uint32_t now = f98_hal_millis(), passed = now - os.tick_at;
    uint16_t ms = (uint16_t)(passed > 1000 ? 1000 : passed);
    os.now = os.tick_at = now;

    if (os.wipe) {
        wipe_tick();
    } else {
        if (now - os.status_at >= STATUS_MS) {
            os.status_at = now;
            read_keyboard();
        }
        if (now - os.anim_at >= ANIM_MS && !os.picture) {
            os.anim_at = now;
            animate();
        }
        if (os.repeat_ms && os.screen != F98_SCR_PLAY) {
            os.repeat_ms = (int16_t)(os.repeat_ms - ms);
            if (os.repeat_ms <= 0) {
                os.repeat_ms = 90;
                press((f98_input_t)os.repeat_key);
            }
        }
        if (os.toast && now - os.toast_at >= TOAST_MS) {
            os.toast = 0;
            f98_ui_toast_dirty();
        }
        if (os.screen == F98_SCR_PLAY) {
            bool active = f98_play_active();
            f98_play_tick(ms);
            if (active && !f98_play_active())
                keep_best();
            /* A forgotten game must not keep Space and Enter from the computer. */
            if (!f98_play_active() && !os.keys_free && now - os.input_at >= IDLE_MS) {
                os.keys_free = true;
                os.held = 0;
                f98_hal_capture_keys(false);
                os.toast = "Use the knob";
                os.toast_at = now;
                f98_ui_toast_dirty();
            }
        } else if (os.screen != F98_SCR_HOME && now - os.input_at >= IDLE_MS) {
            if (os.screen == F98_SCR_EDIT)
                go_back();
            go(F98_SCR_HOME, true);
        }
        if (os.changed && now - os.changed_at >= SAVE_MS)
            save_now();
    }
    if (os.picture) {
        os.wipe = 0;
        f98_gfx_dirty_none(); /* the port is drawing */
    } else {
        int top = f98_play_pairs();
        if (top && os.screen == F98_SCR_PLAY && !os.wipe && !os.toast)
            f98_gfx_flush_pairs(paint, top);
        else
            f98_gfx_flush(paint);
    }
}

void f98_os_init(void)
{
    uint8_t d[F98_SAVE_SIZE];
    memset(&os, 0, sizeof os);
    load_defaults();
    if (f98_hal_load(d, sizeof d))
        f98_os_unpack(d, os.set, &os.best);
    os.now = os.tick_at = os.status_at = os.anim_at = os.input_at = f98_hal_millis();
    for (int i = 0; i < F98_SET_COUNT; i++)
        apply((f98_setting_t)i, os.set[i]);
    f98_hal_status(&os.st);
    go(F98_SCR_HOME, true);
    stop_wipe();
}

bool f98_os_busy(void) { return !os.picture && f98_gfx_is_dirty(); }
bool f98_os_is_open(void) { return os.screen != F98_SCR_HOME; }
uint8_t f98_os_setting(f98_setting_t key) { return os.set[key]; }

int f98_os_screen(void) { return os.screen; }

#ifdef F98_TEST
int f98_os_selected(void) { return os.sel[os.screen]; }
bool f98_os_moving(void) { return os.wipe != 0; }
void f98_os_repaint(void)
{
    f98_gfx_dirty_all();
    while (f98_gfx_is_dirty())
        f98_gfx_flush(paint);
}
#endif
