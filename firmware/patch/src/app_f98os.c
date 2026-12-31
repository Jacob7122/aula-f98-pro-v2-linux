/* SPDX-License-Identifier: GPL-2.0-or-later */
/* F98 OS on top of the stock firmware: what f98_hal.h asks for. */
#include "f98_gfx.h"
#include "f98_os.h"
#include "f98_ui.h"
#include "patch.h"
#include "settings.h"
#include "stock.h"
#include <string.h>

#define TICK_MS 10
#define CLOCK_MS 500
#define HINT_MS 1500
#define CLOCK_CHIP 0xA2 /* PCF8563 */

static uint32_t tick_at, clock_at, hint_at;
static const char *hint; /* shown over the clock, so that the knob never seems dead */
static struct { uint8_t sec, min, hour, day, month, year; bool ok; } t;

static uint8_t bcd(uint8_t v, uint8_t mask)
{
    v &= mask;
    return (uint8_t)((v >> 4) * 10 + (v & 15));
}

/* Straight from the clock chip; the stock firmware's own copy stands still
 * while its home page is paused. */
static void read_clock(void)
{
    uint8_t d[7];
    for (int i = 0; i < 7; i++)
        ST_I2C[i] = 0xFF; /* so that no answer is not taken for a time */
    st_i2c_read(CLOCK_CHIP, 2, 7);
    for (int i = 0; i < 7; i++)
        d[i] = ST_I2C[i];
    t.sec = bcd(d[0], 0x7F);
    t.min = bcd(d[1], 0x7F);
    t.hour = bcd(d[2], 0x3F);
    t.day = bcd(d[3], 0x3F);
    t.month = bcd(d[5], 0x1F);
    t.year = bcd(d[6], 0xFF);
    t.ok = !(d[0] & 0x80) && t.sec < 60 && t.min < 60 && t.hour < 24 && t.day >= 1 && t.day <= 31 &&
           t.month >= 1 && t.month <= 12 && t.year < 100;
}

/* 0 = Sunday. The stock firmware does not set the chip's own weekday. */
static uint8_t weekday(int y, int m, int d)
{
    static const uint8_t k[12] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};
    y -= m < 3;
    return (uint8_t)((y + y / 4 - y / 100 + y / 400 + k[m - 1] + d) % 7);
}

void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    if (hint && f98_os_screen() == F98_SCR_HOME)
        f98_ui_toast(hint); /* into the strip that px points to */
    lcd_strip(x, y, w, h, px, false);
}

static void show_hint(const char *text)
{
    hint = text;
    hint_at = patch_millis();
    f98_ui_toast_dirty();
}

uint32_t f98_hal_millis(void) { return patch_millis(); }
uint32_t f98_hal_entropy(void) { return SYSTICK_VAL ^ (patch_millis() << 12); }

void f98_hal_status(f98_status_t *st)
{
    st->time_valid = t.ok;
    if (t.ok) {
        st->year = (uint16_t)(2000 + t.year);
        st->month = t.month;
        st->day = t.day;
        st->weekday = weekday(st->year, t.month, t.day);
        st->hour = t.hour;
        st->minute = t.min;
        st->second = t.sec;
    }
    uint32_t b = ST_BATTERY;
    st->battery = b <= 100 ? (uint8_t)b : F98_BATTERY_UNKNOWN;
    st->charging = ST_CABLE != 0;
    uint8_t slot = ST_BT;
    st->conn = ST_CONN == 0 ? F98_CONN_USB : ST_CONN == 2 ? F98_CONN_24G : slot == 1 ? F98_CONN_BT1 :
               slot == 2 ? F98_CONN_BT2 : F98_CONN_BT3;
    uint8_t l = ST_LOCKS;
    st->locks = (uint8_t)((l & 2 ? F98_LOCK_CAPS : 0) | (l & 1 ? F98_LOCK_NUM : 0) | (l & 8 ? F98_LOCK_WIN : 0));
}

void f98_hal_set(f98_setting_t key, uint8_t value) { settings_set(key, value); }
uint8_t f98_hal_get(f98_setting_t key, uint8_t current) { return settings_get(key, current); }
void f98_hal_factory_reset(void) { settings_reset(); }

/* Games never take keys from the computer here. */
void f98_hal_capture_keys(bool on) { (void)on; }

uint8_t f98_hal_slot_count(void) { return 0; }
bool f98_hal_slot_start(uint8_t slot) { (void)slot; return false; }
void f98_hal_slot_stop(void) {}

bool f98_hal_load(uint8_t *data, size_t size) { return settings_load(data, size); }
void f98_hal_save(const uint8_t *data, size_t size) { settings_save(data, size); }
bool app_waiting(void) { return settings_waiting(); }
void app_rest(void) { settings_step(false); }
/* Out of the menu first, as with the knob: a value only tried out goes back, the others are saved. */
void app_closing(void)
{
    for (int i = 0; i < 4 && f98_os_screen() != F98_SCR_HOME; i++)
        f98_os_event(F98_IN_KNOB_LONG, true);
}

void app_start(void)
{
    clock_at = tick_at = patch_millis();
    read_clock();
    settings_begin();
    f98_os_init();
    settings_ready();
    show_hint("Push knob: menu");
}

bool app_knob(int what)
{
    static const uint8_t in[] = {F98_IN_KNOB_LEFT, F98_IN_KNOB_RIGHT, F98_IN_KNOB_PRESS, F98_IN_KNOB_LONG};
    if (f98_os_screen() == F98_SCR_HOME) {
        if (what == KNOB_LEFT || what == KNOB_RIGHT) { /* goes to the computer */
            show_hint(what == KNOB_RIGHT ? "Volume up" : "Volume down");
            return false;
        }
        what = KNOB_LONG; /* a short push opens the menu too */
    }
    return f98_os_event((f98_input_t)in[what], true);
}

bool app_wants_out(void) { return false; }

bool app_step(void)
{
    if (settings_step(f98_os_screen() == F98_SCR_EDIT || f98_os_screen() == F98_SCR_PLAY))
        return true;
    uint32_t now = patch_millis();
    if (hint && now - hint_at >= HINT_MS) {
        hint = 0;
        f98_ui_toast_dirty();
    }
    if (now - clock_at >= CLOCK_MS) {
        clock_at = now;
        read_clock();
        return true;
    }
    if (now - tick_at < TICK_MS && !f98_os_busy())
        return false;
    tick_at = now;
    bool drew = f98_os_busy();
    f98_os_tick();
    return drew;
}
