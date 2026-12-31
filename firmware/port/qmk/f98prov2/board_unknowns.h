/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Everything about the F98 Pro V2 circuit board that is NOT KNOWN.
 *
 * No F98 Pro V2 has been opened for this project. Each item below is a
 * commented-out #define marked UNKNOWN. While any of them is missing, the
 * #error lines at the end stop every build, so no image can be made.
 *
 * To fill one in: read or measure it on YOUR board as described in PORTING.md
 * (the step is named at each group), remove the comment marks and enter the
 * value. "Lead" lines say what other keyboards use. They tell you where to put
 * the probe first. They are not answers: do not copy one without a measurement.
 *
 * Pin names are QMK's: A = P0, B = P1, C = P2, D = P3, so P1.14 is B14.
 * Only preprocessor lines belong in this file.
 *
 * Sources of the leads:
 *   AK820  Ajazz AK820 Pro   github.com/fpb/ajazz-ak820-pro and
 *                            github.com/fpb/qmk_firmware (ak820pro-lcd-flash)
 *   JD     the same board    github.com/jdlien/ak820-pro docs/sn32f299.md
 *   GK600  MSI GK600         github.com/konstantinsartinin/gk600-firmware-re
 *   F75    AULA F75 Max      github.com/elibosley/aula-f75-max
 *   F108   AULA F108 Pro     github.com/mantikafasi/aula-f108-pro-patched-firmware
 */
#ifndef F98_BOARD_UNKNOWNS_H
#define F98_BOARD_UNKNOWNS_H

/* Values for the choices below. */
#define F98_CHIP_SN32F299 1 /* marked HFD80CP100 or SN32F299, ROM says SN32F29x */
#define F98_STOCK_IMAGE_SAVED 1 /* own dump, read twice, checksum equals the ROM's */
#define F98_STOCK_IMAGE_GIVEN_UP 2 /* the owner accepts that stock cannot come back */
#define F98_LEDS_ON_MCU 1 /* LEDs driven by the MCU through transistors */
#define F98_LCD_ST7789 1
#define F98_LCD_OTHER_DCS 2 /* another MIPI DCS controller; needs F98_LCD_EXTRA_INIT */
#define F98_RADIO_NONE 0
#define F98_RADIO_CH582F 1 /* 115200 baud, frames A1/A3/A6 out and 5A/5B/5C in */
#define F98_BATTERY_NONE 0
#define F98_BATTERY_FROM_RADIO 1 /* poll A6 53, reply 5C */
#define F98_BATTERY_GAUGE 2 /* I2C gauge chip; its driver is not written */
#define F98_RTC_NONE 0
#define F98_RTC_PCF8563 1 /* PCF8563, D8563F and clones, I2C address 0x51 */

/* ---- 1. Before anything is written: PORTING.md steps 1-4 ----------------- */

/* UNKNOWN: the main chip. Marking AND the ROM's answer (step 3) agree?
 * Lead: AK820, GK600: HFD80CP100. F98 Pro V3: the updater's file name says so. */
/* #define F98_CHIP F98_CHIP_SN32F299 */

/* UNKNOWN: BOOT pads. 1 only after shorting them has brought up 0c45:7140.
 * Lead: AK820 under the space bar, F75 under the 8-pin SPI flash. The pad is
 * chip pin 74, P1.3 (JD). */
/* #define F98_BOOT_PADS_WORK 1 */

/* UNKNOWN: is there a way back? F98_STOCK_IMAGE_SAVED or ..._GIVEN_UP. */
/* #define F98_STOCK_IMAGE ... */

/* ---- 2. Key matrix: PORTING.md step 5 ------------------------------------ */

/* UNKNOWN: row and column pins, in the order the F98_KEY_ numbers use.
 * Lead: rows B14, B15, B19, D19, A19, A18 (AK820, GK600).
 * Lead: columns A4 A5 C0 C1 C2 C3 A6 A7 C4 C5 C6 C7 C14 C8 C9 (AK820, 15 keys
 * wide), and A0 as the 16th (GK600). 95 keys in 6 rows need at least 16. */
/* #define F98_ROW_PINS { ... } */
/* #define F98_COL_PINS { ... } */

/* UNKNOWN: which way current flows through a pressed key, COL2ROW or ROW2COL.
 * Lead: COL2ROW, from column to row. The AK820 firmware pulls a row low and reads
 * the columns; the F75 firmware drives a column high and reads the rows. Both fit
 * the same diode, but a drawing in the AK820 notes shows the opposite. */
/* #define F98_DIODES COL2ROW */

/* UNKNOWN: where each key sits, as "row, column", counted from 0 in the pin
 * lists above. Names follow docs/PROTOCOL.md section 3. The tool in
 * tools/gen_keyboard.py rejects a cell used twice or out of range. */
/* row 0 */
/* #define F98_KEY_ESC r, c */
/* #define F98_KEY_F1 r, c */
/* #define F98_KEY_F2 r, c */
/* #define F98_KEY_F3 r, c */
/* #define F98_KEY_F4 r, c */
/* #define F98_KEY_F5 r, c */
/* #define F98_KEY_F6 r, c */
/* #define F98_KEY_F7 r, c */
/* #define F98_KEY_F8 r, c */
/* #define F98_KEY_F9 r, c */
/* #define F98_KEY_F10 r, c */
/* #define F98_KEY_F11 r, c */
/* #define F98_KEY_F12 r, c */
/* #define F98_KEY_DEL r, c */
/* row 1 */
/* #define F98_KEY_GRAVE r, c */
/* #define F98_KEY_1 r, c */
/* #define F98_KEY_2 r, c */
/* #define F98_KEY_3 r, c */
/* #define F98_KEY_4 r, c */
/* #define F98_KEY_5 r, c */
/* #define F98_KEY_6 r, c */
/* #define F98_KEY_7 r, c */
/* #define F98_KEY_8 r, c */
/* #define F98_KEY_9 r, c */
/* #define F98_KEY_0 r, c */
/* #define F98_KEY_MINUS r, c */
/* #define F98_KEY_EQUAL r, c */
/* #define F98_KEY_BSPC r, c */
/* #define F98_KEY_NUM r, c */
/* #define F98_KEY_PSLS r, c */
/* #define F98_KEY_PAST r, c */
/* #define F98_KEY_PMNS r, c */
/* row 2 */
/* #define F98_KEY_TAB r, c */
/* #define F98_KEY_Q r, c */
/* #define F98_KEY_W r, c */
/* #define F98_KEY_E r, c */
/* #define F98_KEY_R r, c */
/* #define F98_KEY_T r, c */
/* #define F98_KEY_Y r, c */
/* #define F98_KEY_U r, c */
/* #define F98_KEY_I r, c */
/* #define F98_KEY_O r, c */
/* #define F98_KEY_P r, c */
/* #define F98_KEY_LBRC r, c */
/* #define F98_KEY_RBRC r, c */
/* #define F98_KEY_BSLS r, c */
/* #define F98_KEY_P7 r, c */
/* #define F98_KEY_P8 r, c */
/* #define F98_KEY_P9 r, c */
/* #define F98_KEY_PPLS r, c */
/* row 3 */
/* #define F98_KEY_CAPS r, c */
/* #define F98_KEY_A r, c */
/* #define F98_KEY_S r, c */
/* #define F98_KEY_D r, c */
/* #define F98_KEY_F r, c */
/* #define F98_KEY_G r, c */
/* #define F98_KEY_H r, c */
/* #define F98_KEY_J r, c */
/* #define F98_KEY_K r, c */
/* #define F98_KEY_L r, c */
/* #define F98_KEY_SCLN r, c */
/* #define F98_KEY_QUOT r, c */
/* #define F98_KEY_ENT r, c */
/* #define F98_KEY_P4 r, c */
/* #define F98_KEY_P5 r, c */
/* #define F98_KEY_P6 r, c */
/* row 4 */
/* #define F98_KEY_LSFT r, c */
/* #define F98_KEY_Z r, c */
/* #define F98_KEY_X r, c */
/* #define F98_KEY_C r, c */
/* #define F98_KEY_V r, c */
/* #define F98_KEY_B r, c */
/* #define F98_KEY_N r, c */
/* #define F98_KEY_M r, c */
/* #define F98_KEY_COMM r, c */
/* #define F98_KEY_DOT r, c */
/* #define F98_KEY_SLSH r, c */
/* #define F98_KEY_RSFT r, c */
/* #define F98_KEY_UP r, c */
/* #define F98_KEY_P1 r, c */
/* #define F98_KEY_P2 r, c */
/* #define F98_KEY_P3 r, c */
/* #define F98_KEY_PENT r, c */
/* row 5 */
/* #define F98_KEY_LCTL r, c */
/* #define F98_KEY_LGUI r, c */
/* #define F98_KEY_LALT r, c */
/* #define F98_KEY_SPC r, c */
/* #define F98_KEY_RALT r, c */
/* #define F98_KEY_FN r, c */
/* #define F98_KEY_RCTL r, c */
/* #define F98_KEY_LEFT r, c */
/* #define F98_KEY_DOWN r, c */
/* #define F98_KEY_RIGHT r, c */
/* #define F98_KEY_P0 r, c */
/* #define F98_KEY_PDOT r, c */

/* ---- 3. Knob: PORTING.md step 6 ------------------------------------------ */

/* UNKNOWN: the two rotation pins and the pulses per click (1, 2 or 4).
 * Lead: B2 and A10, 2 per click (AK820); A2 and A3, 4 per click (F75). */
/* #define F98_KNOB_A ... */
/* #define F98_KNOB_B ... */
/* #define F98_KNOB_PULSES ... */

/* UNKNOWN: the push switch: either a matrix cell (define F98_KEY_KNOB) or its
 * own pin, low when pressed (define F98_KNOB_PIN).
 * Lead: a matrix cell, row 0 of the last column (AK820; F75 also in the matrix). */
/* #define F98_KEY_KNOB r, c */
/* #define F98_KNOB_PIN ... */

/* ---- 4. Lighting: PORTING.md step 7 -------------------------------------- */

/* UNKNOWN: who drives the LEDs. Lead: the MCU itself (AK820, F75). If there is
 * a separate LED driver chip, this port needs other code. */
/* #define F98_LED_DRIVER F98_LEDS_ON_MCU */

/* UNKNOWN: the LED row pins, three for each key row, in the order red, blue,
 * green and key row 0 first. The stock colour order is unknown too: check each
 * pin with a single colour. Lead: A11 B4 B5, A8 A9 D8, D9 D10 D11, D12 D13 D16,
 * D17 D18 C10, C11 C12 C13 (AK820). */
/* #define F98_LED_ROW_PINS { ... } */

/* UNKNOWN: the PWM output behind each column pin that is not one of the AK820's
 * fifteen (those are known chip facts, listed in tools/gen_keyboard.py). A 95 key
 * board needs at least one more, so expect to need this. From the SN32F299
 * manual p. 86-94, one group per pin: timer (0, 1 or 2), channel, bits to set in
 * that timer's PFPA register. Example of the form: { X9, 1, 3, 0x0000 }
 * gen_keyboard.py names the pins it is missing. Lead: A0 to A3 look like timer 1
 * channels 0 to 3; that is a guess from the numbering of A4 to A7. */
/* #define F98_COL_PWM_EXTRA { pin, timer, channel, bits }, ... */

/* UNKNOWN: levels that switch an LED on: 0 = low, 1 = high.
 * Lead: columns 0 (PNP), rows 1 (NPN) (AK820). */
/* #define F98_LED_COL_ON ... */
/* #define F98_LED_ROW_ON ... */

/* UNKNOWN: 1 if every key's LED uses the same row and column as its switch.
 * Lead: yes on AK820. The driver cannot handle anything else. */
/* #define F98_LED_CELLS_MATCH_KEYS 1 */

/* UNKNOWN: number of side-light LEDs (0 = none). Shops list side lights for the
 * F98 Pro. This port leaves them dark. */
/* #define F98_SIDE_LEDS ... */

/* UNKNOWN: separate indicator LEDs, on when high; NO_PIN if the board has none.
 * Lead: Caps D15, Win lock C15, charging B18 (AK820). */
/* #define F98_CAPS_LED ... */
/* #define F98_WINLOCK_LED ... */

/* ---- 5. Screen: PORTING.md step 8 ---------------------------------------- */

/* UNKNOWN: controller. Lead: ST7789 (F108, same 1.14 inch size); GC9107 on the
 * 128x128 AK820; ST7735S on the 160x96 GK600. */
/* #define F98_LCD F98_LCD_ST7789 */

/* UNKNOWN: visible size in pixels as mounted. Lead: 240 x 135 (F108). */
/* #define F98_LCD_W ... */
/* #define F98_LCD_H ... */

/* UNKNOWN: position of the visible area in the controller's memory, rotation
 * (command 0x36) and inversion (1 = command 0x21). These differ even within one
 * keyboard model (AK820 v1 and v2 panels). Lead: offsets 40 and 52, inversion
 * on (F108, landscape). */
/* #define F98_LCD_X0 ... */
/* #define F98_LCD_Y0 ... */
/* #define F98_LCD_MADCTL ... */
/* #define F98_LCD_INVERT ... */

/* UNKNOWN: SPI unit (this port is written for 0) and the pin-mux codes, 0-3, of
 * SCK0 and MOSI0 (manual p. 86-94). Lead: codes 3 and 3 = P3.0 and P3.2 (AK820,
 * F75). */
/* #define F98_LCD_SPI ... */
/* #define F98_LCD_SCK_MUX ... */
/* #define F98_LCD_MOSI_MUX ... */

/* UNKNOWN: SPI clock divider: 48 MHz / (2 * n + 2). Start with 2 (8 MHz).
 * Lead: 0 on AK820, 2 on F75. */
/* #define F98_LCD_CLKDIV ... */

/* UNKNOWN: control pins, and the level that lights the backlight.
 * Lead: CS B8, D/C D14, reset A17, backlight A16 (AK820, F75, F108 agree);
 * backlight on = high. */
/* #define F98_LCD_CS ... */
/* #define F98_LCD_DC ... */
/* #define F98_LCD_RESET ... */
/* #define F98_LCD_LIGHT ... */
/* #define F98_LCD_LIGHT_ON ... */

/* ---- 6. SPI flash with the stock pictures: PORTING.md step 8 ------------- */

/* UNKNOWN: chip select. The port only holds it high, so that the stock pictures
 * are never touched. Lead: A13 (AK820, F75, F108, GK600). */
/* #define F98_FLASH_CS ... */

/* Optional, not needed for a build: the part of the flash chip for pictures sent with
 * F98 Control, in bytes and whole sectors of 4096. Whatever is there gets overwritten,
 * so only after the whole chip has been saved to a file. The port then also has to
 * provide f98_chip_read, _program, _erase and _busy of link/f98_link.h. */
/* #define F98_SLOTS_START ... */
/* #define F98_SLOTS_SIZE ... */

/* ---- 7. Radio: PORTING.md step 9 ----------------------------------------- */

/* UNKNOWN: radio module and its protocol. F98_RADIO_CH582F only if the chip is
 * marked so AND a capture shows those frames; AULA used two Bluetooth chips in
 * the F98 Pro. Lead: CH582F (AK820, GK600). */
/* #define F98_RADIO ... */

/* UNKNOWN: serial unit (this port is written for UART2) and the pin-mux codes
 * of UTXD2 and URXD2. Lead: codes 3 and 3 = P1.7 and P1.6 (AK820).
 * Any number will do if F98_RADIO is F98_RADIO_NONE. */
/* #define F98_RADIO_UART ... */
/* #define F98_RADIO_TX_MUX ... */
/* #define F98_RADIO_RX_MUX ... */

/* UNKNOWN: slide switch for the connection, both pins high-active, or NO_PIN
 * twice if the mode is chosen with keys only.
 * Lead: Bluetooth B12, 2.4 GHz B13 (AK820). */
/* #define F98_SWITCH_BT ... */
/* #define F98_SWITCH_24G ... */

/* ---- 8. Battery and clock chip: PORTING.md step 9 ------------------------ */

/* UNKNOWN: where the battery level comes from. Lead: the radio module (AK820),
 * a gauge chip at I2C 0x63 (F75). */
/* #define F98_BATTERY ... */

/* UNKNOWN: charger outputs, low-active, or NO_PIN. Lead: charging B16, full B17
 * (AK820). */
/* #define F98_CHARGING_PIN ... */
/* #define F98_CHARGED_PIN ... */

/* UNKNOWN: clock chip and its I2C pins (NO_PIN twice if there is none).
 * Lead: PCF8563 type, SDA A15, SCL A14 (AK820, GK600, F108 has the chip). */
/* #define F98_RTC ... */
/* #define F98_RTC_SDA ... */
/* #define F98_RTC_SCL ... */

/* ========================================================================= */
/* Checks. Leave these alone: they are what keeps a half-known board from
 * getting an image. tools/gen_keyboard.py checks pins and numbers as well. */

/* The preprocessor takes any unknown word for 0. These find out whether a value
 * really is that digit: HIGH becomes F98_DIGIT_HIGH, which does not exist. */
#define F98_DIGIT_0 1
#define F98_DIGIT_1 2
#define F98_DIGIT_2 4
#define F98_DIGIT_3 8
#define F98_DIGIT_4 16
#define F98_JOIN(a, b) a##b
#define F98_DIGIT(value) F98_JOIN(F98_DIGIT_, value)
#define F98_IS_BIT(value) (F98_DIGIT(value) & 3)  /* 0 or 1 */
#define F98_IS_MUX(value) (F98_DIGIT(value) & 15) /* 0 to 3 */

#ifndef F98_CHIP
#error "UNKNOWN: F98_CHIP. Read the chip and ask its ROM first (PORTING.md step 3)"
#elif F98_CHIP != F98_CHIP_SN32F299
#error "This port is only for the SN32F299 / HFD80CP100"
#endif
#ifndef F98_BOOT_PADS_WORK
#error "UNKNOWN: F98_BOOT_PADS_WORK (PORTING.md step 3)"
#elif F98_BOOT_PADS_WORK != 1
#error "Without working BOOT pads a bad image cannot be replaced"
#endif
#ifndef F98_STOCK_IMAGE
#error "UNKNOWN: F98_STOCK_IMAGE (PORTING.md step 4)"
#elif F98_STOCK_IMAGE != F98_STOCK_IMAGE_SAVED && F98_STOCK_IMAGE != F98_STOCK_IMAGE_GIVEN_UP
#error "F98_STOCK_IMAGE is F98_STOCK_IMAGE_SAVED or F98_STOCK_IMAGE_GIVEN_UP"
#endif

#if !defined(F98_ROW_PINS) || !defined(F98_COL_PINS)
#error "UNKNOWN: F98_ROW_PINS, F98_COL_PINS"
#endif
#ifndef F98_DIODES
#error "UNKNOWN: F98_DIODES"
#endif
#if !defined(F98_KEY_ESC) || !defined(F98_KEY_F1) || !defined(F98_KEY_F2) || !defined(F98_KEY_F3) || !defined(F98_KEY_F4) || !defined(F98_KEY_F5) || !defined(F98_KEY_F6) || !defined(F98_KEY_F7) || !defined(F98_KEY_F8) || !defined(F98_KEY_F9) || !defined(F98_KEY_F10) || !defined(F98_KEY_F11) || !defined(F98_KEY_F12) || !defined(F98_KEY_DEL)
#error "UNKNOWN: matrix cells of row 0, Esc to Delete"
#endif
#if !defined(F98_KEY_GRAVE) || !defined(F98_KEY_1) || !defined(F98_KEY_2) || !defined(F98_KEY_3) || !defined(F98_KEY_4) || !defined(F98_KEY_5) || !defined(F98_KEY_6) || !defined(F98_KEY_7) || !defined(F98_KEY_8) || !defined(F98_KEY_9) || !defined(F98_KEY_0) || !defined(F98_KEY_MINUS) || !defined(F98_KEY_EQUAL) || !defined(F98_KEY_BSPC) || !defined(F98_KEY_NUM) || !defined(F98_KEY_PSLS) || !defined(F98_KEY_PAST) || !defined(F98_KEY_PMNS)
#error "UNKNOWN: matrix cells of row 1, ` to keypad -"
#endif
#if !defined(F98_KEY_TAB) || !defined(F98_KEY_Q) || !defined(F98_KEY_W) || !defined(F98_KEY_E) || !defined(F98_KEY_R) || !defined(F98_KEY_T) || !defined(F98_KEY_Y) || !defined(F98_KEY_U) || !defined(F98_KEY_I) || !defined(F98_KEY_O) || !defined(F98_KEY_P) || !defined(F98_KEY_LBRC) || !defined(F98_KEY_RBRC) || !defined(F98_KEY_BSLS) || !defined(F98_KEY_P7) || !defined(F98_KEY_P8) || !defined(F98_KEY_P9) || !defined(F98_KEY_PPLS)
#error "UNKNOWN: matrix cells of row 2, Tab to keypad +"
#endif
#if !defined(F98_KEY_CAPS) || !defined(F98_KEY_A) || !defined(F98_KEY_S) || !defined(F98_KEY_D) || !defined(F98_KEY_F) || !defined(F98_KEY_G) || !defined(F98_KEY_H) || !defined(F98_KEY_J) || !defined(F98_KEY_K) || !defined(F98_KEY_L) || !defined(F98_KEY_SCLN) || !defined(F98_KEY_QUOT) || !defined(F98_KEY_ENT) || !defined(F98_KEY_P4) || !defined(F98_KEY_P5) || !defined(F98_KEY_P6)
#error "UNKNOWN: matrix cells of row 3, Caps to keypad 6"
#endif
#if !defined(F98_KEY_LSFT) || !defined(F98_KEY_Z) || !defined(F98_KEY_X) || !defined(F98_KEY_C) || !defined(F98_KEY_V) || !defined(F98_KEY_B) || !defined(F98_KEY_N) || !defined(F98_KEY_M) || !defined(F98_KEY_COMM) || !defined(F98_KEY_DOT) || !defined(F98_KEY_SLSH) || !defined(F98_KEY_RSFT) || !defined(F98_KEY_UP) || !defined(F98_KEY_P1) || !defined(F98_KEY_P2) || !defined(F98_KEY_P3) || !defined(F98_KEY_PENT)
#error "UNKNOWN: matrix cells of row 4, Shift to keypad Enter"
#endif
#if !defined(F98_KEY_LCTL) || !defined(F98_KEY_LGUI) || !defined(F98_KEY_LALT) || !defined(F98_KEY_SPC) || !defined(F98_KEY_RALT) || !defined(F98_KEY_FN) || !defined(F98_KEY_RCTL) || !defined(F98_KEY_LEFT) || !defined(F98_KEY_DOWN) || !defined(F98_KEY_RIGHT) || !defined(F98_KEY_P0) || !defined(F98_KEY_PDOT)
#error "UNKNOWN: matrix cells of row 5, Ctrl to keypad ."
#endif

#if !defined(F98_KNOB_A) || !defined(F98_KNOB_B) || !defined(F98_KNOB_PULSES)
#error "UNKNOWN: F98_KNOB_A, F98_KNOB_B, F98_KNOB_PULSES"
#elif !(F98_DIGIT(F98_KNOB_PULSES) & (2 | 4 | 16))
#error "F98_KNOB_PULSES is 1, 2 or 4"
#endif
#if !defined(F98_KEY_KNOB) && !defined(F98_KNOB_PIN)
#error "UNKNOWN: knob push switch, F98_KEY_KNOB or F98_KNOB_PIN"
#elif defined(F98_KEY_KNOB) && defined(F98_KNOB_PIN)
#error "The knob push switch is either F98_KEY_KNOB or F98_KNOB_PIN, not both"
#endif

#ifndef F98_LED_DRIVER
#error "UNKNOWN: F98_LED_DRIVER"
#elif F98_LED_DRIVER != F98_LEDS_ON_MCU
#error "No code here for a separate LED driver chip"
#endif
#if !defined(F98_LED_ROW_PINS) || !defined(F98_LED_COL_ON) || !defined(F98_LED_ROW_ON)
#error "UNKNOWN: F98_LED_ROW_PINS, F98_LED_COL_ON, F98_LED_ROW_ON"
#elif !F98_IS_BIT(F98_LED_COL_ON) || !F98_IS_BIT(F98_LED_ROW_ON)
#error "F98_LED_COL_ON and F98_LED_ROW_ON are 0 (low) or 1 (high)"
#endif
#ifndef F98_LED_CELLS_MATCH_KEYS
#error "UNKNOWN: F98_LED_CELLS_MATCH_KEYS"
#elif F98_LED_CELLS_MATCH_KEYS != 1
#error "QMK's sn32f2xx driver needs each LED on its key's row and column"
#endif
#ifndef F98_SIDE_LEDS
#error "UNKNOWN: F98_SIDE_LEDS"
#endif
#if !defined(F98_CAPS_LED) || !defined(F98_WINLOCK_LED)
#error "UNKNOWN: F98_CAPS_LED, F98_WINLOCK_LED"
#endif

#ifndef F98_LCD
#error "UNKNOWN: F98_LCD (screen controller)"
#elif F98_LCD != F98_LCD_ST7789 && F98_LCD != F98_LCD_OTHER_DCS
#error "F98_LCD is F98_LCD_ST7789 or F98_LCD_OTHER_DCS"
#elif F98_LCD == F98_LCD_OTHER_DCS && !defined(F98_LCD_EXTRA_INIT)
#error "F98_LCD_OTHER_DCS needs F98_LCD_EXTRA_INIT: command, delay ms, count, data..."
#endif
#if !defined(F98_LCD_W) || !defined(F98_LCD_H)
#error "UNKNOWN: F98_LCD_W, F98_LCD_H"
#endif
#if !defined(F98_LCD_X0) || !defined(F98_LCD_Y0) || !defined(F98_LCD_MADCTL) || !defined(F98_LCD_INVERT)
#error "UNKNOWN: F98_LCD_X0, F98_LCD_Y0, F98_LCD_MADCTL, F98_LCD_INVERT"
#elif !F98_IS_BIT(F98_LCD_INVERT)
#error "F98_LCD_INVERT is 0 or 1"
#endif
#if !defined(F98_LCD_SPI) || !defined(F98_LCD_SCK_MUX) || !defined(F98_LCD_MOSI_MUX) || !defined(F98_LCD_CLKDIV)
#error "UNKNOWN: F98_LCD_SPI, F98_LCD_SCK_MUX, F98_LCD_MOSI_MUX, F98_LCD_CLKDIV"
#elif !(F98_DIGIT(F98_LCD_SPI) & 1)
#error "f98_lcd.c is written for SPI unit 0"
#elif !F98_IS_MUX(F98_LCD_SCK_MUX) || !F98_IS_MUX(F98_LCD_MOSI_MUX)
#error "F98_LCD_SCK_MUX and F98_LCD_MOSI_MUX are 0 to 3"
#endif
#if !defined(F98_LCD_CS) || !defined(F98_LCD_DC) || !defined(F98_LCD_RESET) || !defined(F98_LCD_LIGHT) || !defined(F98_LCD_LIGHT_ON)
#error "UNKNOWN: F98_LCD_CS, F98_LCD_DC, F98_LCD_RESET, F98_LCD_LIGHT, F98_LCD_LIGHT_ON"
#elif !F98_IS_BIT(F98_LCD_LIGHT_ON)
#error "F98_LCD_LIGHT_ON is 0 (low) or 1 (high)"
#endif
#ifndef F98_FLASH_CS
#error "UNKNOWN: F98_FLASH_CS"
#endif

#ifndef F98_RADIO
#error "UNKNOWN: F98_RADIO"
#elif !F98_IS_BIT(F98_RADIO)
#error "F98_RADIO is F98_RADIO_NONE or F98_RADIO_CH582F"
#endif
#if !defined(F98_RADIO_UART) || !defined(F98_RADIO_TX_MUX) || !defined(F98_RADIO_RX_MUX)
#error "UNKNOWN: F98_RADIO_UART, F98_RADIO_TX_MUX, F98_RADIO_RX_MUX"
#elif F98_RADIO != F98_RADIO_NONE && F98_RADIO_UART != 2
#error "f98_radio.c is written for UART2"
#elif F98_RADIO != F98_RADIO_NONE && (!F98_IS_MUX(F98_RADIO_TX_MUX) || !F98_IS_MUX(F98_RADIO_RX_MUX))
#error "F98_RADIO_TX_MUX and F98_RADIO_RX_MUX are 0 to 3"
#endif
#if !defined(F98_SWITCH_BT) || !defined(F98_SWITCH_24G)
#error "UNKNOWN: F98_SWITCH_BT, F98_SWITCH_24G"
#endif

#ifndef F98_BATTERY
#error "UNKNOWN: F98_BATTERY"
#elif !(F98_DIGIT(F98_BATTERY) & 7)
#error "F98_BATTERY is F98_BATTERY_NONE, F98_BATTERY_FROM_RADIO or F98_BATTERY_GAUGE"
#elif F98_BATTERY == F98_BATTERY_GAUGE
#error "The gauge chip's driver is not written yet; F75 Max battery.c is the model"
#elif F98_BATTERY == F98_BATTERY_FROM_RADIO && F98_RADIO == F98_RADIO_NONE
#error "F98_BATTERY_FROM_RADIO needs a radio"
#endif
#if !defined(F98_CHARGING_PIN) || !defined(F98_CHARGED_PIN)
#error "UNKNOWN: F98_CHARGING_PIN, F98_CHARGED_PIN"
#endif
#if !defined(F98_RTC) || !defined(F98_RTC_SDA) || !defined(F98_RTC_SCL)
#error "UNKNOWN: F98_RTC, F98_RTC_SDA, F98_RTC_SCL"
#elif !F98_IS_BIT(F98_RTC)
#error "F98_RTC is F98_RTC_NONE or F98_RTC_PCF8563"
#endif

#endif
