/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Glue between QMK and F98 OS: pins at start-up, keys, knob, settings, status.
 * The raw HID clock packet is the one of the AK820 Pro port by Fernando Birra
 * (GPL-2.0-or-later). */
#include "f98prov2.h"

#include <string.h>

#include "bootloader.h"
#include "connection.h"
#include "eeconfig.h"
#include "f98_data.h"
#include "f98_link.h"
#include "f98_os.h"
#include "raw_hid.h"
#include "usb_main.h"

#define LONG_MS 600
#define PAIR_MS 1000
#define DANGER_MS 3000 /* reset and bootloader keys */
#define TICK_MS 5

/* The core's current values; Fn shortcuts change them too. */
static uint8_t settings[F98_SET_COUNT];

static struct {
    uint8_t conn; /* F98_CONN_* */
    uint8_t slot; /* the last Bluetooth slot, F98_CONN_BT1 to BT3; also kept on cable */
    uint8_t unused[6];
} port_save;
/* The core's block comes last: it can grow without moving anything. */
#define CORE_AT sizeof port_save
#define CORE_BYTES (EECONFIG_KB_DATA_SIZE - CORE_AT)
_Static_assert(F98_SAVE_SIZE <= CORE_BYTES, "enlarge EECONFIG_KB_DATA_SIZE");

static bool capture, asleep;

/* ---- Pins at start-up ----------------------------------------------------- */

static void out(pin_t pin, bool level)
{
    if (pin == NO_PIN)
        return;
    gpio_write_pin(pin, level); /* level first, so that the pin never glitches */
    gpio_set_pin_output(pin);
    gpio_write_pin(pin, level);
}

/* Runs before anything else and in every stage: LEDs and backlight off, both
 * SPI devices deselected. An LED row left on by accident gets full current. */
void early_hardware_init_post(void)
{
    static const pin_t led_rows[] = F98_LED_ROW_PINS;
    for (unsigned i = 0; i < sizeof led_rows / sizeof led_rows[0]; i++)
        out(led_rows[i], !F98_LED_ROW_ON);
    out(F98_LCD_LIGHT, !F98_LCD_LIGHT_ON);
    out(F98_LCD_CS, true);
    out(F98_FLASH_CS, true);
    out(F98_WINLOCK_LED, false);

    SN_PFPA->SPI_b.SCK0 = F98_LCD_SCK_MUX;
    SN_PFPA->SPI_b.MOSI0 = F98_LCD_MOSI_MUX;
#if F98_HAS_RADIO
    SN_PFPA->UART_b.UTXD2 = F98_RADIO_TX_MUX;
    SN_PFPA->UART_b.URXD2 = F98_RADIO_RX_MUX;
#endif
}

static void input_pullup(pin_t pin)
{
    if (pin != NO_PIN)
        gpio_set_pin_input_high(pin);
}

/* Everything dark, then into the ROM. */
static void enter_bootloader(void)
{
#if F98_HAS_LIGHT
    rgb_matrix_set_suspend_state(true);
#endif
    f98_lcd_light(false);
    wait_ms(50);
    reset_keyboard();
}

/* ---- Connection ------------------------------------------------------------ */

/* The slide switch, if there is one, decides between cable, 2.4 GHz and Bluetooth;
 * the keys then only pick the Bluetooth slot. */
static uint8_t allowed(uint8_t conn)
{
    if (F98_SWITCH_BT == NO_PIN && F98_SWITCH_24G == NO_PIN)
        return conn;
    if (F98_SWITCH_BT != NO_PIN && gpio_read_pin(F98_SWITCH_BT))
        return conn >= F98_CONN_BT1 ? conn : port_save.slot;
    if (F98_SWITCH_24G != NO_PIN && gpio_read_pin(F98_SWITCH_24G))
        return F98_CONN_24G;
    return F98_CONN_USB;
}

static uint8_t conn_now;

static void use_connection(uint8_t conn)
{
#if F98_HAS_RADIO
    conn_now = conn;
    clear_keyboard(); /* release everything on the old host */
    f98_radio_select(conn);
    /* The module serves 2.4 GHz over the same link, so both count as Bluetooth. */
    connection_set_host_noeeprom(conn == F98_CONN_USB ? CONNECTION_HOST_USB : CONNECTION_HOST_BLUETOOTH);
#endif
}

static void choose_connection(uint8_t conn)
{
    conn = allowed(conn);
    uint8_t slot = conn >= F98_CONN_BT1 ? conn : port_save.slot;
    if (port_save.conn != conn || port_save.slot != slot) {
        port_save.conn = conn;
        port_save.slot = slot;
        eeconfig_update_kb_datablock(&port_save, 0, sizeof port_save);
    }
    if (conn != conn_now)
        use_connection(conn);
}

/* ---- What the core asks for ------------------------------------------------- */

uint32_t f98_hal_millis(void) { return timer_read32(); }

uint32_t f98_hal_entropy(void) { return SysTick->VAL ^ (timer_read32() << 12) ^ (last_input_activity_elapsed() << 4); }

void f98_hal_status(f98_status_t *st)
{
    led_t led = host_keyboard_led_state();
    f98_clock_get(st);
    st->conn = conn_now;
    st->battery = f98_radio_battery();
    st->charging = F98_CHARGING_PIN != NO_PIN && !gpio_read_pin(F98_CHARGING_PIN) &&
                   (F98_CHARGED_PIN == NO_PIN || gpio_read_pin(F98_CHARGED_PIN));
    st->locks = (led.caps_lock ? F98_LOCK_CAPS : 0) | (led.num_lock ? F98_LOCK_NUM : 0) |
                (keymap_config.no_gui ? F98_LOCK_WIN : 0);
}

void f98_hal_set(f98_setting_t key, uint8_t value)
{
    settings[key] = value;
    switch (key) {
    case F98_SET_EFFECT:
    case F98_SET_BRIGHTNESS:
    case F98_SET_SPEED:
    case F98_SET_COLOR:
    case F98_SET_DIRECTION: f98_light_set(settings); break;
    case F98_SET_OS_MODE:
        default_layer_set((layer_state_t)1 << (value ? F98_MAC : F98_WIN));
        if (value)
            keymap_config.no_gui = false; /* a Mac needs its Command key */
        break;
    /* F98_SET_SLEEP is read by sleep_task(). F98_SET_SCREEN has no effect: the
     * backlight pin of the related boards has no hardware PWM. */
    default: break;
    }
}

uint8_t f98_hal_get(f98_setting_t key, uint8_t current)
{
#if F98_LINK_SLOTS
    if (key == F98_SET_SLOT)
        return f98_slots_hal_get(&settings[key]);
#endif
    return settings[key];
}

void f98_hal_capture_keys(bool on) { capture = on; }

#if !F98_LINK_SLOTS
/* Pictures would come from the SPI flash. Where the stock firmware keeps them on
 * this board is unknown, so there are no slots until board_unknowns.h names a part
 * of the chip that may be overwritten. Then slots/f98_slots_hal.c has these. */
uint8_t f98_hal_slot_count(void) { return 0; }
bool f98_hal_slot_start(uint8_t slot) { return false; }
void f98_hal_slot_stop(void) {}
#endif

bool f98_hal_load(uint8_t *data, size_t size)
{
    return size <= CORE_BYTES && eeconfig_is_kb_datablock_valid() &&
           eeconfig_read_kb_datablock(data, CORE_AT, size) == size;
}

void f98_hal_save(const uint8_t *data, size_t size)
{
    if (size <= CORE_BYTES)
        eeconfig_update_kb_datablock(data, CORE_AT, size);
}

void f98_hal_factory_reset(void)
{
    keymap_config.raw = 0;
    keymap_config.nkro = true;
    eeconfig_update_keymap(&keymap_config);
    port_save.conn = F98_CONN_COUNT; /* so that the first slot gets stored */
    port_save.slot = F98_CONN_BT1;
    choose_connection(F98_CONN_USB);
}

/* ---- Computer asleep ----------------------------------------------------------- */

/* QMK's own suspend loop is not built when Bluetooth is on, so the port looks for
 * itself. On a radio connection the state of the cable does not matter. */
static bool computer_asleep(void) { return conn_now == F98_CONN_USB && USB_DRIVER.state == USB_SUSPENDED; }

/* QMK turns the lights on when the bus wakes up, also if they were off for lack of
 * typing. */
void suspend_wakeup_init_kb(void)
{
#if F98_HAS_LIGHT
    rgb_matrix_set_suspend_state(asleep);
#endif
    suspend_wakeup_init_user();
}

/* ---- Keys -------------------------------------------------------------------- */

static struct {
    uint16_t key; /* a key that does something when held */
    uint32_t since;
    bool done;
} held;

static void change(f98_setting_t key, int step, bool wrap)
{
    int count = f98_value_count(key), value = settings[key] + step;
    if (value < 0)
        value = wrap ? count - 1 : 0;
    if (value >= count)
        value = wrap ? 0 : count - 1;
    f98_hal_set(key, (uint8_t)value); /* the core notices and stores it */
}

static void knob_push(bool down)
{
    if (down) {
        held.key = F98_KNOB;
        held.since = timer_read32();
        held.done = false;
    } else if (held.key == F98_KNOB) {
        held.key = 0;
        if (!held.done && !(F98_HAS_SCREEN && f98_os_event(F98_IN_KNOB_PRESS, true)))
            tap_code(KC_MUTE);
    }
}

#ifdef ENCODER_ENABLE
bool encoder_update_kb(uint8_t index, bool clockwise)
{
    if (encoder_update_user(index, clockwise) &&
        !(F98_HAS_SCREEN && f98_os_event(clockwise ? F98_IN_KNOB_RIGHT : F98_IN_KNOB_LEFT, true)))
        tap_code(clockwise ? KC_VOLU : KC_VOLD);
    return false;
}
#endif

static void held_task(void)
{
    if (!held.key || held.done)
        return;
    uint32_t ms = timer_elapsed32(held.since);
    if (held.key == F98_KNOB) {
        if (ms < LONG_MS)
            return;
        if (F98_HAS_SCREEN)
            f98_os_event(F98_IN_KNOB_LONG, true);
    } else if (held.key == F98_RESET || held.key == F98_BOOT) {
        if (ms < DANGER_MS)
            return;
        if (held.key == F98_BOOT) {
            enter_bootloader();
        } else {
            eeconfig_init();
            soft_reset_keyboard();
        }
    } else {
        if (ms < PAIR_MS)
            return;
        f98_radio_pair();
    }
    held.done = true;
}

/* The keys a game or menu uses. Returns F98_IN_COUNT for all others. */
static f98_input_t game_key(uint16_t keycode)
{
    switch (keycode) {
    case KC_UP: return F98_IN_UP;
    case KC_DOWN: return F98_IN_DOWN;
    case KC_LEFT: return F98_IN_LEFT;
    case KC_RIGHT: return F98_IN_RIGHT;
    case KC_ENTER: return F98_IN_ENTER;
    case KC_ESCAPE: return F98_IN_ESC;
    case KC_SPACE: return F98_IN_SPACE;
    default: return F98_IN_COUNT;
    }
}

bool process_record_kb(uint16_t keycode, keyrecord_t *record)
{
    static uint16_t taken; /* keys whose press went to the core */
    bool down = record->event.pressed;

    if (down && computer_asleep() && (USB_DRIVER.status & USB_GETSTATUS_REMOTE_WAKEUP_ENABLED))
        usbWakeupHost(&USB_DRIVER);
    if (!process_record_user(keycode, record))
        return false;

    f98_input_t in = game_key(keycode);
    if (in != F98_IN_COUNT) {
        uint16_t bit = 1u << in;
        if (down ? !capture : !(taken & bit))
            return true; /* also the release of a key the computer saw pressed */
        taken = down ? taken | bit : taken & ~bit;
        f98_os_event(in, down);
        return false;
    }
    if (keycode < F98_KNOB || keycode > F98_BOOT)
        return true;

    switch (keycode) {
    case F98_KNOB: knob_push(down); return false;
    case F98_24G:
    case F98_BT1:
    case F98_BT2:
    case F98_BT3:
        if (down)
            choose_connection(F98_CONN_24G + (keycode - F98_24G));
        break; /* and hold to pair */
    case F98_RESET:
    case F98_BOOT: break;
    default:
        if (!down)
            return false;
        switch (keycode) {
        case F98_FX_NEXT: change(F98_SET_EFFECT, 1, true); break;
        case F98_FX_PREV: change(F98_SET_EFFECT, -1, true); break;
        case F98_COLOR: change(F98_SET_COLOR, 1, true); break;
        case F98_LIGHT_UP: change(F98_SET_BRIGHTNESS, 1, false); break;
        case F98_LIGHT_DOWN: change(F98_SET_BRIGHTNESS, -1, false); break;
        case F98_FASTER: change(F98_SET_SPEED, 1, false); break;
        case F98_SLOWER: change(F98_SET_SPEED, -1, false); break;
        case F98_TURN: change(F98_SET_DIRECTION, 1, true); break;
        case F98_OS_WIN: f98_hal_set(F98_SET_OS_MODE, 0); break;
        case F98_OS_MAC: f98_hal_set(F98_SET_OS_MODE, 1); break;
        case F98_USB: choose_connection(F98_CONN_USB); break;
        default: break;
        }
        return false;
    }
    held.key = down ? keycode : 0;
    held.since = timer_read32();
    held.done = false;
    return false;
}

/* ---- Reports from the computer -------------------------------------------------- */

bool f98_link_send(const uint8_t *data)
{
    raw_hid_send((uint8_t *)data, F98_LINK_REPORT);
    return true;
}

bool f98_link_set_time(uint16_t year, uint8_t month, uint8_t day, uint8_t hour, uint8_t minute, uint8_t second)
{
    return f98_clock_set(year, month, day, hour, minute, second);
}

/* QMK calls this from its main loop. F98 Control's reports are described in
 * link/PROTOCOL.md; besides those there is the clock packet of the AK820 Pro port:
 * 07 10 01, then year - 2000, month, day, weekday, hour, minute, second. The
 * answer is the same packet, with FF first if it was refused. */
void raw_hid_receive(uint8_t *data, uint8_t length)
{
    if (length && data[0] == F98_LINK_MAGIC) {
        f98_link_receive(data, length);
        return;
    }
    bool ok = length >= 10 && data[0] == 0x07 && data[1] == 0x10 && data[2] == 0x01 &&
              f98_clock_set(2000 + data[3], data[4], data[5], data[7], data[8], data[9]);
    if (!ok)
        data[0] = 0xFF;
    raw_hid_send(data, length);
}

/* ---- Main loop -------------------------------------------------------------------- */

void keyboard_post_init_kb(void)
{
    input_pullup(F98_CHARGING_PIN);
    input_pullup(F98_CHARGED_PIN);
#ifdef F98_KNOB_PIN
    input_pullup(F98_KNOB_PIN);
#endif
    if (F98_SWITCH_BT != NO_PIN)
        gpio_set_pin_input(F98_SWITCH_BT);
    if (F98_SWITCH_24G != NO_PIN)
        gpio_set_pin_input(F98_SWITCH_24G);

    if (eeconfig_is_kb_datablock_valid())
        eeconfig_read_kb_datablock(&port_save, 0, sizeof port_save);
    if (port_save.conn >= F98_CONN_COUNT)
        port_save.conn = F98_CONN_USB;
    if (port_save.slot < F98_CONN_BT1 || port_save.slot >= F98_CONN_COUNT)
        port_save.slot = F98_CONN_BT1;
    f98_clock_init();
    use_connection(allowed(port_save.conn));
#if F98_LINK_SLOTS
    f98_slots_hal_init();
#endif
    f98_link_init();

    if (F98_HAS_SCREEN) {
        f98_lcd_init();
        f98_os_init(); /* loads the settings and applies them */
    } else {
        for (int i = 0; i < F98_SET_COUNT; i++)
            f98_hal_set(i, f98_settings[i].initial);
    }
    keyboard_post_init_user();
}

static void sleep_task(void)
{
    static const uint8_t minutes[] = {0, 1, 5, 30}; /* F98_SET_SLEEP */
    uint8_t choice = settings[F98_SET_SLEEP];
    uint32_t limit = choice < sizeof minutes ? minutes[choice] * 60000u : 0;
    bool sleep = computer_asleep() || (limit && last_input_activity_elapsed() >= limit);
    if (sleep == asleep)
        return;
    asleep = sleep;
#if F98_HAS_LIGHT
    rgb_matrix_set_suspend_state(sleep);
#endif
    if (F98_HAS_SCREEN)
        f98_lcd_sleep(sleep);
}

void housekeeping_task_kb(void)
{
    static uint32_t last;
    bool due = timer_elapsed32(last) >= TICK_MS;
    if (due) {
        last = timer_read32();
#ifdef F98_KNOB_PIN
        static bool was, down;
        bool now = !gpio_read_pin(F98_KNOB_PIN);
        if (now == was && now != down) { /* same twice in a row: settled */
            down = now;
            knob_push(down);
        }
        was = now;
#endif
        held_task();
        sleep_task();
        if (allowed(port_save.conn) != conn_now && F98_HAS_RADIO)
            choose_connection(port_save.conn); /* the slide switch was moved */
        if (F98_WINLOCK_LED != NO_PIN)
            gpio_write_pin(F98_WINLOCK_LED, keymap_config.no_gui && !asleep);
#if F98_HAS_LIGHT
        f98_light_task();
#endif
    }
    f98_link_task();
    /* One strip in each pass, so that keys and radio get their turn in between. */
    if (F98_HAS_SCREEN && f98_lcd_task()) {
        static bool lit;
        if (due || f98_os_busy())
            f98_os_tick();
        if (!lit && !f98_os_busy()) { /* the first picture is complete */
            lit = true;
            f98_lcd_light(true);
        }
#if F98_LINK_SLOTS
        f98_slots_hal_task();
#endif
    }
    housekeeping_task_user();
}
