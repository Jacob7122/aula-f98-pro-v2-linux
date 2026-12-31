/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Serial link to a CH582F radio module, as QMK's custom Bluetooth driver.
 * Written from the protocol notes and timing of the AK820 Pro port by Fernando
 * Birra (github.com/fpb/ajazz-ak820-pro, GPL-2.0, docs/CH582F_PROTOCOL.md).
 *
 * Out: command, data, sum. In: 5A leds, 5B state, 5C battery, each with a sum,
 * and the acknowledgement 61 0D 0A, which answers every frame in both directions.
 * Never send A7: it drops the link. */
#include "f98prov2.h"

#if F98_HAS_RADIO

#include <string.h>

#include "bluetooth.h"
#include "hal.h"

#define QUEUE 24
#define MODE_ROOM 4 /* places only mode frames may take */
#define ACK_MS 10
#define TRIES 9
#define SELECT_MS 500   /* the module starts later than we do */
#define BATTERY_MS 5000

enum { CMD_KEYS = 0xA1, CMD_MEDIA = 0xA3, CMD_MODE = 0xA6 };
enum { MODE_24G = 0x30, MODE_BT1 = 0x31, MODE_PAIR_24G = 0x35, MODE_PAIR = 0x51, MODE_BATTERY = 0x53 };

static struct {
    uint8_t length, data[10];
} queue[QUEUE];
static uint8_t head, count, tries;
/* What is held down now. `lost` means that a frame of this kind got no answer or no
 * place in the queue, so the module may still hold an old state. */
static struct state {
    uint8_t command, length, data[8];
    bool lost;
} keys = {.command = CMD_KEYS, .length = 8}, media = {.command = CMD_MEDIA, .length = 2};
static uint32_t sent_at, selected_at, battery_at;
static uint8_t conn, battery = F98_BATTERY_UNKNOWN, leds;
static bool alive, connected;

static void send(uint8_t command, const uint8_t *data, uint8_t n)
{
    /* When full, the newest frame gives way. That is always another mode frame. */
    uint8_t slot = (head + (count < QUEUE ? count : QUEUE - 1)) % QUEUE, sum = command;
    queue[slot].data[0] = command;
    for (uint8_t i = 0; i < n; i++) {
        queue[slot].data[1 + i] = data[i];
        sum += data[i];
    }
    queue[slot].data[1 + n] = sum;
    queue[slot].length = n + 2;
    if (count < QUEUE)
        count++;
}

static void send_mode(uint8_t mode) { send(CMD_MODE, &mode, 1); }

static void send_state(struct state *s)
{
    s->lost = count >= QUEUE - MODE_ROOM;
    if (!s->lost)
        send(s->command, s->data, s->length);
}

static void drop_first(bool answered)
{
    if (!count)
        return;
    if (!answered && queue[head].data[0] == CMD_KEYS)
        keys.lost = true;
    if (!answered && queue[head].data[0] == CMD_MEDIA)
        media.lost = true;
    head = (head + 1) % QUEUE;
    count--;
    tries = 0;
}

static void transmit(void)
{
    /* Repeated until it is answered: a lost release would leave a key stuck. */
    if (!count && keys.lost)
        send_state(&keys);
    if (!count && media.lost)
        send_state(&media);
    if (!count || (tries && timer_elapsed32(sent_at) < ACK_MS))
        return;
    if (tries >= TRIES) {
        drop_first(false);
        return;
    }
    sdWrite(&F98_RADIO_DRIVER, queue[head].data, queue[head].length);
    sent_at = timer_read32();
    tries++;
}

static void receive(uint8_t byte)
{
    static uint8_t w[3]; /* the last three bytes: finds the frames after lost bytes */
    w[0] = w[1];
    w[1] = w[2];
    w[2] = byte;

    if (w[0] == 0x61 && w[1] == 0x0D && w[2] == 0x0A) {
        alive = true;
        if (tries)
            drop_first(true);
    } else if (w[0] >= 0x5A && w[0] <= 0x5C && w[2] == (uint8_t)(w[0] + w[1])) {
        alive = true;
        if (w[0] == 0x5A) {
            leds = w[1] < 0x20 ? w[1] : 0;
        } else {
            if (w[0] == 0x5C)
                battery = w[1] <= 100 ? w[1] : F98_BATTERY_UNKNOWN;
            else if (w[1] == 0x32)
                connected = true;
            else if (w[1] != 0x23) /* 23: idle, says nothing about the link */
                connected = false;
            sdWrite(&F98_RADIO_DRIVER, (const uint8_t *)"\x61\x0D\x0A", 3);
        }
    } else {
        return;
    }
    memset(w, 0, sizeof w);
}

static void select_mode(void)
{
    selected_at = timer_read32();
    if (conn != F98_CONN_USB)
        send_mode(conn == F98_CONN_24G ? MODE_24G : MODE_BT1 + (conn - F98_CONN_BT1));
}

void f98_radio_select(uint8_t new_conn)
{
    conn = new_conn;
    connected = false;
    leds = 0;
    select_mode();
    select_mode(); /* the stock firmware sends it twice */
}

void f98_radio_pair(void)
{
    if (conn == F98_CONN_USB)
        return;
    connected = false;
    uint8_t mode = conn == F98_CONN_24G ? MODE_PAIR_24G : MODE_PAIR;
    send_mode(mode);
    send_mode(mode);
}

uint8_t f98_radio_battery(void) { return F98_BATTERY == F98_BATTERY_FROM_RADIO ? battery : F98_BATTERY_UNKNOWN; }

/* ---- QMK's side ------------------------------------------------------------------ */

void bluetooth_init(void)
{
    static const SerialConfig config = {
        .speed = 115200,
        .UART_WordLength = 3, /* 8 bits */
        .UART_StopBits = 0,   /* one */
        .UART_Parity = 0,
        .UART_FIFOControl = 0,
        .UART_AutoBaudControl = 0,
        .UART_Oversampling = 16,
        .UART_HalfDuplexMode = 0,
    };
    sdStart(&F98_RADIO_DRIVER, &config);
}

void bluetooth_task(void)
{
    for (int i = 0; i < 64; i++) {
        msg_t byte = sdGetTimeout(&F98_RADIO_DRIVER, TIME_IMMEDIATE);
        if (byte < 0)
            break;
        receive((uint8_t)byte);
    }
    if (!alive && conn != F98_CONN_USB && timer_elapsed32(selected_at) >= SELECT_MS)
        select_mode();
    if (F98_BATTERY == F98_BATTERY_FROM_RADIO && !count && !keys.lost && !media.lost &&
        timer_elapsed32(battery_at) >= BATTERY_MS) {
        battery_at = timer_read32();
        send_mode(MODE_BATTERY);
    }
    transmit();
}

bool bluetooth_is_connected(void) { return connected; }
bool bluetooth_can_send_nkro(void) { return false; }
uint8_t bluetooth_keyboard_leds(void) { return leds; }

void bluetooth_send_keyboard(report_keyboard_t *report)
{
    keys.data[0] = report->mods;
    memcpy(keys.data + 2, report->keys, 6);
    send_state(&keys);
}

void bluetooth_send_consumer(uint16_t usage)
{
    media.data[0] = usage;
    media.data[1] = usage >> 8;
    send_state(&media);
}

#else

void f98_radio_select(uint8_t conn) {}
void f98_radio_pair(void) {}
uint8_t f98_radio_battery(void) { return F98_BATTERY_UNKNOWN; }

#endif
