/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Time of day: counted in software, kept over a power cut by a PCF8563 type
 * clock chip if the board has one. */
#include "f98prov2.h"

#define DAY 86400u

static uint32_t base_seconds; /* since 2000-01-01, at base_ms */
static uint32_t base_ms;
static bool valid;

static bool leap(uint16_t y) { return y % 4 == 0; } /* right from 2000 to 2099 */

static uint8_t month_days(uint16_t year, uint8_t month)
{
    static const uint8_t days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    return month == 2 && leap(year) ? 29 : days[month - 1];
}

/* ---- Clock chip ------------------------------------------------------------- */

#if F98_RTC == F98_RTC_PCF8563 && F98_HAS_SCREEN

#define ADDRESS 0x51
#define FIRST_REGISTER 0x02 /* seconds, minutes, hours, day, weekday, month, year */

/* SDA is either pulled low or let go. SCL is always driven: the AK820 Pro port
 * found that a released SCL reads low on this MCU, and the chip never holds it. */
static void line(pin_t pin, bool high)
{
    if (pin == F98_RTC_SCL) {
        gpio_write_pin(pin, high);
        gpio_set_pin_output(pin);
    } else if (high) {
        gpio_set_pin_input_high(pin);
    } else {
        gpio_write_pin_low(pin);
        gpio_set_pin_output(pin);
    }
    wait_us(5);
}

static void i2c_begin(void)
{
    line(F98_RTC_SDA, true);
    line(F98_RTC_SCL, true);
    line(F98_RTC_SDA, false);
    line(F98_RTC_SCL, false);
}

static void i2c_end(void)
{
    line(F98_RTC_SDA, false);
    line(F98_RTC_SCL, true);
    line(F98_RTC_SDA, true);
}

static bool i2c_bit(bool out)
{
    line(F98_RTC_SDA, out);
    line(F98_RTC_SCL, true);
    bool in = gpio_read_pin(F98_RTC_SDA);
    line(F98_RTC_SCL, false);
    return in;
}

/* Sends a byte; true if the chip acknowledged. */
static bool i2c_send(uint8_t byte)
{
    for (int i = 7; i >= 0; i--)
        i2c_bit(byte >> i & 1);
    return !i2c_bit(true);
}

static uint8_t i2c_receive(bool more)
{
    uint8_t byte = 0;
    for (int i = 0; i < 8; i++)
        byte = byte << 1 | i2c_bit(true);
    i2c_bit(!more);
    return byte;
}

static uint8_t from_bcd(uint8_t v) { return (v >> 4) * 10 + (v & 15); }
static uint8_t to_bcd(uint8_t v) { return v / 10 << 4 | v % 10; }

static bool chip_read(uint8_t r[7])
{
    i2c_begin();
    bool ok = i2c_send(ADDRESS << 1) && i2c_send(FIRST_REGISTER);
    if (ok) {
        i2c_begin();
        ok = i2c_send(ADDRESS << 1 | 1);
    }
    for (int i = 0; ok && i < 7; i++)
        r[i] = i2c_receive(i < 6);
    i2c_end();
    return ok && !(r[0] & 0x80); /* bit 7: the chip lost power, time is wrong */
}

static void chip_write(const uint8_t r[7])
{
    i2c_begin();
    bool ok = i2c_send(ADDRESS << 1) && i2c_send(FIRST_REGISTER);
    for (int i = 0; ok && i < 7; i++)
        ok = i2c_send(r[i]);
    i2c_end();
}

static void chip_store(const f98_status_t *t)
{
    chip_write((const uint8_t[7]){to_bcd(t->second), to_bcd(t->minute), to_bcd(t->hour), to_bcd(t->day), t->weekday,
                                  to_bcd(t->month), to_bcd(t->year - 2000)});
}

static bool count_from(uint16_t, uint8_t, uint8_t, uint8_t, uint8_t, uint8_t);

void f98_clock_init(void)
{
    uint8_t r[7];
    if (chip_read(r))
        valid = count_from(2000 + from_bcd(r[6]), from_bcd(r[5] & 0x1F), from_bcd(r[3] & 0x3F), from_bcd(r[2] & 0x3F),
                           from_bcd(r[1] & 0x7F), from_bcd(r[0] & 0x7F));
}

#else

static void chip_store(const f98_status_t *t) {}
void f98_clock_init(void) {}

#endif

/* ---- Counting ----------------------------------------------------------------- */

static bool count_from(uint16_t year, uint8_t month, uint8_t day, uint8_t hour, uint8_t minute, uint8_t second)
{
    if (year < 2000 || year > 2099 || month < 1 || month > 12 || day < 1 || day > month_days(year, month) ||
        hour > 23 || minute > 59 || second > 59)
        return false;
    uint32_t days = day - 1;
    for (uint16_t y = 2000; y < year; y++)
        days += leap(y) ? 366 : 365;
    for (uint8_t m = 1; m < month; m++)
        days += month_days(year, m);
    base_seconds = days * DAY + hour * 3600u + minute * 60u + second;
    base_ms = timer_read32();
    return true;
}

bool f98_clock_set(uint16_t year, uint8_t month, uint8_t day, uint8_t hour, uint8_t minute, uint8_t second)
{
    if (!count_from(year, month, day, hour, minute, second))
        return false;
    valid = true;
    f98_status_t t;
    f98_clock_get(&t);
    chip_store(&t);
    return true;
}

void f98_clock_get(f98_status_t *st)
{
    uint32_t passed = timer_elapsed32(base_ms) / 1000;
    base_ms += passed * 1000; /* so that the 49 day wrap of the timer does no harm */
    base_seconds += passed;

    uint32_t days = base_seconds / DAY, rest = base_seconds % DAY;
    uint16_t year = 2000;
    uint8_t month = 1;
    st->time_valid = valid;
    st->weekday = (days + 6) % 7; /* 2000-01-01 was a Saturday */
    for (uint16_t n; days >= (n = leap(year) ? 366 : 365); year++)
        days -= n;
    for (uint8_t n; days >= (n = month_days(year, month)); month++)
        days -= n;
    st->year = year;
    st->month = month;
    st->day = days + 1;
    st->hour = rest / 3600;
    st->minute = rest / 60 % 60;
    st->second = rest % 60;
}
