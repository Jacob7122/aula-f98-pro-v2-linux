/* SPDX-License-Identifier: GPL-2.0-or-later */
/* A pretend F98 Pro V2, just detailed enough to start its stock firmware and
 * run its main loop: a Cortex-M0 with interrupts, and the parts of the chip
 * that the firmware waits for. What it leaves out is listed in ../README.md.
 * It is a shared library driven by emu.py and contains no firmware. */
#include <setjmp.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define ROMSZ (256u * 1024)
#define EXTSZ (16u << 20)
#define PATCH_ROM 0x19400u
#define PATCH_RAM patch_ram
#define STOCK_RAM_MAX 0x2D90u
uint32_t patch_ram = 0x20002D90u; /* end of the stock firmware's RAM */
uint32_t first;                   /* 1: a first F98 Pro, with its knob on other pins */
enum { STOP_TIME, STOP_ROM, STOP_RESET, STOP_DEAD, STOP_BREAK, STOP_POWER };

/* ---- What the harness sees ---- */
uint8_t rom[ROMSZ], ram[32768], ext[EXTSZ];
uint32_t r[16];
uint64_t cycles;
char err[200];
uint8_t keys[18];     /* pressed keys: bit = row */
uint8_t knob = 3;     /* contacts: bit 0 = P3.5, bit 1 = P3.6 */
uint8_t cable = 1;    /* P1.17 */
uint8_t rtc[16], gauge[16];
uint32_t wdt_cycles = 0; /* 0: watchdog off */
int usb_attached = 1;
uint32_t break_pc = 1;

uint16_t lcd[135][240];
uint32_t lcd_pixels, lcd_other, backlight;
uint32_t resets, last_reset_kind; /* 1 = watchdog, 2 = asked for by software */
uint32_t passes, pass_max, pass_last, sp_low_stock, sp_low_patch;
uint32_t hook_max, hook_last, hook_busy_max; /* cycles between the hook's call and its return, with and without interrupts */
uint32_t foreign_reads, foreign_writes, foreign_pc; /* stock code touching patch RAM */
static uint8_t nothing[8];
uint32_t patch_lo_w = 0xffffffff, patch_hi_w, patch_stray; /* RAM written by the patch */
uint8_t stray_map[STOCK_RAM_MAX]; /* stock variables the patch wrote */
uint32_t lcd_stock; /* screen bytes sent by stock code on its own account */
uint32_t patch_per[64], patch_pern; /* peripheral registers written by the patch's own code */
uint32_t irq_depth_max, scans_done;
uint32_t spi_byte = 16; /* cycles for one byte to the screen */
uint32_t pass_extra; /* cycles that every main loop pass takes longer */
uint32_t rstst, rst_mode; /* reset flags; mode 0 as documented, 1 power-on is flagged after every reset, 2 reads 0, 3 cannot be cleared */
uint32_t ram_lost; /* 1: the RAM loses its content in every restart */
uint32_t erase_us = 5000;     /* time to erase a page */
uint32_t flash_ops;           /* erases and 8-byte programs so far */
uint32_t cut_at, cut_how;     /* power fails in this operation: 0 before it, 1 in the middle, 2 after it */
uint32_t overprogrammed;      /* 8 bytes programmed twice without an erase */
uint32_t flash_fail;          /* 1: programming has no effect and reports an error, own pages only */
static uint8_t fl_old[8];
static uint32_t fl_from;
static uint32_t own_page(uint32_t a) { return (a >= 0x3C000 && a < 0x3C400) || (a >= 0x3D000 && a < 0x3D400); }
static uint64_t stall_until;
static uint32_t noise;
uint32_t fetch_wait; /* extra cycles for every instruction, for a slow flash */
uint32_t ram_size = 32768, ram_mode; /* what lies above ram_size: 0 hard fault, 1 the lower RAM again, 2 nothing (reads 0) */
uint8_t touched[32768]; /* by code of the patch, anywhere: bit 0 read, 1 written */
uint32_t patch_rd[64], patch_rdn; /* peripheral registers read by the patch's own code */
uint32_t sp_patch_on_stock; /* lowest stock stack pointer while code of the patch ran */
#define EVN (1 << 20)
typedef struct { uint64_t t; uint32_t kind, a, b, c; } ev_t;
enum { EV_LCD = 1, EV_USBIN, EV_FLASH, EV_CTRL, EV_RESET, EV_BACKLIGHT };
ev_t ev[EVN];
uint32_t evn;
static jmp_buf jb;
static int stop_reason;

static void event(uint32_t k, uint32_t a, uint32_t b, uint32_t c)
{
    if (evn < EVN) ev[evn++] = (ev_t){cycles, k, a, b, c};
}
static _Noreturn void stop(int why, const char *f, ...)
{
    va_list a;
    int n = snprintf(err, sizeof err, "pc %05x lr %05x: ", r[15], r[14]);
    va_start(a, f);
    vsnprintf(err + n, sizeof err - (size_t)n, f, a);
    va_end(a);
    stop_reason = why;
    longjmp(jb, 1);
}

/* ---- State of the chip ---- */
static int N, Z, C, V, primask, depth;
static uint32_t prio_stack[8], exc_stack[8];
static uint32_t nvic_en, nvic_pend, ipr[8], shpr2, shpr3, st_ctrl, st_load, st_pend;
static uint64_t st_base; /* cycle at which the counter was last 0 */
static uint32_t per[1 << 18];
static uint32_t gpio_out[4], gpio_mode[4];
static uint64_t spi_busy[2], dma_end, wdt_base, tim_base, flash_end, usb_next, boot_at;
static uint32_t wdt_on, spi_rx[2], t3_ris;
static uint32_t usb_insts, usb_addr1, usb_addr2, fifo[256], fl_addr;
static uint64_t next_ev;

/* ---- Screen ---- */
static uint32_t lc_cmd, lc_n, lc_x0, lc_x1, lc_y0, lc_y1, lc_x, lc_y, lc_hi, lc_crc, lc_cnt;
static uint8_t lc_arg[4];
static void lcd_flush(void)
{
    if (lc_cnt) event(EV_LCD, lc_x0 << 16 | lc_y0, lc_x1 << 16 | lc_y1, lc_crc);
    lc_cnt = 0;
}
static void lcd_byte(uint32_t v)
{
    if (gpio_out[1] >> 8 & 1) return;
    if (r[13] <= PATCH_RAM) lcd_stock++;
    if (!(gpio_out[3] >> 14 & 1)) {
        lcd_flush();
        lc_cmd = v; lc_n = 0; lc_crc = 2166136261u;
        if (v == 0x2C) { lc_x = lc_x0; lc_y = lc_y0; }
        else if (v != 0x2A && v != 0x2B) { event(EV_LCD, v, 0, 0); lcd_other++; }
        return;
    }
    if (lc_cmd == 0x2A || lc_cmd == 0x2B) {
        if (lc_n < 4) lc_arg[lc_n++] = (uint8_t)v;
        if (lc_n == 4) {
            uint32_t a = lc_arg[0] << 8 | lc_arg[1], b = lc_arg[2] << 8 | lc_arg[3];
            if (lc_cmd == 0x2A) { lc_x0 = a; lc_x1 = b; } else { lc_y0 = a; lc_y1 = b; }
            lc_n++;
        }
    } else if (lc_cmd == 0x2C) {
        lc_crc = (lc_crc ^ v) * 16777619u; lc_cnt++;
        if (!(lc_n++ & 1)) { lc_hi = v; return; }
        uint32_t x = lc_x - 40, y = lc_y - 52;
        if (x < 240 && y < 135) lcd[y][x] = (uint16_t)(lc_hi << 8 | v);
        lcd_pixels++;
        if (++lc_x > lc_x1) { lc_x = lc_x0; if (++lc_y > lc_y1) lc_y = lc_y0; }
    }
}

/* ---- Picture chip: command 03h only ---- */
static uint32_t ex_n, ex_a;
static uint32_t ext_byte(uint32_t v)
{
    if (gpio_out[0] >> 13 & 1) return 0xff;
    uint32_t n = ex_n++;
    if (n == 0) { if (v != 3) event(EV_FLASH, 0xE0000000u | v, 0, 0); ex_a = v << 24; return 0xff; }
    if (n < 4) { ex_a = (ex_a & 0xff000000u) | (ex_a << 8 & 0xffff00) | v; return 0xff; }
    return (ex_a >> 24) == 3 ? ext[(ex_a++ & 0xffffff)] : 0;
}

/* ---- Clock chip and battery gauge on two bit-banged wires ---- */
static int i_scl = 1, i_sda = 1, i_pull, i_bit, i_state, i_first, i_ack; /* state: 0 idle, 1 address, 2 write, 3 read */
static uint32_t i_sh, i_reg, i_dev;
static uint8_t *i_mem(void) { return i_dev == 0x51 ? rtc : gauge; }
static void i2c(void)
{
    uint32_t m = gpio_mode[0], o = gpio_out[0];
    int scl = m >> 14 & 1 ? o >> 14 & 1 : 1, sda = m >> 15 & 1 ? o >> 15 & 1 : 1;
    if (scl && i_scl && sda != i_sda) {
        if (!sda) { i_state = 1; i_bit = 0; i_sh = 0; i_pull = 0; } else { i_state = 0; i_pull = 0; }
    } else if (scl && !i_scl) {
        if (i_state && i_bit < 8 && i_state != 3) i_sh = i_sh << 1 | (uint32_t)sda;
        if (i_state == 3 && i_bit == 8) i_ack = 1; /* the stock firmware sends stop when done */
        i_bit++;
    } else if (!scl && i_scl && i_state) {
        if (i_bit == 8) {
            i_pull = 0;
            if (i_state == 1) {
                i_dev = i_sh >> 1 & 127;
                i_ack = (i_dev == 0x51 || i_dev == 0x63);
                i_pull = i_ack;
            } else if (i_state == 2) {
                if (i_first) { i_reg = i_sh & 15; i_first = 0; } else { i_mem()[i_reg & 15] = (uint8_t)i_sh; i_reg++; }
                i_pull = 1;
            }
        } else if (i_bit >= 9) {
            i_bit = 0; i_pull = 0;
            if (i_state == 1) { i_state = !i_ack ? 0 : i_sh & 1 ? 3 : 2; i_first = 1; i_sh = 0; }
            else if (i_state == 2) i_sh = 0;
            if (i_state == 3) i_sh = i_mem()[i_reg++ & 15];
        }
        if (i_state == 3 && i_bit < 8) i_pull = !(i_sh >> (7 - i_bit) & 1);
    }
    i_scl = scl; i_sda = sda;
}

/* ---- Pins ---- */
static uint32_t gpio_read(int p)
{
    static const uint8_t col[18][2] = {{0,4},{0,5},{2,0},{2,1},{2,2},{2,3},{0,6},{0,7},{2,4},{2,5},{2,6},{2,7},{2,14},{2,8},{2,9},{0,0},{0,1},{0,2}};
    static const uint8_t row[6][2] = {{1,14},{1,15},{1,19},{3,19},{0,19},{0,18}};
    uint32_t v = (gpio_out[p] & gpio_mode[p]) | (~gpio_mode[p] & 0xfffff);
    for (int i = 0; i < 6; i++) {
        if (row[i][0] != p) continue;
        uint32_t on = 0;
        for (int c = 0; c < 18; c++)
            if (keys[c] >> i & 1) on |= gpio_mode[col[c][0]] & gpio_out[col[c][0]] & 1u << col[c][1];
        v &= ~(1u << row[i][1]);
        if (on) v |= 1u << row[i][1];
    }
    if (p == 0 && !(gpio_mode[0] >> 15 & 1) && i_pull) v &= ~(1u << 15);
    if (p == 1) v = (v & ~(1u << 17)) | (uint32_t)cable << 17;
    if (first) {
        if (p == 0) v = (v & ~(1u << 10)) | (uint32_t)(knob & 1) << 10;
        if (p == 1) v = (v & ~(1u << 2)) | (uint32_t)(knob >> 1 & 1) << 2;
    } else if (p == 3) v = (v & ~(3u << 5)) | (uint32_t)(knob & 3) << 5;
    return v;
}
static void gpio_set(int p, uint32_t v)
{
    uint32_t old = gpio_out[p];
    gpio_out[p] = v;
    if (p == 0) {
        if ((old ^ v) >> 13 & 1) ex_n = 0;
        if ((old ^ v) >> 16 & 1) { backlight = v >> 16 & 1; event(EV_BACKLIGHT, backlight, 0, 0); }
        if ((old ^ v) >> 14 & 3) i2c();
    }
}

/* ---- USB: control transfers from a list, and one poll per millisecond ---- */
#define REQN 64
static struct { uint8_t setup[8], data[64]; } req[REQN];
static uint32_t rq_r, rq_w, rq_state, rq_len, rq_got;
uint8_t rq_reply[4096];
uint32_t rq_done, rq_stalled, rq_reply_len;
void usb_request(const uint8_t *setup, const uint8_t *data)
{
    memcpy(req[rq_w % REQN].setup, setup, 8);
    if (data) memcpy(req[rq_w % REQN].data, data, 64);
    rq_w++;
}
#define EPCTL(n) per[(0x5C018u >> 2) + (n)]
#define EPOFS(n) per[(0x5C048u >> 2) + (n) - 1]
static void usb_tick(void)
{
    static const uint8_t setup[2][8] = {{0, 5, 5, 0, 0, 0, 0, 0}, {0, 9, 1, 0, 0, 0, 0, 0}};
    static uint32_t up;
    if (!(per[0x5C010 >> 2] >> 29 & 1)) { up = 0; return; }
    if (!usb_attached) return;
    if (up < 100) {
        up++;
        if (up == 20) { usb_insts |= 1u << 31; rq_state = 0; rq_r = rq_w; }
        if (up == 40) usb_request(setup[0], 0);
        if (up == 60) usb_request(setup[1], 0);
        if (up < 40) return;
    }
    uint32_t c = EPCTL(0), st = c >> 29 & 3;
    uint8_t *q = req[rq_r % REQN].setup;
    switch (rq_state) {
    case 0:
        if (rq_r == rq_w) break;
        memcpy(fifo, q, 8);
        rq_len = q[6] | q[7] << 8; rq_got = 0;
        EPCTL(0) = 1u << 31;
        usb_insts |= 1u << 23;
        rq_state = !rq_len ? 3 : q[0] >> 7 ? 2 : 1;
        break;
    case 1:
        if (st == 3) { rq_stalled++; rq_r++; rq_state = 0; }
        if (st != 1) break;
        memcpy(fifo, req[rq_r % REQN].data, 64);
        EPCTL(0) = 1u << 31 | 64;
        usb_insts |= 1u << 21; rq_got += 64;
        if (rq_got >= rq_len) rq_state = 3;
        break;
    case 2:
        if (st == 3) { rq_stalled++; rq_r++; rq_state = 0; }
        if (st != 1) break;
        for (uint32_t i = 0; i < (c & 127) && rq_got < sizeof rq_reply; i++) rq_reply[rq_got++] = ((uint8_t *)fifo)[i];
        EPCTL(0) = 1u << 31;
        usb_insts |= 1u << 22;
        if ((c & 127) < 64 || rq_got >= rq_len) { rq_reply_len = rq_got; rq_state = 4; }
        break;
    case 3:
        if (st == 3) { rq_stalled++; rq_r++; rq_state = 0; }
        if (st != 1) break;
        EPCTL(0) = 1u << 31;
        usb_insts |= 1u << 22; rq_done++; rq_r++; rq_state = 0;
        break;
    default:
        if (st != 1) break;
        EPCTL(0) = 1u << 31;
        usb_insts |= 1u << 21; rq_done++; rq_r++; rq_state = 0;
    }
    for (uint32_t n = 1; n <= 6; n++) {
        c = EPCTL(n);
        if (!(c >> 31) || (c >> 29 & 3) != 1 || n == 5) continue;
        uint32_t *f = &fifo[(EPOFS(n) & 0x3ff) >> 2], h = 2166136261u;
        for (uint32_t i = 0; i < (c & 127); i++) h = (h ^ ((uint8_t *)f)[i]) * 16777619u;
        event(EV_USBIN, n | (c & 127) << 8, f[0], (c & 127) <= 8 ? f[1] : h);
        EPCTL(n) = 1u << 31;
        usb_insts |= 1u << (7 + n);
    }
}

/* ---- Reset ---- */
static uint32_t rd(uint32_t a, uint32_t n);
static void chip_reset(uint32_t kind)
{
    memset(per, 0, sizeof per);
    memset(gpio_out, 0, sizeof gpio_out); memset(gpio_mode, 0, sizeof gpio_mode);
    memset(ipr, 0, sizeof ipr); memset(r, 0, sizeof r);
    nvic_en = nvic_pend = shpr2 = shpr3 = st_ctrl = st_load = st_pend = usb_insts = 0;
    primask = depth = 0; N = Z = C = V = 0;
    spi_busy[0] = spi_busy[1] = 0; dma_end = flash_end = 0; wdt_on = 0; t3_ris = 0;
    i_state = i_pull = 0; i_scl = i_sda = 1; i2c();
    rq_state = 0; rq_r = rq_w;
    if (kind == 0) rstst = 0x11; /* sticky; software flag set after power-on too, as read on a sibling board */
    else rstst |= kind == 1 ? 2 : 1;
    if (rst_mode == 1) rstst |= 0x10;
    if (kind && ram_lost) for (uint32_t i = 0; i < sizeof ram; i++) { noise = noise * 1103515245u + 12345u; ram[i] = (uint8_t)(noise >> 16); }
    stall_until = 0;
    usb_next = cycles + 48000;
    boot_at = cycles;
    last_reset_kind = kind;
    r[13] = rom[0] | rom[1] << 8 | rom[2] << 16 | (uint32_t)rom[3] << 24;
    r[15] = (rom[4] | rom[5] << 8 | rom[6] << 16 | (uint32_t)rom[7] << 24) & ~1u;
    sp_low_stock = patch_ram; sp_low_patch = 0x20008000;
    next_ev = 0;
}
void warm(uint32_t kind) { lcd_flush(); resets++; event(EV_RESET, kind, r[15], 0); chip_reset(kind); } /* 1 watchdog, 2 software */
void restart(void) { lcd_flush(); chip_reset(0); } /* power switched so briefly that the RAM keeps its content */
void power_on(uint32_t seed)
{
    cycles = 0; resets = 0; evn = 0; passes = pass_max = hook_max = hook_busy_max = 0;
    foreign_reads = foreign_writes = patch_stray = patch_pern = irq_depth_max = 0;
    patch_lo_w = 0xffffffff; patch_hi_w = 0; lcd_pixels = lcd_other = lcd_stock = 0;
    memset(stray_map, 0, sizeof stray_map); memset(touched, 0, sizeof touched); patch_rdn = 0; sp_patch_on_stock = patch_ram;
    for (uint32_t i = 0; i < sizeof ram; i++) { seed = seed * 1103515245u + 12345u; ram[i] = (uint8_t)(seed >> 16); }
    chip_reset(0);
}

/* ---- Bus ---- */
static uint32_t st_val(void)
{
    if (!(st_ctrl & 1) || !st_load) return 0;
    uint32_t p = st_load + 1, d = (uint32_t)((cycles - st_base) % p);
    return d ? p - d : 0;
}
static uint32_t t3_period(void)
{
    return (per[0x6008 >> 2] + 1) * ((per[0x6020 >> 2] & 0xffff) + 1);
}
/* Where a RAM address really leads */
static uint8_t *ram_at(uint32_t a)
{
    a -= 0x20000000;
    if (a < ram_size) return ram + a;
    if (!ram_mode) stop(STOP_DEAD, "stack in missing RAM, %08x", a + 0x20000000);
    if (ram_mode == 1) return ram + a % ram_size;
    memset(nothing, 0, sizeof nothing);
    return nothing;
}
static uint32_t rd(uint32_t a, uint32_t n)
{
    uint8_t *p;
    if (a % n) stop(STOP_DEAD, "unaligned read %08x", a);
    if (a < ROMSZ) p = rom + a;
    else if (a >= 0x20000000 && a - 0x20000000 <= sizeof ram - n) {
        p = ram_at(a);
        if (r[15] >= PATCH_ROM && r[15] < ROMSZ) for (uint32_t i = 0; i < n; i++) touched[a - 0x20000000 + i] |= 1;
        if (a >= PATCH_RAM && r[15] < PATCH_ROM && r[13] <= PATCH_RAM) { foreign_reads++; foreign_pc = r[15]; }
    } else if (a >= 0x40000000 && a < 0x40080000) {
        uint32_t v;
        if (r[15] >= PATCH_ROM) {
            uint32_t i = 0;
            while (i < patch_rdn && patch_rd[i] != a) i++;
            if (i == patch_rdn && i < 64) patch_rd[patch_rdn++] = a;
        }
        if (n != 4) stop(STOP_DEAD, "narrow peripheral read %08x", a);
        if (a >= 0x40044000 && a < 0x4004C000) {
            int g = (a - 0x40044000) >> 13;
            switch (a & 0x1fff) { case 0: return gpio_read(g); case 4: return gpio_mode[g]; case 0x24: case 0x28: return 0; default: return per[(a - 0x40000000) >> 2]; }
        }
        switch (a) {
        case 0x40060014: return rst_mode == 2 ? 0 : rstst;
        case 0x40060008: return 0xffffffff;                                   /* every clock source is ready */
        case 0x4006000C: v = per[0x6000C >> 2] & 7; return v | v << 4;
        case 0x4001C00C: case 0x4005800C: return (cycles < spi_busy[a == 0x4005800C] ? 0x10 : 0) | 5;
        case 0x4001C01C: return spi_rx[0];
        case 0x4005801C: return spi_rx[1];
        case 0x4001C014: return dma_end && cycles >= dma_end ? 0x20 : 0;
        case 0x40062004: return (cycles < flash_end) | (per[0x62004 >> 2] & 4);
        case 0x40054014: return 0x60;                                         /* serial port: always done sending */
        case 0x40054008: return 1;                                            /* and never receives anything */
        case 0x400060A8: return t3_ris;
        case 0x40006004: return 0;
        case 0x4005C004: return usb_insts;
        case 0x4005C07C: return fifo[usb_addr1 >> 2 & 255];
        case 0x4005C088: return fifo[usb_addr2 >> 2 & 255];
        case 0x4005C080: case 0x4005C08C: return 0;
        case 0x40010000: return per[0x10000 >> 2] & 7;
        }
        v = per[(a - 0x40000000) >> 2];
        if ((a & 0xfff) == 0 && a < 0x40010000) v &= ~2u;                     /* timer reset bit clears itself */
        return v;
    } else if (a >= 0xE000E000 && a < 0xE000F000) {
        uint32_t v = 0, w = a & ~3u;
        if (w == 0xE000E010) v = st_ctrl; else if (w == 0xE000E014) v = st_load; else if (w == 0xE000E018) v = st_val();
        else if (w == 0xE000E100 || w == 0xE000E180) v = nvic_en; else if (w == 0xE000E200 || w == 0xE000E280) v = nvic_pend;
        else if (w >= 0xE000E400 && w < 0xE000E420) v = ipr[(w - 0xE000E400) >> 2];
        else if (w == 0xE000ED1C) v = shpr2; else if (w == 0xE000ED20) v = shpr3; else if (w == 0xE000ED0C) v = 0xFA050000;
        else stop(STOP_DEAD, "core register %08x", a);
        return v;
    } else stop(STOP_DEAD, "bad read %08x", a);
    return n == 1 ? p[0] : n == 2 ? (uint32_t)(p[0] | p[1] << 8) : p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24;
}
static void wr(uint32_t a, uint32_t n, uint32_t v)
{
    if (a % n) stop(STOP_DEAD, "unaligned write %08x", a);
    if (a >= 0x20000000 && a - 0x20000000 <= sizeof ram - n) {
        if (r[15] >= PATCH_ROM) {
            for (uint32_t i = 0; i < n; i++) touched[a - 0x20000000 + i] |= 2;
            if (a < patch_lo_w) patch_lo_w = a;
            if (a + n > patch_hi_w) patch_hi_w = a + n;
            if (a < PATCH_RAM && r[13] > PATCH_RAM) { patch_stray++; for (uint32_t i = 0; i < n; i++) stray_map[a - 0x20000000 + i] = 1; }
        } else if (a >= PATCH_RAM && r[13] <= PATCH_RAM) { foreign_writes++; foreign_pc = r[15]; }
        uint8_t *p = ram_at(a);
        for (uint32_t i = 0; i < n; i++) p[i] = (uint8_t)(v >> 8 * i);
        return;
    }
    next_ev = 0;
    if (r[15] >= PATCH_ROM && a >= 0x40000000) {
        uint32_t i = 0;
        while (i < patch_pern && patch_per[i] != a) i++;
        if (i == patch_pern && i < 64) patch_per[patch_pern++] = a;
    }
    if (a >= 0x40000000 && a < 0x40080000) {
        if (n != 4) stop(STOP_DEAD, "narrow peripheral write %08x", a);
        uint32_t i = (a - 0x40000000) >> 2;
        if (a >= 0x40044000 && a < 0x4004C000) {
            int g = (a - 0x40044000) >> 13;
            switch (a & 0x1fff) {
            case 0: gpio_set(g, v); return;
            case 4: gpio_mode[g] = v; if (!g) i2c(); return;
            case 0x24: gpio_set(g, gpio_out[g] | v); return;
            case 0x28: gpio_set(g, gpio_out[g] & ~v); return;
            }
            per[i] = v;
            return;
        }
        per[i] = v;
        switch (a) {
        case 0x40060014: if (rst_mode != 3) rstst &= v; break;
        case 0x4001C01C:
            if (cycles < spi_busy[0]) stop(STOP_DEAD, "screen byte sent while busy");
            if (dma_end) stop(STOP_DEAD, "screen byte sent during a picture copy");
            spi_busy[0] = cycles + spi_byte; lcd_byte(v & 255); break;
        case 0x4005801C: spi_busy[1] = cycles + 16; spi_rx[1] = ext_byte(v & 255); break;
        case 0x4001C024:
            if (v & 1) {
                uint32_t k = per[0x1C028 >> 2];
                for (uint32_t j = 0; j < k; j++) lcd_byte(ext_byte(0));
                dma_end = cycles + (uint64_t)spi_byte * k;
                per[i] &= ~1u; /* assumed: the start bit clears itself */
            }
            break;
        case 0x4001C018: if (v & 0x20 && dma_end && cycles >= dma_end) dma_end = 0; break;
        case 0x40062010: fl_addr = v; break;
        case 0x4006200C:
            if ((v >> 16 | fl_addr) && fl_addr < ROMSZ - 3) {
                if ((fl_addr < 0x7000 || fl_addr >= 0xB000) && !own_page(fl_addr)) stop(STOP_DEAD, "flash write at %05x", fl_addr);
                event(EV_FLASH, 0x20000000u | fl_addr, v, 0);
                if (!(fl_addr & 4)) { fl_from = fl_addr; memcpy(fl_old, rom + fl_addr, 8); }
                for (int k = 0; k < 4; k++) rom[fl_addr + (uint32_t)k] &= (uint8_t)(v >> 8 * k);
                fl_addr += 4;
            }
            break;
        case 0x40062008:
            if (v & 0x40) {
                flash_end = cycles + (v & 2 ? 48 * (uint64_t)erase_us : 48 * 30);
                int cut = ++flash_ops == cut_at;
                if (!(v & 2)) {
                    for (int k = 0; k < 8; k++) if (fl_old[k] != 0xff) { overprogrammed++; break; }
                    if (flash_fail && own_page(fl_from)) { memcpy(rom + fl_from, fl_old, 8); per[0x62004 >> 2] = 4; }
                    if (cut && cut_how < 2) for (int k = 0; k < 8; k++) {
                        noise = noise * 1103515245u + 12345u;
                        rom[fl_from + (uint32_t)k] = cut_how ? fl_old[k] & (rom[fl_from + (uint32_t)k] | (uint8_t)(noise >> 16)) : fl_old[k];
                    }
                }
                if (cut && v & 2 && cut_how < 2) {
                    event(EV_FLASH, 0x10000000u | fl_addr, 0, 0);
                    if (cut_how) for (uint32_t k = 0; k < 1024; k++) {
                        noise = noise * 1103515245u + 12345u;
                        rom[(fl_addr & ~1023u) + k] |= (uint8_t)(noise >> 16);
                    }
                    stop(STOP_POWER, "power lost");
                }
                if (v & 2) {
                    if ((fl_addr < 0x8000 || fl_addr >= 0xB000) && !own_page(fl_addr)) stop(STOP_DEAD, "flash erase at %05x", fl_addr);
                    event(EV_FLASH, 0x10000000u | fl_addr, 0, 0);
                    memset(rom + (fl_addr & ~1023u), 0xff, 1024);
                }
                if (cut) stop(STOP_POWER, "power lost");
                per[i] &= ~0x40u;
            }
            break;
        case 0x40010000: if (v >> 16 == 0x5AFA) { wdt_on = v & 1; wdt_base = cycles; } per[i] = v & 0xffff; break;
        case 0x4001000C: if (v == 0x5AFA55AA) wdt_base = cycles; break;
        case 0x40006000: if (v & 2) tim_base = cycles; per[i] = v & ~2u; break;
        case 0x40006004: tim_base = cycles; break;
        case 0x400060AC: t3_ris &= ~v; break;
        case 0x4005C008: usb_insts &= ~v; break;
        case 0x4005C078: usb_addr1 = v; break;
        case 0x4005C084: usb_addr2 = v; break;
        case 0x4005C080: if (v & 1) fifo[usb_addr1 >> 2 & 255] = per[0x5C07C >> 2]; break;
        case 0x4005C08C: if (v & 1) fifo[usb_addr2 >> 2 & 255] = per[0x5C088 >> 2]; break;
        case 0x40032040: stop(STOP_DEAD, "went to sleep");
        }
        return;
    }
    if (a >= 0xE000E000 && a < 0xE000F000) {
        uint32_t w = a & ~3u;
        if (n != 4) stop(STOP_DEAD, "narrow core register write");
        if (w == 0xE000E010) { if ((v & 1) && !(st_ctrl & 1)) st_base = cycles; st_ctrl = v & 7; }
        else if (w == 0xE000E014) st_load = v & 0xffffff;
        else if (w == 0xE000E018) st_base = cycles;
        else if (w == 0xE000E100) nvic_en |= v; else if (w == 0xE000E180) nvic_en &= ~v;
        else if (w == 0xE000E200) nvic_pend |= v; else if (w == 0xE000E280) nvic_pend &= ~v;
        else if (w >= 0xE000E400 && w < 0xE000E420) ipr[(w - 0xE000E400) >> 2] = v & 0xC0C0C0C0;
        else if (w == 0xE000ED1C) shpr2 = v & 0xC0000000; else if (w == 0xE000ED20) shpr3 = v & 0xC0C00000;
        else if (w == 0xE000ED0C) { if (v == 0x05FA0004) stop(STOP_RESET, "software reset"); }
        else if (w != 0xE000ED04) stop(STOP_DEAD, "core register %08x", a);
        return;
    }
    stop(STOP_DEAD, "bad write %08x", a);
}

/* ---- Interrupts ---- */
static uint32_t prio_of(uint32_t e) { return e == 15 ? shpr3 >> 30 : ipr[(e - 16) >> 2] >> (((e - 16) & 3) * 8 + 6) & 3; }
static void push_frame(uint32_t e)
{
    uint32_t sp = r[13], pad = sp >> 2 & 1, x = (uint32_t)N << 31 | (uint32_t)Z << 30 | (uint32_t)C << 29 | (uint32_t)V << 28 | pad << 9;
    uint32_t f[8] = {r[0], r[1], r[2], r[3], r[12], r[14], r[15], x};
    sp = (sp - 32) & ~7u;
    if (!ram_mode && sp - 0x20000000 >= ram_size) stop(STOP_DEAD, "stack in missing RAM");
    for (int i = 0; i < 8; i++) for (int k = 0; k < 4; k++) ram_at(sp + (uint32_t)i * 4)[k] = (uint8_t)(f[i] >> 8 * k);
    r[13] = sp;
    r[14] = depth ? 0xFFFFFFF1 : 0xFFFFFFF9;
    exc_stack[depth] = e;
    prio_stack[depth++] = e == 3 ? 0 : prio_of(e) + 1; /* 0 = highest */
    if ((uint32_t)depth > irq_depth_max) irq_depth_max = (uint32_t)depth;
    r[15] = rd(e * 4, 4) & ~1u;
    cycles += 16;
}
static void fault(void)
{
    if (depth && exc_stack[depth - 1] == 3) stop(STOP_DEAD, "lockup");
    event(EV_RESET, 0xFA, r[15], 0);
    push_frame(3);
}
static void exc_return(void)
{
    uint32_t f[8];
    if (!depth) stop(STOP_DEAD, "return from no interrupt");
    depth--;
    for (int i = 0; i < 8; i++) f[i] = rd(r[13] + (uint32_t)i * 4, 4);
    r[0] = f[0]; r[1] = f[1]; r[2] = f[2]; r[3] = f[3]; r[12] = f[4]; r[14] = f[5]; r[15] = f[6];
    N = f[7] >> 31; Z = f[7] >> 30 & 1; C = f[7] >> 29 & 1; V = f[7] >> 28 & 1;
    r[13] += 32 + (f[7] >> 9 & 1) * 4;
    cycles += 13;
    next_ev = 0;
}
static uint64_t hook_isr; /* cycles spent in interrupts since the hook began */
static uint64_t isr_from;
static void events(void)
{
    uint64_t nx = cycles + 100000, t;
    if (st_ctrl & 1 && st_load) {
        uint32_t p = st_load + 1;
        while (cycles - st_base >= p) { st_base += p; if (st_ctrl & 2) st_pend = 1; }
        t = st_base + p; if (t < nx) nx = t;
    }
    if (per[0x6000 >> 2] & 1) {
        uint32_t p = t3_period();
        if (cycles - tim_base >= p) {
            tim_base += (cycles - tim_base) / p * p;
            t3_ris |= 1;
            if (per[0x6014 >> 2] & 1) nvic_pend |= 1u << 19;
        }
        t = tim_base + p; if (t < nx) nx = t;
    }
    if (dma_end) { if (cycles >= dma_end) { if (per[0x1C010 >> 2] & 0x20) nvic_pend |= 1u << 6; } else if (dma_end < nx) nx = dma_end; }
    if (cycles >= usb_next) { usb_next = cycles + 48000; usb_tick(); }
    if (usb_next < nx) nx = usb_next;
    {
        uint32_t en = per[0x5C000 >> 2], m = (en & 0x3f) | (en & 0x40 ? 0x3f00 : 0) | (en & 1u << 28 ? 1u << 25 : 0) | (en & 1u << 29 ? 0x01FE0000 : 0) | (en & 1u << 30 ? 1u << 26 : 0) | (en & 1u << 31 ? 7u << 29 : 0);
        if (usb_insts & m) nvic_pend |= 1u << 1;
    }
    if (wdt_on && wdt_cycles) {
        t = wdt_base + wdt_cycles;
        if (cycles >= t) stop(STOP_RESET, "watchdog");
        if (t < nx) nx = t;
    }
    if (!primask) {
        uint32_t cur = depth ? prio_stack[depth - 1] : 99, best = 99, e = 0;
        if (st_pend) { best = prio_of(15) + 1; e = 15; }
        for (uint32_t q = nvic_en & nvic_pend; q; q &= q - 1) {
            uint32_t i = (uint32_t)__builtin_ctz(q), p = prio_of(16 + i) + 1;
            if (p < best) { best = p; e = 16 + i; }
        }
        if (e && best < cur) {
            if (e == 15) st_pend = 0; else nvic_pend &= ~(1u << (e - 16));
            if (!depth) isr_from = cycles;
            push_frame(e);
            nx = cycles + 1;
        }
    }
    next_ev = nx;
}

/* ---- Processor ---- */
static uint32_t nz(uint32_t v) { N = v >> 31; Z = !v; return v; }
static uint32_t add(uint32_t a, uint32_t b, uint32_t c)
{
    uint64_t s = (uint64_t)a + b + c;
    uint32_t v = (uint32_t)s;
    C = s >> 32 != 0; V = (~(a ^ b) & (a ^ v)) >> 31;
    return nz(v);
}
static uint32_t shift(int kind, uint32_t v, uint32_t n)
{
    if (!n) return nz(v);
    switch (kind) {
    case 0: C = n <= 32 ? v >> (32 - n) & 1 : 0; return nz(n < 32 ? v << n : 0);
    case 1: C = n <= 32 ? v >> (n - 1) & 1 : 0; return nz(n < 32 ? v >> n : 0);
    case 2: n = n > 32 ? 32 : n; C = (uint32_t)((int64_t)(int32_t)v >> (n - 1)) & 1; return nz((uint32_t)((int64_t)(int32_t)v >> n));
    default: n &= 31; v = n ? v >> n | v << (32 - n) : v; C = v >> 31; return nz(v);
    }
}
static int holds(uint32_t c)
{
    int t = (const int[]){Z, C, N, V, C && !Z, N == V, !Z && N == V, 1}[c >> 1];
    return c & 1 ? !t : t;
}
static void jump(uint32_t a)
{
    if (a >= 0xFFFFFFF0) { exc_return(); if (!depth) hook_isr += cycles - isr_from; return; }
    if (a >= 0x1FFF0000 && a < 0x20000000) { r[15] = a; stop(STOP_ROM, "jump to the ROM at %08x", a); }
    r[15] = a & ~1u;
}
static void step(void)
{
    uint32_t pc = r[15];
    if (pc >= ROMSZ) stop(STOP_DEAD, "running outside the flash");
    uint32_t op = (uint32_t)(rom[pc] | rom[pc + 1] << 8), d = op & 7, a = op >> 3 & 7, b = op >> 6 & 7, i5 = op >> 6 & 31, i8 = op & 255, D = op >> 8 & 7;
    r[15] = pc + 2;
    cycles += 1 + fetch_wait;
#define MEM(at, n) if ((at) % (n) || !((at) < ROMSZ || ((at) >= 0x20000000 && (at) < 0x20008000 && (ram_mode || (at) - 0x20000000 < ram_size)) || ((at) >= 0x40000000 && (at) < 0x40080000) || ((at) >= 0xE000E000 && (at) < 0xE000F000))) { r[15] = pc; fault(); return; }
    switch (op >> 12) {
    case 0: r[d] = shift(op >> 11 & 1, r[a], op >> 11 & 1 && !i5 ? 32 : i5); break;
    case 1:
        if (!(op & 0x800)) r[d] = shift(2, r[a], i5 ? i5 : 32);
        else { uint32_t v = op & 0x400 ? b : r[b]; r[d] = op & 0x200 ? add(r[a], ~v, 1) : add(r[a], v, 0); }
        break;
    case 2: if (op & 0x800) add(r[D], ~i8, 1); else r[D] = nz(i8); break;
    case 3: r[D] = op & 0x800 ? add(r[D], ~i8, 1) : add(r[D], i8, 0); break;
    case 4:
        if (op & 0x800) { r[D] = rd(((pc + 4) & ~3u) + i8 * 4, 4); cycles++; }
        else if (op & 0x400) {
            uint32_t h = (op >> 4 & 8) | d, m = op >> 3 & 15, v = m == 15 ? pc + 4 : r[m];
            switch (op >> 8 & 3) {
            case 0: v += h == 15 ? pc + 4 : r[h]; /* fall through */
            case 2: if (h == 15) { cycles += 2; jump(v | 1); } else r[h] = h == 13 ? v & ~3u : v; break;
            case 1: add(r[h], ~v, 1); break;
            default:
                if (!(v & 1)) { r[15] = pc; fault(); return; }
                if (op & 0x80) r[14] = (pc + 2) | 1;
                cycles += 2;
                jump(v);
            }
        } else {
            uint32_t x = r[d], y = r[a];
            switch (op >> 6 & 15) {
            case 0: r[d] = nz(x & y); break;
            case 1: r[d] = nz(x ^ y); break;
            case 2: r[d] = shift(0, x, y & 255); break;
            case 3: r[d] = shift(1, x, y & 255); break;
            case 4: r[d] = shift(2, x, y & 255); break;
            case 5: r[d] = add(x, y, (uint32_t)C); break;
            case 6: r[d] = add(x, ~y, (uint32_t)C); break;
            case 7: r[d] = shift(3, x, y & 255); break;
            case 8: nz(x & y); break;
            case 9: r[d] = add(0, ~y, 1); break;
            case 10: add(x, ~y, 1); break;
            case 11: add(x, y, 0); break;
            case 12: r[d] = nz(x | y); break;
            case 13: r[d] = nz(x * y); break;
            case 14: r[d] = nz(x & ~y); break;
            default: r[d] = nz(~y);
            }
        }
        break;
    case 5: {
        uint32_t at = r[a] + r[b], k = op >> 9 & 7;
        static const uint8_t size[8] = {4, 2, 1, 1, 4, 2, 1, 2};
        MEM(at, size[k]);
        cycles++;
        switch (k) {
        case 0: wr(at, 4, r[d]); break;
        case 1: wr(at, 2, r[d]); break;
        case 2: wr(at, 1, r[d]); break;
        case 3: r[d] = (uint32_t)(int8_t)rd(at, 1); break;
        case 4: r[d] = rd(at, 4); break;
        case 5: r[d] = rd(at, 2); break;
        case 6: r[d] = rd(at, 1); break;
        default: r[d] = (uint32_t)(int16_t)rd(at, 2);
        }
        break;
    }
    case 6: case 7: case 8: {
        uint32_t n = op >> 12 == 6 ? 4 : op >> 12 == 7 ? 1 : 2, at = r[a] + i5 * n;
        MEM(at, n);
        cycles++;
        if (op & 0x800) r[d] = rd(at, n); else wr(at, n, r[d]);
        break;
    }
    case 9: cycles++; if (op & 0x800) r[D] = rd(r[13] + i8 * 4, 4); else wr(r[13] + i8 * 4, 4, r[D]); break;
    case 10: r[D] = (op & 0x800 ? r[13] : (pc + 4) & ~3u) + i8 * 4; break;
    case 11:
        switch (op >> 8 & 15) {
        case 0: r[13] += (op & 127) * (op & 128 ? -4u : 4u); break;
        case 2: r[d] = op & 128 ? (op & 64 ? r[a] & 255 : r[a] & 65535) : op & 64 ? (uint32_t)(int8_t)r[a] : (uint32_t)(int16_t)r[a]; break;
        case 4: case 5:
            for (int i = 8; i >= 0; i--) if (op >> i & 1) { r[13] -= 4; wr(r[13], 4, r[i == 8 ? 14 : i]); cycles++; }
            break;
        case 6: if (op == 0xB672) primask = 1; else if (op == 0xB662) { primask = 0; next_ev = 0; } else { r[15] = pc; fault(); return; } break;
        case 10:
            if ((op >> 6 & 3) == 0) r[d] = __builtin_bswap32(r[a]);
            else if ((op >> 6 & 3) == 1) r[d] = (r[a] & 0xFF00FF) << 8 | (r[a] >> 8 & 0xFF00FF);
            else { r[15] = pc; fault(); return; }
            break;
        case 12: case 13:
            for (int i = 0; i < 9; i++) if (op >> i & 1) {
                uint32_t v = rd(r[13], 4);
                r[13] += 4; cycles++;
                if (i < 8) r[i] = v; else { cycles += 3; jump(v); }
            }
            break;
        case 15: break;
        default: r[15] = pc; fault(); return;
        }
        break;
    case 12: {
        uint32_t at = r[D];
        for (int i = 0; i < 8; i++) if (op >> i & 1) {
            if (op & 0x800) r[i] = rd(at, 4); else wr(at, 4, r[i]);
            at += 4; cycles++;
        }
        if (!(op & 0x800) || !(op >> D & 1)) r[D] = at;
        break;
    }
    case 13:
        if (D == 7 || (op >> 8 & 15) == 14) { r[15] = pc; fault(); return; }
        if (holds(op >> 8 & 15)) { r[15] = pc + 4 + (uint32_t)(int8_t)i8 * 2; cycles += 2; }
        break;
    case 14:
        if (op & 0x800) { r[15] = pc; fault(); return; }
        r[15] = pc + 4 + (uint32_t)((int32_t)(op << 21) >> 20);
        cycles += 2;
        break;
    default: {
        uint32_t lo = rd(pc + 2, 2), s = op >> 10 & 1;
        if ((op & 0xFFF0) == 0xF3B0) { r[15] = pc + 4; cycles += 3; break; }
        if ((op & 0xFFE0) == 0xF3E0) { r[15] = pc + 4; r[lo >> 8 & 15] = (lo & 255) == 8 ? r[13] : (lo & 255) == 16 ? (uint32_t)primask : 0; cycles += 3; break; }
        if ((op & 0xFFF0) == 0xF380) { r[15] = pc + 4; if ((lo & 255) == 8) r[13] = r[op & 15] & ~3u; else if ((lo & 255) == 16) { primask = r[op & 15] & 1; next_ev = 0; } cycles += 3; break; }
        if ((op & 0xF800) != 0xF000 || (lo & 0xD000) != 0xD000) { r[15] = pc; fault(); return; }
        uint32_t off = (op & 1023) << 12 | (lo & 2047) << 1 | (lo >> 13 & 1 ? s : !s) << 23 | (lo >> 11 & 1 ? s : !s) << 22 | (s ? 0xFF000000u : 0);
        r[14] = (pc + 4) | 1;
        r[15] = pc + 4 + off;
        cycles += 3;
    }
    }
}

/* Run for some cycles. Resets are carried out and counted, not returned. */
int run(uint64_t n)
{
    static uint64_t pass_at, hook_at;
    uint64_t end = cycles + n;
    while (cycles < end) {
        if (setjmp(jb)) {
            if (stop_reason != STOP_RESET) return stop_reason;
            uint32_t kind = err[strlen(err) - 1] == 'g' ? 1 : 2;
            resets++;
            event(EV_RESET, kind, r[15], (uint32_t)((cycles - wdt_base) / 48000));
            lcd_flush();
            chip_reset(kind);
            pass_at = 0;
            continue;
        }
        while (cycles < end) {
            if (cycles < stall_until && !depth) { cycles += 16; if (cycles >= next_ev) events(); continue; }
            uint32_t pc = r[15];
            if (pc == (first ? 0x720u : 0x7E2u) && !depth) {
                if (pass_at) { pass_last = (uint32_t)(cycles - pass_at); if (pass_last > pass_max) pass_max = pass_last; passes++; }
                else sp_low_stock = r[13]; /* the C start-up used another stack until here */
                pass_at = cycles;
                stall_until = cycles + pass_extra;
            } else if (pc == (first ? 0x742u : 0x804u) && !depth) { hook_at = cycles; hook_isr = 0; }
            else if (pc == (first ? 0x746u : 0x808u) && !depth && hook_at) {
                hook_last = (uint32_t)(cycles - hook_at);
                if (hook_last > hook_busy_max) hook_busy_max = hook_last;
                hook_last -= (uint32_t)hook_isr;
                if (hook_last > hook_max) hook_max = hook_last;
                hook_at = 0;
            }
            if (pc == break_pc) { break_pc = 1; return STOP_BREAK; }
            step();
            if (pc >= PATCH_ROM && !depth && r[13] <= PATCH_RAM && r[13] < sp_patch_on_stock) sp_patch_on_stock = r[13];
            if (r[13] <= PATCH_RAM) { if (r[13] < sp_low_stock) sp_low_stock = r[13]; }
            else if (r[13] < sp_low_patch) sp_low_patch = r[13];
            if (cycles >= next_ev) events();
        }
    }
    return STOP_TIME;
}
