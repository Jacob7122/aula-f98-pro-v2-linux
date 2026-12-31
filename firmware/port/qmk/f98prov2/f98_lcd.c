/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Screen: a MIPI DCS controller (ST7789 family) on SPI unit 0, write only.
 * SPI settings follow the AK820 Pro port, Copyright 2026 Fernando Birra,
 * GPL-2.0-or-later. */
#include "f98prov2.h"

void f98_lcd_light(bool on) { gpio_write_pin(F98_LCD_LIGHT, on ? F98_LCD_LIGHT_ON : !F98_LCD_LIGHT_ON); }

#if F98_HAS_SCREEN

#include "hal.h"

static const SPIConfig spi_config = {
    .ctrl0 = SPI_DATA_LENGTH(8),
    .ctrl1 = SPI_MLSB_MSB | SPI_CPOL_LOW | SPI_CPHA_FALLING,
    .clkdiv = F98_LCD_CLKDIV,
};

#define SETTLE_MS 120 /* the controller needs this after leaving and before entering sleep */

static uint8_t buffer[512];
static bool want_on = true, awake, shown; /* wished for; out of sleep; display on */
static uint32_t changed_at;               /* last time it entered or left sleep */

static void command(uint8_t cmd, const uint8_t *data, size_t n)
{
    gpio_write_pin_low(F98_LCD_CS);
    gpio_write_pin_low(F98_LCD_DC);
    spiSend(&F98_LCD_SPI_DRIVER, 1, &cmd);
    gpio_write_pin_high(F98_LCD_DC);
    if (n)
        spiSend(&F98_LCD_SPI_DRIVER, n, data);
    gpio_write_pin_high(F98_LCD_CS);
}

static void command1(uint8_t cmd, uint8_t value) { command(cmd, &value, 1); }

/* px == NULL fills with black. */
static void draw(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    if (w <= 0 || h <= 0 || x < 0 || y < 0 || x + w > F98_W || y + h > F98_H)
        return;
    uint16_t x0 = x + F98_LCD_X0, x1 = x0 + w - 1, y0 = y + F98_LCD_Y0, y1 = y0 + h - 1;
    command(0x2A, (const uint8_t[]){x0 >> 8, x0, x1 >> 8, x1}, 4);
    command(0x2B, (const uint8_t[]){y0 >> 8, y0, y1 >> 8, y1}, 4);
    command(0x2C, NULL, 0);

    uint32_t left = (uint32_t)w * h;
    gpio_write_pin_low(F98_LCD_CS); /* D/C is still at "data" */
    while (left) {
        uint32_t n = MIN(left, sizeof buffer / 2);
        for (uint32_t i = 0; i < n; i++) {
            uint16_t c = px ? *px++ : 0;
            buffer[2 * i] = c >> 8;
            buffer[2 * i + 1] = c;
        }
        spiSend(&F98_LCD_SPI_DRIVER, 2 * n, buffer);
        left -= n;
    }
    gpio_write_pin_high(F98_LCD_CS);
}

void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px) { draw(x, y, w, h, px); }

void f98_lcd_init(void)
{
    gpio_write_pin_high(F98_LCD_DC);
    gpio_set_pin_output(F98_LCD_DC);
    gpio_write_pin_high(F98_LCD_RESET);
    gpio_set_pin_output(F98_LCD_RESET);
    spiStart(&F98_LCD_SPI_DRIVER, &spi_config);

    gpio_write_pin_low(F98_LCD_RESET);
    wait_ms(20);
    gpio_write_pin_high(F98_LCD_RESET);
    wait_ms(120);
#ifdef F98_LCD_EXTRA_INIT
    /* command, delay in ms, number of data bytes, data... */
    static const uint8_t extra[] = {F98_LCD_EXTRA_INIT};
    for (size_t i = 0; i + 3 <= sizeof extra; i += 3 + extra[i + 2]) {
        command(extra[i], &extra[i + 3], extra[i + 2]);
        wait_ms(extra[i + 1]);
    }
#endif
    command(0x11, NULL, 0); /* leave sleep */
    wait_ms(120);
    command1(0x3A, 0x55); /* 16 bits per pixel */
    command1(0x36, F98_LCD_MADCTL);
    command(F98_LCD_INVERT ? 0x21 : 0x20, NULL, 0);
    command(0x13, NULL, 0); /* normal mode */
    draw(0, 0, F98_W, F98_H, NULL);
    command(0x29, NULL, 0); /* display on; the backlight follows after the first picture */
    changed_at = timer_read32();
    awake = shown = true;
}

void f98_lcd_sleep(bool sleep)
{
    want_on = !sleep;
    if (sleep && shown) {
        f98_lcd_light(false);
        command(0x28, NULL, 0);
        shown = false;
    }
}

bool f98_lcd_task(void)
{
    if ((want_on == shown && want_on == awake) || timer_elapsed32(changed_at) < SETTLE_MS)
        return shown;
    if (want_on != awake) {
        command(want_on ? 0x11 : 0x10, NULL, 0);
        awake = want_on;
        changed_at = timer_read32();
    } else if (want_on) {
        command(0x29, NULL, 0);
        f98_lcd_light(true); /* over the old picture, which the controller has kept */
        shown = true;
    }
    return shown;
}

#else

void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px) {}
void f98_lcd_init(void) {}
void f98_lcd_sleep(bool sleep) {}
bool f98_lcd_task(void) { return false; }

#endif
