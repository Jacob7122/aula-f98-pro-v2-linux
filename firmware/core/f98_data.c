/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "f98_data.h"

#include "f98_gfx.h"
#include "f98_icons.h"
#include "f98_theme.h"

/* ==========================================================================
 * PROVISIONAL: names, order, ids and capabilities of the stock effects, from
 * published notes on related AULA keyboards. Nothing here has been checked on
 * an F98 Pro V2. Which of the two direction values means which way is a guess.
 * Edit this table only; the menu, the limits and the tests follow it.
 * ======================================================================== */
#define BS (F98_FX_BRIGHT | F98_FX_SPEED)
#define BSC (BS | F98_FX_COLOR)
const f98_effect_t f98_effects[] = {
    {"Off", 0, 0, F98_PV_OFF},
    {"Static", 1, F98_FX_BRIGHT | F98_FX_COLOR, F98_PV_SOLID},
    {"Single On", 2, BSC, F98_PV_TOUCH},
    {"Single Off", 3, BSC, F98_PV_TOUCH_OFF},
    {"Glittering", 4, BSC, F98_PV_TWINKLE},
    {"Falling", 5, BSC, F98_PV_FALL},
    {"Colourful", 6, BS, F98_PV_PATCHES},
    {"Breath", 7, BSC, F98_PV_BREATHE},
    {"Spectrum", 8, BS, F98_PV_CYCLE},
    {"Outward", 9, BSC, F98_PV_SPLIT},
    {"Scrolling", 10, BSC | F98_FX_DIR_UD, F98_PV_WAVE},
    {"Rolling", 11, BSC | F98_FX_DIR_LR, F98_PV_WAVE},
    {"Rotating", 12, BSC, F98_PV_WAVE},
    {"Explode", 13, BSC, F98_PV_RIPPLE},
    {"Launch", 14, BSC, F98_PV_SPLIT},
    {"Ripples", 15, BSC, F98_PV_RIPPLE},
    {"Flowing", 16, BSC, F98_PV_SNAKE},
    {"Pulsating", 17, BSC, F98_PV_BREATHE},
    {"Tilt", 18, BSC, F98_PV_WAVE},
    {"Shuttle", 19, BSC | F98_FX_DIR_LR, F98_PV_SHUTTLE},
};
const uint8_t f98_effect_count = sizeof f98_effects / sizeof f98_effects[0];

/* PROVISIONAL: the stock firmware takes any RGB value plus a rainbow flag, so
 * these are our choices; the stock on-screen list is not known yet. */
const f98_color_t f98_colors[] = {
    {"Rainbow", 0, 0, 0, true},
    {"Red", 255, 0, 0, false},
    {"Orange", 255, 90, 0, false},
    {"Yellow", 255, 200, 0, false},
    {"Green", 0, 255, 0, false},
    {"Cyan", 0, 255, 220, false},
    {"Blue", 0, 60, 255, false},
    {"Purple", 150, 0, 255, false},
    {"Pink", 255, 40, 140, false},
    {"White", 255, 255, 255, false},
};
const uint8_t f98_color_count = sizeof f98_colors / sizeof f98_colors[0];

/* Brightness, speed (0-5) and sleep times are PROVISIONAL too. */
const f98_setting_info_t f98_settings[F98_SET_COUNT] = {
    [F98_SET_EFFECT] = {"Effect", F98_ICON_EFFECT, 0, 10, false},
    [F98_SET_BRIGHTNESS] = {"Brightness", F98_ICON_SUN, 6, 4, true},
    [F98_SET_SPEED] = {"Speed", F98_ICON_SPEED, 6, 3, true},
    [F98_SET_COLOR] = {"Colour", F98_ICON_DROP, 0, 0, false},
    [F98_SET_DIRECTION] = {"Direction", F98_ICON_ARROWS, 2, 0, false},
    [F98_SET_SLEEP] = {"Sleep", F98_ICON_MOON, 4, 2, false},
    [F98_SET_OS_MODE] = {"System", F98_ICON_WINDOW, 2, 0, false},
    [F98_SET_SLOT] = {"Picture", F98_ICON_PICTURE, 0, 0, false},
    [F98_SET_THEME] = {"Theme", F98_ICON_THEME, 0, 0, false},
    [F98_SET_SCREEN] = {"Screen", F98_ICON_SCREEN, 5, 3, true},
    [F98_SET_CLOCK] = {"Clock", F98_ICON_CLOCK, 2, 0, false},
    [F98_SET_PONG_LEVEL] = {"Pong", F98_ICON_PADDLE, F98_PONG_MODES, 0, false},
};

static const char *const sleep_names[] = {"Never", "1 min", "5 min", "30 min"};

uint8_t f98_value_count(f98_setting_t key)
{
    switch (key) {
    case F98_SET_EFFECT: return f98_effect_count;
    case F98_SET_COLOR: return f98_color_count;
    case F98_SET_THEME: return f98_theme_count;
    case F98_SET_SLOT: {
        uint8_t n = f98_hal_slot_count();
        return (uint8_t)((n > 8 ? 8 : n) + 1);
    }
    default: return f98_settings[key].count;
    }
}

bool f98_effect_uses(uint8_t effect, f98_setting_t key)
{
    uint8_t f = f98_effects[effect].flags;
    switch (key) {
    case F98_SET_BRIGHTNESS: return f & F98_FX_BRIGHT;
    case F98_SET_SPEED: return f & F98_FX_SPEED;
    case F98_SET_COLOR: return f & F98_FX_COLOR;
    case F98_SET_DIRECTION: return f & (F98_FX_DIR_LR | F98_FX_DIR_UD);
    default: return true;
    }
}

const char *f98_value_name(f98_setting_t key, uint8_t value, uint8_t effect, char *buf)
{
    switch (key) {
    case F98_SET_EFFECT: return f98_effects[value].name;
    case F98_SET_COLOR: return f98_colors[value].name;
    case F98_SET_THEME: return f98_themes[value].name;
    case F98_SET_SLEEP: return sleep_names[value];
    case F98_SET_OS_MODE: return value ? "Mac" : "Windows";
    case F98_SET_CLOCK: return value ? "12 hour" : "24 hour";
    case F98_SET_DIRECTION:
        if (f98_effects[effect].flags & F98_FX_DIR_UD)
            return value ? "Up" : "Down";
        return value ? "Left" : "Right";
    case F98_SET_SLOT:
        if (!value)
            return "Off";
        buf[0] = 'S';
        buf[1] = 'l';
        buf[2] = 'o';
        buf[3] = 't';
        buf[4] = ' ';
        f98_utoa(value, buf + 5);
        return buf;
    case F98_SET_SCREEN: /* never fully off, so shown from 1 */
        f98_utoa((uint32_t)value + 1, buf);
        return buf;
    default:
        f98_utoa(value, buf);
        return buf;
    }
}

/* ---- Calendar ------------------------------------------------------------ */

int f98_month_days(int year, int month)
{
    if (month == 2)
        return (year & 3) || (year % 25 == 0 && (year & 15)) ? 28 : 29;
    return 30 + ((month ^ month >> 3) & 1); /* long: odd up to July, then even */
}

int f98_month_start(int weekday, int day) { return (int)((unsigned)(weekday + 7 * 37 + 1 - day) % 7); }

/* ---- Preview strip ------------------------------------------------------- */

static uint16_t hue(uint8_t h)
{
    int s = h * 6, x = s & 255;
    switch (s >> 8) {
    case 0: return F98_RGB(255, x, 0);
    case 1: return F98_RGB(255 - x, 255, 0);
    case 2: return F98_RGB(0, 255, x);
    case 3: return F98_RGB(0, 255 - x, 255);
    case 4: return F98_RGB(x, 0, 255);
    default: return F98_RGB(255, 0, 255 - x);
    }
}

uint16_t f98_color_rgb(uint8_t color, uint8_t t)
{
    const f98_color_t *c = &f98_colors[color];
    return c->rainbow ? hue(t) : F98_RGB(c->r, c->g, c->b);
}

static int tri(int t) /* 0..255..0 over 256 steps */
{
    t &= 255;
    return t < 128 ? t * 2 : (255 - t) * 2;
}

static uint8_t hash8(unsigned v)
{
    v = (v ^ (v >> 7)) * 0x9E3Du + 0x3F1u;
    v ^= v >> 5;
    v = (v * 0x6255u) & 0xFFFFu;
    return (uint8_t)(v >> 7);
}

uint16_t f98_preview_cell(const uint8_t *set, int i, int n, uint16_t t)
{
    const f98_effect_t *fx = &f98_effects[set[F98_SET_EFFECT]];
    bool back = set[F98_SET_DIRECTION] && (fx->flags & (F98_FX_DIR_LR | F98_FX_DIR_UD));
    int pos = i * 256 / n;                        /* place along the strip */
    int mid = (pos > 128 ? pos - 128 : 128 - pos); /* distance from the middle */
    int h = pos, v = 255;

    if (back)
        pos = 255 - pos;
    switch (fx->preview) {
    case F98_PV_OFF: v = 0; break;
    case F98_PV_SOLID: break;
    case F98_PV_BREATHE:
        v = tri(t);
        h = (t >> 8) * 50;
        break;
    case F98_PV_CYCLE: h = t >> 1; break;
    case F98_PV_PATCHES: h = hash8((unsigned)i * 37u + (unsigned)(t >> 7)); break;
    case F98_PV_WAVE:
        h = pos - t;
        v = f98_colors[set[F98_SET_COLOR]].rainbow ? 255 : tri(2 * pos - t);
        break;
    case F98_PV_SPLIT:
        h = mid * 2 - t;
        v = tri(mid * 2 - t);
        break;
    case F98_PV_RIPPLE: {
        int r = (t & 255) - mid * 3 / 2;
        v = r < 0 || r > 90 ? 0 : 255 - r * 28 / 10;
        h = (t >> 8) * 60;
        break;
    }
    case F98_PV_TWINKLE: {
        unsigned p = t + hash8((unsigned)i) * 3u;
        v = tri((int)p) * (hash8((unsigned)i + (p >> 8) * 17u) > 90 ? 1 : 0);
        h = hash8((unsigned)i + (p >> 8) * 31u);
        break;
    }
    case F98_PV_TOUCH:
    case F98_PV_TOUCH_OFF: {
        int hit = hash8((unsigned)(t >> 8) * 13u) * n / 256;
        v = hit == i ? 255 - (t & 255) : 0;
        if (fx->preview == F98_PV_TOUCH_OFF)
            v = 255 - v;
        break;
    }
    case F98_PV_FALL: v = 255 - ((t + hash8((unsigned)i * 5u)) & 255); break;
    case F98_PV_SNAKE: v = 255 - ((t - pos) & 255); break;
    case F98_PV_SHUTTLE: {
        int d = tri(t >> 1) - pos;
        d = d < 0 ? -d : d;
        v = d > 60 ? 0 : 255 - d * 4;
        break;
    }
    }
    if (fx->flags & F98_FX_COLOR)
        h = f98_color_rgb(set[F98_SET_COLOR], (uint8_t)h);
    else
        h = hue((uint8_t)h);
    v = v * set[F98_SET_BRIGHTNESS] / (f98_settings[F98_SET_BRIGHTNESS].count - 1);
    return f98_mix(0, (uint16_t)h, v);
}
