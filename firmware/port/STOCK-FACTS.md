# Stock firmware facts: AULA F98 Pro V2

Read by static analysis from the official firmware image with 16-bit checksum 59DF (256 KB, USB version 0101, the same as the owner's keyboard reports). Nothing here
was measured on a keyboard. Addresses are code addresses in that image. The image is AULA's and private:
it is not part of this project.

Confidence: **proven** = the code does exactly this. **likely** = one step of interpretation. **guess** = weak.
"Proven" is about the image; that your board matches the image is still an assumption until a pin is checked.
Pin names as in QMK: A = P0, B = P1, C = P2, D = P3.

## Proposed values for board_unknowns.h

| Group | Proposed | Confidence |
|---|---|---|
| `F98_CHIP` | `F98_CHIP_SN32F299` | likely (registers used fit; the marking is not visible in code) |
| `F98_BOOT_PADS_WORK` | leave open | the code cannot tell; B3 is never used by stock |
| `F98_STOCK_IMAGE` | owner's decision | an official image now exists, but returning to it is untested |
| `F98_ROW_PINS` | `{ B14, B15, B19, D19, A19, A18 }` | proven |
| `F98_COL_PINS` | `{ A4, A5, C0, C1, C2, C3, A6, A7, C4, C5, C6, C7, C14, C8, C9, A0, A1, A2 }` | proven |
| `F98_DIODES` | `COL2ROW` | proven |
| `F98_KEY_*` | table below | proven |
| `F98_KNOB_A`, `_B` | `D5`, `D6` | pins proven; which is A: guess, swap if volume runs backwards |
| `F98_KNOB_PULSES` | `2` | likely |
| `F98_KEY_KNOB` | `0, 17` | likely (cell proven, it sends Mute; no other cell is left for the knob) |
| `F98_LED_DRIVER` | `F98_LEDS_ON_MCU` | proven |
| `F98_LED_ROW_PINS` | `{ A11, B4, B5, A8, A9, D8, D9, D10, D11, D12, D13, D16, D17, D18, C10, C11, C12, C13 }` | proven (red, blue, green) |
| `F98_COL_PWM_EXTRA` | `{ A0, 1, 0, 0 }, { A1, 1, 1, 0 }, { A2, 1, 2, 0 }` | proven |
| `F98_LED_COL_ON`, `F98_LED_ROW_ON` | `0`, `1` | proven |
| `F98_LED_CELLS_MATCH_KEYS` | `1` | proven for all 95 keys |
| `F98_SIDE_LEDS` | `12` | likely (12 cells driven; the number of LEDs per cell is unknown) |
| `F98_CAPS_LED`, `F98_WINLOCK_LED` | `D15`, `B1` | proven, on = high |
| `F98_LCD` | `F98_LCD_ST7789` | likely (command set) |
| `F98_LCD_W`, `_H` | `240`, `135` | proven (full-screen drawing) |
| `F98_LCD_X0`, `_Y0`, `_MADCTL`, `_INVERT` | `40`, `52`, `0xA0`, `1` | proven |
| `F98_LCD_SPI`, `_SCK_MUX`, `_MOSI_MUX` | `0`, `3`, `3` | proven |
| `F98_LCD_CLKDIV` | `0` (24 MHz) | proven; starting with 2 stays sensible |
| `F98_LCD_CS`, `_DC`, `_RESET`, `_LIGHT`, `_LIGHT_ON` | `B8`, `D14`, `A17`, `A16`, `1` | proven |
| `F98_FLASH_CS` | `A13` | proven |
| `F98_SLOTS_START`, `_SIZE` (optional) | `0x740000`, `0x8C0000` | start proven, size likely (16 MB chip) |
| `F98_RADIO` | `F98_RADIO_CH582F` | protocol proven; which chip is fitted is unknown |
| `F98_RADIO_UART`, `_TX_MUX`, `_RX_MUX` | `2`, `3`, `3` | proven |
| `F98_SWITCH_BT`, `F98_SWITCH_24G` | `NO_PIN`, `NO_PIN` | proven that stock reads no such pin |
| `F98_BATTERY` | `F98_BATTERY_GAUGE`; until a driver exists `F98_BATTERY_NONE` | proven |
| `F98_CHARGING_PIN`, `F98_CHARGED_PIN` | `NO_PIN`, `NO_PIN` | likely; see Battery: B17 is active high, the port expects active low |
| `F98_RTC`, `_SDA`, `_SCL` | `F98_RTC_PCF8563`, `A15`, `A14` | pins and address proven, chip type likely |

These values were run through `tools/gen_keyboard.py` on a private copy. It refuses D5 and D6 for the knob
(see Knob). With that rule lifted it accepts all of them.

## Matrix cells (row, column)

| Row | Column: key |
|---|---|
| 0 | 0 Esc, 1-12 F1-F12, 13 Del, 17 knob push |
| 1 | 0 grave, 1-9 digits 1-9, 10 digit 0, 11 minus, 12 equal, 13 Backspace, 14 Num, 15 num /, 16 num *, 17 num - |
| 2 | 0 Tab, 1-10 Q W E R T Y U I O P, 11 [, 12 ], 13 backslash, 14 num 7, 15 num 8, 16 num 9, 17 num + |
| 3 | 0 Caps, 1-9 A S D F G H J K L, 10 ;, 11 ', 13 Enter, 14 num 4, 15 num 5, 16 num 6 |
| 4 | 0 left Shift, 2-8 Z X C V B N M, 9 comma, 10 dot, 11 /, 12 right Shift, 13 Up, 14 num 1, 15 num 2, 16 num 3 |
| 5 | 0 left Ctrl, 1 Win, 2 left Alt, 6 Space, 9 right Alt, 10 Fn, 11 right Ctrl, 12 Left, 13 Down, 14 Right, 15 num 0, 16 num dot, 17 num Enter |

Cells 3,12 and 4,1 belong to the two extra keys of an ISO layout, which this board does not have.
Evidence: key code table at 0x138A4 (8 bytes per column), compared by script with the 95 keys in
`f98control/core.py`: none missing, none double.

## Clock and start-up

- 48 MHz from the PLL (0x13266). Watchdog is used. SWD is switched off at the start of main (0x798), which
  frees D5 and D6. All proven.
- GPIO set-up at 0x12220: everything starts as input. Floating: B2, B14, B15, B16, B17, B19, A18, A19, D19.
  All others have the pull-up. Then outputs: LED rows low, columns high, indicators low, A14 and A15 high, A16 low.
- Pin mux at 0xA78, written once. All peripherals not listed in this file stay unmapped.

## Matrix scan

Scan code 0x37BE, 0x38A0, 0x38DA, called from the timer interrupt 0x5FEE. LED rows are switched off first
(0x5FC2). All columns low, one column high at a time, rows read as active high. The row inputs have no
internal pull, so the board must have pull-down resistors: do not switch pull-ups on for the rows.

## LEDs

- 21 row lines are switched high one after another (0x5CB2), 18 columns get PWM and are on while low
  (0x5B8C). Timer clock 2 MHz, 256 steps. A second copy of the scan at 0x12B0C runs while flash is erased.
- Stock scans all red rows, then green, then blue. Per key row the pins are in the table above.
- The 7th group is for the side lights: A3 red, B0 blue, B18 green. Cells: columns 0-5 and 12-17, always
  filled as two mirrored halves (0x649C, lists at 0x1479F and 0x147A6). Colour assignment of B0 and B18 is
  likely: it follows from the order of bytes in the colour table.
- LED number = 21 x row + column (table 0x13DA9). LED cell equals key cell for all 95 keys (checked by script).
- Stock scales red by 2/3 for white balance (0xB144).
- Indicators, on when high (0xB2A4, 0xB2F0, 0xB33C): Num Lock B13, Caps Lock D15, Scroll Lock C15, Win lock B1.
- Stock feeds C5 from timer 2 and C9 from timer 0; the port's own table uses timer 0 and timer 1. The chip offers both.

## Screen

- SPI0, mode 0, 8 bits, 24 MHz (0x1279C). SCK D0, MOSI D2, CS B8 active low, D/C D14 (low = command),
  reset A17 active low, backlight A16 as plain on/off (0xE2B6, 0xE2CA).
- Start-up at 0xE0E6: reset pulse, 11h, wait, pixel format 05h, inversion on (21h), porch, voltage and gamma
  values typical for an ST7789, 29h. Rotation is set at 0xE06E: MADCTL A0h with offsets 40 and 52.
- Sleep: command 10h and light off (0xE484). Wake: 11h and light on (0xE4A8).
- Pictures go from flash to screen by DMA (0xE3CE), 16 bits per pixel, high byte first. Text glyphs are in the chip's own flash.

## SPI flash

- SPI1, 24 MHz, mode 0 (0x128CC): SCK A12, MISO B10, MOSI B11, CS A13 active low. Commands 03h, 02h, 06h, 05h,
  20h (4 KB erase). 24-bit addresses. Proven.
- The chip type is never asked, so no size check exists. 16 MB is likely: exactly the 141 frames of the known
  limit fit into that size, while 8 MB would leave room for 12.

| Address | Content | Confidence |
|---|---|---|
| 0x000000-0x32FFFF | menu graphics, raw pixels, fixed addresses in code (0xE51C to 0xF35x) | proven |
| 0x330000 | built-in animation: 256 byte header, byte 0 = number of frames; frames from 0x330100. Up to 65 fit | proven |
| 0x740000 | uploaded pictures: one area, same format, frames from 0x740100, 64800 bytes each | proven |

- There is one picture area, no slots. An upload always starts at 0x740000 and overwrites the last one.
- Cable upload (command 72h, 0x424C and 0x3A88): each 4096 byte page erases its own 4 KB sector just before it
  is written. Nothing beyond the last page is erased. The wireless upload (0x5A8E, 0x5B10) writes 28 byte
  pieces and erases a sector when it reaches its start.
- **141 frames is right** if the chip has 16 MB: 141.6 frames fit between 0x740100 and the end, which is
  2231 pages. Stock checks neither the count nor the address. Past the end, the address would very likely wrap
  to 0 and destroy the menu graphics. The limit in `core.py` must stay.
- **Danger:** cable command 38h (0x4212) runs the same page writer from address 0, so it overwrites the menu
  graphics. F98 Control must never send it.

## Knob

- Contacts on D5 and D6, inputs with pull-up, read every timer tick with a 3 tick filter (0x20AE). Proven.
- One volume step for every two contact changes, so the knob rests with both open or both closed.
  Up: D5 changes first, then D6. Down: D6 first. Proven.
- These are the SWD pins. Two consequences: the port must switch SWD off before it can read the knob, and
  `gen_keyboard.py` must allow D5 and D6 for it. After that a debug probe works only in the ROM (BOOT held).
- For the SWD dump in PORTING.md step 4: in every second rest position the knob shorts both SWD lines to
  ground. If the probe finds nothing, turn the knob one click.
- Push: matrix key code 98h, sends Mute (0x2E42).
- B2 and A10, the AK820 knob pins, are only wake-up inputs here and look like leftovers.

## Radio

- UART2, TX B7, RX B6, 115200 baud nominal (115385), 8N1 (0x12A44). Proven.
- Same frames as the port uses: command byte, data, 8-bit sum. Out (0x440C): A1 keys (8 bytes), A2 all-key report
  (14), A3 media (2), A6 mode (1). Answer `61 0D 0A`. In (0x4812-0x48F4): 5A = lock LEDs, 5B = state (21h, 22h, 23h, 31h, 32h, 33h).
- Different from the port: stock ignores 5C and gets no battery level from the module. It sends the level **to**
  the module with A7 (1 byte, percent), so that the computer can show it. A9 sends the Bluetooth name.
- Mode bytes seen after A6: 11h USB, 30h 2.4 GHz, 31h onward Bluetooth, 51h pairing, 55h before sleep.
- The connection is chosen with keys and stored. No slide switch is read; B12 is unused and B13 is the Num LED.
- An nRF24-style driver in the image (0x4ADC-0x5588) is never called. Its pins mean nothing.

## Battery, charging, clock chip

- Bit-banged I2C, SDA A15, SCL A14 (0x12E5C-0x13114), shared by two chips. The ADC is never used.
- Battery gauge at 7-bit address 0x63 (0x8E1C). Registers: 02h/03h voltage in 312.5 uV steps, 04h/05h charge,
  06h temperature (half degrees, minus 40). This fits a CellWise CW2017 (likely). Stock shows charge x 100 / 81,
  at most 100 (0x12158).
- Level steps on screen: above 95, 75, 50, 25, 5 percent (0x49A4).
- B17 is the only charger input that is read (0x2040, filtered). High shows the charging or plugged-in icon instead of the
  level. Whether it means "charging" or "cable present" is unknown. B16 is set floating like B17 but never read.
- Clock chip at 7-bit address 0x51, time in registers 02h to 08h, BCD (0x8C00, 0x8D9C): PCF8563 type.

## Settings in the chip's own flash

Pages of 1 KB, erase 0x12560, which refuses addresses below 0x8000.

| Page | Content |
|---|---|
| 0x7000, 0x7400 | factory values, copied to 0x8000 and 0x8400 by the reset (0x1E00) |
| 0x8000, 0x8400, 0x8800 | main settings, connection, lighting |
| 0x9000 | Win lock, sleep time, key response |
| 0x9400, 0xAC00 | key assignments, Fn layer |
| 0x9800, 0x9C00 | lighting record; per-key light data (likely) |
| 0xA000 onward | macros |

A new firmware does not need to keep them. The first flash of the port erases them.

## Pins that must not be driven wrongly

- No power latch was found: every output of the stock firmware is listed in this file.
- B3 is BOOT, D7 is reset, D5 and D6 are the knob and SWD. Never outputs.
- B17 and B16: charger side, inputs without pull. The port must not drive them.
- A13 must stay high whenever the flash is not used on purpose.
- LED rows high together with columns low, without scanning, puts full current through the LEDs. Rows go low
  before anything stops the timers (stock does this before sleep and flash erase).
- B9, B12, B16, and B2 and A10 except for wake-up, are unused.

## Still unknown

| What | How to find out |
|---|---|
| Whether this board matches the image | compare the checksum the ROM reports with 59DF; check two or three pins with a meter |
| BOOT pads, chip markings (main, flash, radio, gauge) | look at the open board |
| Flash size | marking, or read the ID with a clip |
| B17: charging or cable present | meter on the pin: plug in with a full battery |
| Knob direction | first test of stage 3 |
| Timer 5 output 1, a dimmer that stock sets up (0x78B0) | pin not identified; probably unconnected |

## Contradictions with existing files

- `board_unknowns.h` leads: knob B2/A10 or A2/A3 (is D5/D6), Win lock C15 (is B1; C15 is Scroll Lock), charging LED
  B18 (is a side-light row), switch B12/B13 (none), battery from the radio (is a gauge chip), and A3 as a
  column (is a side-light row).
- `PORTING.md` step 4 and `FIRMWARE-FEASIBILITY.md` say no official image was found. One exists now.
- `tools/gen_keyboard.py` forbids D5 and D6.
- `f98_radio.c` waits for battery level 5C, which stock never uses, and never sends A7.
