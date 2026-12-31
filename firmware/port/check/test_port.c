/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Runs the port and the core on the PC against simulated QMK calls: who gets
 * which key, settings, clock, radio frames, screen bounds. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bluetooth.h"
#include "connection.h"
#include "eeconfig.h"
#include "f98_data.h"
#include "f98_link.h"
#include "f98_os.h"
#include "f98a.h"
#include "f98prov2.h"
#include "hal.h"
#include "raw_hid.h"
#include "usb_main.h"

/* ---- Simulated board ------------------------------------------------------- */
fake_pfpa_t fake_pfpa;
fake_systick_t fake_systick;
SPIDriver SPID0;
SerialDriver SD2;
USBDriver USBD1 = {.state = USB_ACTIVE};
keymap_config_t keymap_config;

static uint32_t now, activity;
static bool level[128], driven[128];
static int muted, volume, booted, restarted, mode, on, woken;
static bool lights_off;
static uint8_t eeprom[EECONFIG_KB_DATA_SIZE], hue_, sat_, val_;
static bool eeprom_valid;
static int writes;
static layer_state_t layer;
static connection_host_t host;

void gpio_set_pin_input(pin_t p) { driven[p] = false; }
void gpio_write_pin(pin_t p, bool v) { level[p] = v; }
void gpio_set_pin_output(pin_t p) { driven[p] = true; }
uint32_t timer_read32(void) { return now; }
uint32_t timer_elapsed32(uint32_t t) { return now - t; }
void wait_ms(uint32_t ms) { now += ms; }
void tap_code(uint8_t c) { c == KC_MUTE ? muted++ : (volume += c == KC_VOLU ? 1 : -1); }
void clear_keyboard(void) {}
led_t host_keyboard_led_state(void) { return (led_t){0}; }
void default_layer_set(layer_state_t s) { layer = s; }
uint32_t last_input_activity_elapsed(void) { return now - activity; }
void reset_keyboard(void) { booted++; }
void soft_reset_keyboard(void) { restarted++; }
bool process_record_user(uint16_t k, keyrecord_t *r) { return true; }
bool encoder_update_user(uint8_t i, bool c) { return true; }
void keyboard_post_init_user(void) {}
void housekeeping_task_user(void) {}
void connection_set_host_noeeprom(connection_host_t h) { host = h; }
void eeconfig_init(void) { eeprom_valid = false; }
void eeconfig_update_keymap(const keymap_config_t *c) {}
bool eeconfig_is_kb_datablock_valid(void) { return eeprom_valid; }
uint32_t eeconfig_read_kb_datablock(void *d, uint32_t o, uint32_t n) { return memcpy(d, eeprom + o, n), n; }
uint32_t eeconfig_update_kb_datablock(const void *d, uint32_t o, uint32_t n)
{
    assert(o + n <= sizeof eeprom);
    writes++;
    eeprom_valid = true;
    return memcpy(eeprom + o, d, n), n;
}
static uint8_t report[32];
static int reports;
void raw_hid_send(uint8_t *d, uint8_t n)
{
    assert(n == 32);
    memcpy(report, d, 32);
    reports++;
}
void rgb_matrix_enable_noeeprom(void) { on = 1; }
void rgb_matrix_disable_noeeprom(void) { on = 0; }
void rgb_matrix_mode_noeeprom(uint8_t m) { mode = m; }
uint8_t rgb_matrix_get_mode(void) { return mode; }
void rgb_matrix_set_speed_noeeprom(uint8_t s) {}
void rgb_matrix_sethsv_noeeprom(uint16_t h, uint8_t s, uint8_t v) { hue_ = h, sat_ = s, val_ = v; }
void rgb_matrix_set_suspend_state(bool s) { lights_off = s; }
void suspend_wakeup_init_user(void) {}
void usbWakeupHost(USBDriver *u) { woken++; }

/* Screen: follow the window commands and check every byte count. */
static uint8_t cmd, args[4];
static uint32_t got, expect, pushed;
static int x0, x1_, y0_, y1_;
static bool panel_awake;
static uint32_t panel_at; /* when it last entered or left sleep */
static int strips;       /* pictures sent, whole or in part */
msg_t spiStart(SPIDriver *d, const SPIConfig *c) { return 0; }
void spiSend(SPIDriver *d, size_t n, const void *p)
{
    assert(!level[F98_LCD_CS] && level[F98_FLASH_CS]);
    if (!level[F98_LCD_DC]) {
        assert(n == 1 && got == expect);
        cmd = *(const uint8_t *)p;
        got = expect = 0;
        if (cmd == 0x10 || cmd == 0x11) {
            assert(now - panel_at >= 120);
            panel_awake = cmd == 0x11;
            panel_at = now;
        } else {
            assert(!panel_awake || now - panel_at >= 120);
        }
        assert(cmd != 0x2C || panel_awake);
        strips += cmd == 0x2C;
        if (cmd == 0x2C)
            expect = 2u * (x1_ - x0 + 1) * (y1_ - y0_ + 1);
    } else if (cmd == 0x2A || cmd == 0x2B) {
        memcpy(args, p, 4);
        int a = args[0] << 8 | args[1], b = args[2] << 8 | args[3];
        if (cmd == 0x2A)
            assert(a >= F98_LCD_X0 && a <= b && b < F98_LCD_X0 + F98_W), x0 = a, x1_ = b;
        else
            assert(a >= F98_LCD_Y0 && a <= b && b < F98_LCD_Y0 + F98_H), y0_ = a, y1_ = b;
    } else if (cmd == 0x2C) {
        got += n;
        pushed += n;
        assert(got <= expect);
    }
}

/* Radio and clock chip */
static uint8_t tx[4096], rx[64];
static size_t tx_n, rx_n, rx_i;
void sdStart(SerialDriver *d, const SerialConfig *c) {}
size_t sdWrite(SerialDriver *d, const uint8_t *p, size_t n)
{
    if (tx_n + n > sizeof tx) /* an unanswered key state is repeated for ever */
        tx_n = 0;
    memcpy(tx + tx_n, p, n);
    tx_n += n;
    return n;
}
msg_t sdGetTimeout(SerialDriver *d, uint32_t t) { return rx_i < rx_n ? rx[rx_i++] : -1; }

/* A PCF8563 on the two pins. */
static struct {
    uint8_t reg[16], shift, address;
    int bit, state; /* 0 idle, 1 address, 2 register, 3 write, 4 read */
    bool pull, sda, scl;
} rtc = {.reg = {[2] = 0x80}, .sda = true, .scl = true};
static bool wire(pin_t p) { return !(driven[p] && !level[p]); }
static void rtc_step(void)
{
    bool sda = wire(F98_RTC_SDA) && !rtc.pull, scl = wire(F98_RTC_SCL);
    if (scl && rtc.scl && sda != rtc.sda) { /* start or stop */
        rtc.state = sda ? 0 : 1;
        rtc.bit = 0;
        rtc.pull = false;
    } else if (scl && !rtc.scl && rtc.state) {
        if (rtc.bit < 8 && rtc.state != 4)
            rtc.shift = rtc.shift << 1 | sda;
        if (rtc.bit == 8 && rtc.state == 4 && sda)
            rtc.state = 0;
        rtc.bit++;
    } else if (!scl && rtc.scl && rtc.state) {
        rtc.pull = false;
        if (rtc.bit == 8 && rtc.state != 4) {
            rtc.pull = true;
            if (rtc.state == 1) {
                assert(rtc.shift >> 1 == 0x51);
            } else if (rtc.state == 2) {
                rtc.address = rtc.shift;
            } else {
                rtc.reg[rtc.address++ & 15] = rtc.shift;
            }
        } else if (rtc.bit == 9) {
            rtc.bit = 0;
            if (rtc.state == 1)
                rtc.state = rtc.shift & 1 ? 4 : 2;
            else if (rtc.state == 2)
                rtc.state = 3;
            else if (rtc.state == 4)
                rtc.address++;
        }
        if (rtc.state == 4 && rtc.bit < 8)
            rtc.pull = !(rtc.reg[rtc.address & 15] >> (7 - rtc.bit) & 1);
    }
    rtc.sda = wire(F98_RTC_SDA) && !rtc.pull;
    rtc.scl = scl;
}
void gpio_set_pin_input_high(pin_t p)
{
    driven[p] = false;
    if (p != F98_RTC_SDA && p != F98_RTC_SCL)
        level[p] = true;
}
void wait_us(uint32_t us) { rtc_step(); }
bool gpio_read_pin(pin_t p) { return p == F98_RTC_SDA ? wire(p) && !rtc.pull : level[p]; }

/* ---- Helpers ------------------------------------------------------------------ */
static void run(uint32_t ms)
{
    for (uint32_t end = now + ms; now < end; now += 5) {
        housekeeping_task_kb();
        bluetooth_task();
    }
}
/* true if the computer would see the key */
static bool key(uint16_t code, bool down)
{
    activity = now;
    return process_record_kb(code, &(keyrecord_t){{down}});
}
static void hold(uint16_t code, uint32_t ms) { key(code, true), run(ms), key(code, false), run(20); }
static void answer(const char *bytes, size_t n) { memcpy(rx, bytes, n), rx_n = n, rx_i = 0, bluetooth_task(); }
static int sent(const char *frame, size_t n)
{
    int found = 0;
    for (size_t i = 0; i + n <= tx_n; i++)
        found += !memcmp(tx + i, frame, n);
    return found;
}

/* A module that answers every frame. Returns the last frame of this kind. */
static const uint8_t *converse(uint8_t command, uint32_t ms)
{
    static uint8_t last[16];
    memset(last, 0xEE, sizeof last);
    for (uint32_t end = now + ms; now < end; now++) {
        tx_n = 0;
        bluetooth_task();
        if (tx_n && tx[0] == command)
            memcpy(last, tx, tx_n);
        if (tx_n)
            memcpy(rx, "\x61\x0D\x0A", rx_n = 3), rx_i = 0;
    }
    return last;
}

/* The last state of the keys arrives, whatever happens to the frames before it. */
static void test_radio_keeps_keys(void)
{
    static const uint8_t released[10] = {0xA1, 0, 0, 0, 0, 0, 0, 0, 0, 0xA1};
    level[F98_SWITCH_BT] = true;
    run(20);
    converse(0, 1000);
    /* the module is silent for a second just when a key is let go */
    bluetooth_send_keyboard(&(report_keyboard_t){.keys = {KC_A}});
    converse(0, 50);
    bluetooth_send_keyboard(&(report_keyboard_t){0});
    bluetooth_send_consumer(0);
    run(1000);
    assert(!memcmp(converse(0xA1, 300), released, 10));
    bluetooth_send_consumer(0xE9);
    converse(0, 50);
    bluetooth_send_consumer(0);
    run(1000);
    assert(!memcmp(converse(0xA3, 300), "\xA3\0\0\xA3", 4));
    converse(0, 6000);
    assert(sent("\xA1", 1) == 0); /* answered: not repeated */
    /* the queue is full when the battery is due, and when the slot changes */
    for (int i = 0; i < 40; i++)
        bluetooth_send_keyboard(&(report_keyboard_t){.keys = {i < 39 ? KC_A : 0}});
    now += 5000;
    assert(!memcmp(converse(0xA1, 300), released, 10));
    for (int i = 0; i < 40; i++)
        bluetooth_send_keyboard(&(report_keyboard_t){.keys = {i < 39 ? KC_A : 0}});
    f98_radio_select(F98_CONN_BT3);
    assert(!memcmp(converse(0xA1, 300), released, 10));
    for (int i = 0; i < 40; i++)
        bluetooth_send_keyboard(&(report_keyboard_t){0});
    f98_radio_select(F98_CONN_BT1);
    assert(converse(0xA6, 300)[1] == 0x31);
    level[F98_SWITCH_BT] = false;
    run(20);
}

/* Cable and back, or 2.4 GHz and back, or a power cut: still the same slot. */
static void test_slot_is_kept(void)
{
    f98_status_t st;
    level[F98_SWITCH_BT] = true;
    run(20);
    key(F98_BT2, true), key(F98_BT2, false);
    level[F98_SWITCH_BT] = false;
    run(20);
    f98_hal_status(&st);
    assert(st.conn == F98_CONN_USB);
    level[F98_SWITCH_BT] = true;
    run(20);
    f98_hal_status(&st);
    assert(st.conn == F98_CONN_BT2);
    level[F98_SWITCH_BT] = false, level[F98_SWITCH_24G] = true;
    run(20);
    keyboard_post_init_kb();
    level[F98_SWITCH_BT] = true, level[F98_SWITCH_24G] = false;
    run(20);
    f98_hal_status(&st);
    assert(st.conn == F98_CONN_BT2);
    f98_hal_factory_reset();
    f98_hal_status(&st);
    assert(st.conn == F98_CONN_BT1);
    level[F98_SWITCH_BT] = false;
    run(500);
}

/* Waking the screen holds nothing up; spiSend() checks what the panel gets when. */
static void test_screen_wakes_without_waiting(void)
{
    f98_hal_set(F98_SET_SLEEP, 1);
    activity = now;
    run(61000);
    assert(level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON && lights_off && !panel_awake);
    now += 5;
    uint32_t before = now;
    key(KC_A, true), key(KC_A, false);
    housekeeping_task_kb();
    assert(now == before && !lights_off);
    run(100);
    assert(level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON);
    run(100);
    assert(level[F98_LCD_LIGHT] == F98_LCD_LIGHT_ON && panel_awake);
}

/* The computer sleeps, long before the timeout. */
static void test_computer_sleep(void)
{
    f98_hal_set(F98_SET_SLEEP, 1);
    activity = now;
    run(200);
    USBD1.state = USB_SUSPENDED;
    run(20);
    assert(level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON && lights_off);
    key(KC_A, true), key(KC_A, false);
    assert(woken == 0); /* the computer has not allowed it */
    USBD1.status = USB_GETSTATUS_REMOTE_WAKEUP_ENABLED;
    key(KC_A, true), key(KC_A, false);
    run(50);
    assert(woken == 1 && lights_off);
    USBD1.state = USB_ACTIVE;
    suspend_wakeup_init_kb();
    run(60); /* and it falls asleep again while the panel is still waking */
    assert(!lights_off && level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON);
    USBD1.state = USB_SUSPENDED;
    run(300);
    assert(!panel_awake && lights_off);
    USBD1.state = USB_ACTIVE;
    suspend_wakeup_init_kb();
    run(200);
    assert(level[F98_LCD_LIGHT] == F98_LCD_LIGHT_ON && !lights_off);

    /* woken with the mouse after a long time: dark until a key is pressed */
    USBD1.state = USB_SUSPENDED;
    run(61000);
    USBD1.state = USB_ACTIVE;
    suspend_wakeup_init_kb();
    assert(lights_off);
    run(200);
    assert(lights_off && level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON);
    key(KC_A, true), key(KC_A, false), run(200);
    assert(level[F98_LCD_LIGHT] == F98_LCD_LIGHT_ON && !lights_off);

    /* on Bluetooth the cable's computer does not matter */
    level[F98_SWITCH_BT] = true;
    run(20);
    USBD1.state = USB_SUSPENDED;
    run(200);
    assert(level[F98_LCD_LIGHT] == F98_LCD_LIGHT_ON);
    level[F98_SWITCH_BT] = false;
    USBD1.state = USB_ACTIVE;
    run(200);
}

/* One strip in each pass of the main loop, and no waiting between them. */
static void test_drawing_in_strips(void)
{
    f98_hal_set(F98_SET_THEME, f98_hal_get(F98_SET_THEME, 0) ? 0 : 1);
    run(200); /* the core notices the new theme */
    f98_hal_set(F98_SET_THEME, f98_hal_get(F98_SET_THEME, 0) ? 0 : 1);
    int passes = 0;
    for (uint32_t end = now + 200; now < end && !f98_os_busy(); now += 5)
        housekeeping_task_kb();
    for (; f98_os_busy(); passes++) { /* time stands still */
        int one = strips;
        assert(passes < 1000);
        housekeeping_task_kb();
        assert(strips - one <= 1);
    }
    assert(passes >= F98_H / F98_STRIP_ROWS);
}

/* A paused game gives the keys back and takes them again while keys are down. */
static void test_paused_game_keys(void)
{
    f98_hal_capture_keys(true);
    assert(!key(KC_SPACE, true));
    f98_hal_capture_keys(false);
    assert(!key(KC_SPACE, false)); /* the computer never saw it pressed */
    assert(key(KC_SPACE, true));
    f98_hal_capture_keys(true);
    assert(key(KC_SPACE, false) && !key(KC_SPACE, true));
    f98_hal_capture_keys(false);
    f98_hal_capture_keys(true);
    assert(!key(KC_SPACE, false));
    f98_hal_capture_keys(false);
}

/* The core's block may grow, and an old, shorter one is still readable. */
static void test_settings_block_grows(void)
{
    uint8_t old[40], back[40], conn[8];
    memset(old, 0x5A, sizeof old);
    memcpy(conn, eeprom, sizeof conn);
    f98_hal_save(old, 20);
    assert(f98_hal_load(back, sizeof back) && !memcmp(old, back, 20));
    f98_hal_save(old, sizeof old);
    assert(f98_hal_load(back, sizeof back) && !memcmp(old, back, sizeof old));
    assert(!memcmp(conn, eeprom, sizeof conn));
}

/* ---- Link ---------------------------------------------------------------------- */
#if F98_LINK_SLOTS
static uint8_t flash[F98_SLOTS_SIZE];
static uint32_t flash_ready;
bool f98_chip_busy(void) { return (int32_t)(flash_ready - now) > 0; }
static uint8_t *at(uint32_t addr, uint32_t n)
{
    assert(!f98_chip_busy() && addr >= F98_SLOTS_START && addr - F98_SLOTS_START + n <= sizeof flash);
    return flash + (addr - F98_SLOTS_START);
}
bool f98_chip_read(uint32_t addr, void *data, uint32_t n) { return memcpy(data, at(addr, n), n), true; }
bool f98_chip_program(uint32_t addr, const void *data, uint32_t n)
{
    uint8_t *to = at(addr, n);
    for (uint32_t i = 0; i < n; i++)
        to[i] &= ((const uint8_t *)data)[i];
    return flash_ready = now + 1, true;
}
bool f98_chip_erase(uint32_t addr) { return memset(at(addr, 4096), 0xFF, 4096), flash_ready = now + 50, true; }
#endif

/* The answer's status; the answer is in `report`. */
static uint8_t ask(uint8_t cmd, const void *body, size_t n)
{
    static uint8_t tag;
    uint8_t q[32] = {F98_LINK_MAGIC, cmd, ++tag};
    memcpy(q + 3, body, n);
    uint32_t sum = f98a_crc32(0, q, 30);
    q[30] = sum, q[31] = sum >> 8;
    int before = reports;
    raw_hid_receive(q, 32);
    run(10);
    assert(reports == before + 1 && report[1] == (cmd | 0x80) && report[2] == tag);
    return report[3];
}

static void test_link(void)
{
    enum { IDENTIFY = 1, STATUS, TIME, GET, SET, LIST, BEGIN, ERASE = 11, STRANGER = 7, NO_SLOTS = 11 };
    assert(ask(STATUS, "", 0) == STRANGER);
    assert(ask(IDENTIFY, "F98?abcd", 8) == 0 && !memcmp(report + 4, "F98 OSabcd\1", 11));
    assert(report[20] == (F98_LINK_SLOTS ? 8 : 0));
    assert(ask(TIME, "\xEA\x07\x0C\x1F\x17\x3B\x01", 7) == 0 && ask(STATUS, "", 0) == 0);
    assert(!memcmp(report + 8, "\xEA\x07\x0C\x1F\4\x17\x3B", 7) && report[16] & 1);

    uint8_t before = f98_os_setting(F98_SET_THEME);
    int stored = writes;
    assert(ask(SET, (uint8_t[]){F98_SET_THEME, before ? 0 : 1}, 2) == 0);
    run(5000);
    assert(f98_os_setting(F98_SET_THEME) == !before && writes > stored);
    assert(ask(SET, (uint8_t[]){F98_SET_THEME, before}, 2) == 0 && ask(SET, (uint8_t[]){F98_SET_THEME, 255}, 2) == 2);
    run(5000);
#if F98_LINK_SLOTS
    uint8_t q[10] = {5, 1, 100}; /* 100 bytes that are no clip, never sent */
    assert(ask(BEGIN, q, 10) == 0 && ask(STATUS, "", 0) == 0 && report[4] == 1);
    run(31000);
    assert(ask(STATUS, "", 0) == 0 && report[4] == 0);
    assert(ask(ERASE, "\6\1", 2) == 0);
#else
    assert(ask(LIST, "\1", 1) == NO_SLOTS && ask(BEGIN, "\5\1\x64", 3) == NO_SLOTS && ask(ERASE, "\6\1", 2) == NO_SLOTS);
#endif
}

int main(void)
{
    /* start-up: LED rows off, chip selects high, backlight off */
    static const pin_t led_rows[] = F98_LED_ROW_PINS;
    memset(level, 1, sizeof level);
    level[F98_SWITCH_BT] = level[F98_SWITCH_24G] = false;
    early_hardware_init_post();
    for (unsigned i = 0; i < 18; i++)
        assert(driven[led_rows[i]] && level[led_rows[i]] == !F98_LED_ROW_ON);
    assert(level[F98_LCD_CS] && level[F98_FLASH_CS] && level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON);
    bluetooth_init();
    keyboard_post_init_kb();
    assert(level[F98_LCD_LIGHT] != F98_LCD_LIGHT_ON); /* nothing to show yet */
    run(500);
    assert(pushed > 2u * F98_W * F98_H && level[F98_LCD_LIGHT] == F98_LCD_LIGHT_ON);

    /* home screen: keys go to the computer, the knob changes the volume */
    assert(key(KC_UP, true) && !f98_os_is_open());
    encoder_update_kb(0, true);
    hold(F98_KNOB, 100);
    assert(volume == 1 && muted == 1);

    /* long press opens the menu; Up is still held, so its release must go out */
    hold(F98_KNOB, 700);
    assert(f98_os_is_open() && muted == 1);
    assert(key(KC_UP, false));
    encoder_update_kb(0, true);
    assert(volume == 1);
    assert(key(KC_A, true) && key(KC_A, false));

    /* in a game the arrows stay in the keyboard, and so do their releases */
    f98_hal_capture_keys(true);
    assert(!key(KC_LEFT, true));
    f98_hal_capture_keys(false);
    assert(!key(KC_LEFT, false) && key(KC_LEFT, true) && key(KC_LEFT, false));

    /* shortcuts change settings and the core stores them */
    for (int i = 0; i < f98_effect_count; i++) {
        f98_hal_set(F98_SET_EFFECT, i);
        assert(on == (f98_effects[i].id != 0));
        assert(!on || mode != 0);
    }
    f98_hal_set(F98_SET_EFFECT, 1);
    f98_hal_set(F98_SET_COLOR, 4); /* green */
    f98_hal_set(F98_SET_BRIGHTNESS, 5);
    assert(hue_ == 85 && sat_ == 255 && val_ == F98_LIGHT_MAX && mode == RGB_MATRIX_SOLID_COLOR);
    f98_hal_set(F98_SET_COLOR, 9); /* white */
    assert(sat_ == 0);
    key(F98_LIGHT_DOWN, true), key(F98_LIGHT_DOWN, false);
    assert(f98_hal_get(F98_SET_BRIGHTNESS, 0) == 4);
    writes = 0;
    run(5000);
    assert(writes == 1 && f98_os_setting(F98_SET_BRIGHTNESS) == 4);
    run(60000);
    assert(writes == 1);
    key(F98_OS_MAC, true);
    assert(layer == 1u << F98_MAC);

    /* clock: every day from 2000 to 2099, then the packet and the chip */
    static const int md[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    int weekday = 6;
    f98_status_t st;
    for (int y = 2000; y < 2100; y++)
        for (int m = 1; m <= 12; m++)
            for (int d = 1; d <= md[m - 1] + (m == 2 && y % 4 == 0); d++, weekday = (weekday + 1) % 7) {
                assert(f98_clock_set(y, m, d, 23, 59, 58));
                f98_clock_get(&st);
                assert(st.year == y && st.month == m && st.day == d && st.weekday == weekday && st.hour == 23);
            }
    assert(!f98_clock_set(2025, 2, 29, 0, 0, 0) && !f98_clock_set(2025, 13, 1, 0, 0, 0));
    uint8_t packet[32] = {0x07, 0x10, 0x01, 26, 12, 31, 4, 23, 59, 59};
    raw_hid_receive(packet, 32);
    assert(packet[0] == 0x07);
    now += 1000;
    f98_clock_get(&st);
    assert(st.time_valid && st.year == 2027 && st.month == 1 && st.day == 1 && st.hour == 0 && st.weekday == 5);
    assert(!memcmp(rtc.reg + 2, (uint8_t[]){0x59, 0x59, 0x23, 0x31, 4, 0x12, 0x26}, 7));
    memcpy(rtc.reg + 2, (uint8_t[]){0x05, 0x34, 0x12, 0x29, 0, 0x02, 0x28}, 7);
    f98_clock_init();
    f98_clock_get(&st);
    assert(st.year == 2028 && st.month == 2 && st.day == 29 && st.hour == 12 && st.minute == 34 && st.second == 5);
    memset(packet, 0, 32);
    raw_hid_receive(packet, 32);
    assert(packet[0] == 0xFF);

    /* radio: battery poll, slide switch, slot keys, pairing, frames */
    run(6000);
    assert(host == CONNECTION_HOST_USB && sent("\xA6\x53\xF9", 3) >= 1);
    answer("\x99\x5C\x40\x9C", 4);
    f98_hal_status(&st);
    assert(st.battery == 64 && st.conn == F98_CONN_USB && sent("\x61\x0D\x0A", 3) == 1);
    level[F98_SWITCH_BT] = true;
    run(300);
    assert(host == CONNECTION_HOST_BLUETOOTH && sent("\xA6\x31\xD7", 3) >= 2);
    tx_n = 0;
    hold(F98_BT2, 100);
    run(300);
    assert(sent("\xA6\x32\xD8", 3) >= 2 && sent("\xA6\x51\xF7", 3) == 0);
    hold(F98_BT2, 1500);
    run(300);
    assert(sent("\xA6\x51\xF7", 3) >= 2);
    assert(!bluetooth_is_connected());
    answer("\x5B\x32\x8D", 3);
    assert(bluetooth_is_connected());
    answer("\x5B\x23\x7E", 3);
    assert(bluetooth_is_connected());
    run(500); /* let the queue run dry */
    tx_n = 0;
    bluetooth_send_keyboard(&(report_keyboard_t){.mods = 2, .keys = {KC_A}});
    bluetooth_task();
    assert(tx_n == 10 && !memcmp(tx, "\xA1\x02\x00\x04\0\0\0\0\0\xA7", 10));
    answer("\x61\x0D\x0A", 3);
    run(50);
    assert(sent("\xA1\x02", 2) == 1); /* acknowledged: not repeated */
    for (int i = 0; i < 40; i++) /* overflow keeps the last state: all released */
        bluetooth_send_keyboard(&(report_keyboard_t){.keys = {i < 39 ? KC_A : 0}});
    tx_n = 0;
    run(5000);
    assert(sent("\xA1\0\0\0\0\0\0\0\0\xA1", 10) >= 1);
    level[F98_SWITCH_BT] = false;
    run(100);
    assert(host == CONNECTION_HOST_USB);

    test_link();
    test_radio_keeps_keys();
    test_slot_is_kept();
    test_screen_wakes_without_waiting();
    test_computer_sleep();
    test_drawing_in_strips();
    test_paused_game_keys();
    test_settings_block_grows();

    /* the dangerous keys need three seconds */
    hold(F98_RESET, 2500), hold(F98_BOOT, 2500);
    assert(!restarted && !booted);
    hold(F98_RESET, 3100), hold(F98_BOOT, 3100);
    assert(restarted == 1 && booted == 1);
    puts("test_port: ok");
    return 0;
}
