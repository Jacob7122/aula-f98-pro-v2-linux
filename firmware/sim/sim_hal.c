/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "sim_hal.h"
#include "../slots/sim_slots.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

sim_t sim;

void sim_reset(void)
{
    memset(&sim, 0, sizeof sim);
    sim.entropy = 12345;
    sim.status = (f98_status_t){.year = 2026, .month = 12, .day = 31, .weekday = 4,
                                .hour = 21, .minute = 48, .second = 6, .time_valid = true,
                                .battery = 86, .conn = F98_CONN_24G, .locks = F98_LOCK_NUM};
}

/* ---- What F98 OS asks for ---- */

void f98_hal_push(int16_t x, int16_t y, int16_t w, int16_t h, const uint16_t *px)
{
    if (x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > F98_W || y + h > F98_H || sim.slot) {
        sim.faults++;
        return;
    }
    for (int r = 0; r < h; r++)
        memcpy(&sim.fb[(y + r) * F98_W + x], px + r * w, (size_t)w * 2);
    sim.pixels += (unsigned long)w * (unsigned long)h;
    sim.pushes++;
}

uint32_t f98_hal_millis(void) { return sim.ms; }
uint32_t f98_hal_entropy(void) { return sim.entropy = sim.entropy * 1103515245u + 12345u; }
void f98_hal_status(f98_status_t *st) { *st = sim.status; }
void f98_hal_set(f98_setting_t key, uint8_t value) { sim.set[key] = value; }
uint8_t f98_hal_get(f98_setting_t key, uint8_t current)
{
    (void)current;
    if (key == F98_SET_SLOT && sim_slots_on())
        return sim_slots_get(&sim.set[key]);
    return sim.set[key];
}
void f98_hal_capture_keys(bool on) { sim.capture = on; }
uint8_t f98_hal_slot_count(void) { return sim_slots_on() ? 8 : SIM_SLOTS; }

bool f98_hal_slot_start(uint8_t slot)
{
    if (sim_slots_on() ? !sim_slots_start(slot) : slot < 1 || slot >= SIM_SLOTS)
        return false;
    sim.slot = slot;
    sim_draw_slot();
    return true;
}
void f98_hal_slot_stop(void)
{
    sim.slot = 0;
    if (sim_slots_on())
        sim_slots_stop();
}

bool f98_hal_load(uint8_t *data, size_t size)
{
    if (!sim.has_save || size != sizeof sim.save)
        return false;
    memcpy(data, sim.save, size);
    return true;
}
void f98_hal_save(const uint8_t *data, size_t size)
{
    if (size != sizeof sim.save) {
        sim.faults++;
        return;
    }
    memcpy(sim.save, data, size);
    sim.has_save = true;
    sim.saves++;
}
void f98_hal_factory_reset(void) { sim.resets++; }

/* ---- Helpers ---- */

void sim_draw_slot(void)
{
    int t = (int)(sim.ms / 40);
    if (sim_slots_on()) {
        sim_slots_play();
        return;
    }
    for (int y = 0; y < F98_H; y++) {
        for (int x = 0; x < F98_W; x++) {
            int dx = x - F98_W / 2, dy = y - F98_H / 2;
            int v = sim.slot == 1 ? ((dx * dx + dy * dy) / 40 - t * 3) : ((x * 2 ^ y * 2) + t * 2);
            int r = (v * 2) & 255, g = (v * 3 + 80) & 255, b = (255 - v) & 255;
            sim.fb[y * F98_W + x] = (uint16_t)((r >> 4) << 11 | (g >> 3) << 5 | b >> 3);
        }
    }
}

void sim_tick(uint32_t ms)
{
    sim.ms += ms;
    do
        f98_os_tick();
    while (f98_os_busy());
    if (sim.slot)
        sim_draw_slot();
}

void sim_tap(f98_input_t in)
{
    f98_os_event(in, true);
    if (in >= F98_IN_UP)
        f98_os_event(in, false);
}

/* A small PNG writer; the image data is stored without compression. */
static uint32_t crc_of(uint32_t c, const uint8_t *p, size_t n)
{
    while (n--) {
        c ^= *p++;
        for (int k = 0; k < 8; k++)
            c = c & 1 ? 0xEDB88320u ^ (c >> 1) : c >> 1;
    }
    return c;
}

static void be32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24);
    p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);
    p[3] = (uint8_t)v;
}

static void chunk(FILE *f, const char *type, const uint8_t *data, size_t n)
{
    uint8_t b[4];
    be32(b, (uint32_t)n);
    fwrite(b, 1, 4, f);
    fwrite(type, 1, 4, f);
    fwrite(data, 1, n, f);
    uint32_t c = crc_of(0xFFFFFFFFu, (const uint8_t *)type, 4);
    be32(b, ~crc_of(c, data, n));
    fwrite(b, 1, 4, f);
}

bool sim_write_png(const char *path, const uint16_t *px, int w, int h, int scale)
{
    size_t W = (size_t)(w * scale), H = (size_t)(h * scale), row = W * 3 + 1, raw = row * H;
    size_t blocks = raw / 65535 + 1, at = 0;
    uint8_t *img = malloc(raw), *z = malloc(raw + blocks * 5 + 6);
    FILE *f = img && z ? fopen(path, "wb") : NULL;
    if (!f) {
        free(img);
        free(z);
        return false;
    }
    for (size_t y = 0; y < H; y++) {
        uint8_t *p = img + y * row;
        *p++ = 0;
        for (size_t x = 0; x < W; x++) {
            unsigned c = px[y / (size_t)scale * (size_t)w + x / (size_t)scale];
            unsigned r = c >> 11, g = (c >> 5) & 63, b = c & 31;
            *p++ = (uint8_t)(r << 3 | r >> 2);
            *p++ = (uint8_t)(g << 2 | g >> 4);
            *p++ = (uint8_t)(b << 3 | b >> 2);
        }
    }
    z[at++] = 0x78;
    z[at++] = 0x01;
    uint32_t a = 1, b = 0;
    for (size_t i = 0; i < raw; i++) {
        a = (a + img[i]) % 65521;
        b = (b + a) % 65521;
    }
    for (size_t i = 0; i < raw;) {
        size_t n = raw - i > 65535 ? 65535 : raw - i;
        z[at++] = i + n == raw;
        z[at++] = (uint8_t)n;
        z[at++] = (uint8_t)(n >> 8);
        z[at++] = (uint8_t)~n;
        z[at++] = (uint8_t)(~n >> 8);
        memcpy(z + at, img + i, n);
        at += n;
        i += n;
    }
    be32(z + at, b << 16 | a);
    at += 4;
    uint8_t head[13] = {0};
    be32(head, (uint32_t)W);
    be32(head + 4, (uint32_t)H);
    head[8] = 8;
    head[9] = 2;
    fwrite("\x89PNG\r\n\x1a\n", 1, 8, f);
    chunk(f, "IHDR", head, 13);
    chunk(f, "IDAT", z, at);
    chunk(f, "IEND", head, 0);
    free(img);
    free(z);
    return fclose(f) == 0;
}
