# F98 OS on the AULA F98 Pro V2: from a closed keyboard to a running port

> **Update, 2026-12-31. This replaces older statements below.**
> - The official V2 image was found (16-bit sum `59DF`), and nearly all pins were read from it: see
>   [STOCK-FACTS.md](STOCK-FACTS.md). The values are not yet entered in `board_unknowns.h`, and nothing was measured on a board.
> - The knob sits on D5/D6, which are also the debug pins (SWD). `gen_keyboard.py` still rejects them, and the port must turn SWD off.
> - The battery level comes from a gauge chip on I2C (0x63), not from the radio. There is no driver for it here yet.
> - The stock firmware reads no mode switch. The Win lock LED is on B1. B18 and A3 are side-light rows.
> - The recommended way to get F98 OS onto the keyboard is now a patch of the stock firmware, not this port:
>   see [FLASHING-PLAN.md](../FLASHING-PLAN.md).

The code is written and passes its checks on a PC. It has never run on a keyboard. No image can be
built yet, because nobody has read this board: `qmk/f98prov2/board_unknowns.h` lists what is
missing, and every open entry is a compile error.

The order matters. The stock firmware is the best source for the screen, radio and colour facts,
and **the first flash erases it for good**. So do steps 1 to 9 with the stock firmware still on the
chip, and flash in step 10.

Each fact goes into `board_unknowns.h`. The "Lead" lines there say where other keyboards have the
signal. Use them to decide where to measure first, never as the answer.

## Rules that prevent a dead keyboard

No rule removes the risk. Two boards with this chip are reported dead after a flash (step 10), so flash
only a keyboard you can afford to lose.

1. No flash before step 3 (BOOT pads work, code option is `0xFFFF`) and step 4 (stock image saved, or its
   loss accepted).
2. The battery stays unplugged from step 1 until stage 5 of step 10: for every measurement and recording, and
   whenever a debugger or a BOOT short is connected. Do not probe a powered board with a continuity tester.
3. The chip's option word at `0x1FFF2000` decides whether it can be flashed again:
   - Never write the upper half as CS1, CS2 or CS3 (`0x5A5A`, `0xA5A5`, `0x55AA`).
   - Never clear bit 2 (`BOOTPINEN`, the BOOT pads) or bit 0 (`BLEN`, the bootloader). Leave the
     whole lower half at `0xFFFF`.
   - Do not write it by hand at all, with any tool. Flashing a protected chip with SonixFlasherC writes it
     once, to unprotected (CS0), and that erases the whole chip. The only permitted write is the one
     `sonix208` (step 3) makes, after it has read `0xFFFF` as the lower half.
4. **Never flash with SonixFlasherC 3.x.** Versions 3.0.0 and 3.1.0 never read the lower half from the chip.
   On a protected chip they write `0x0000` there, which clears `BLEN` and `BOOTPINEN` and may close the
   bootloader for good. Their `-i` always prints `Code option: 0x0000`, whatever the chip holds. Version
   2.0.8 reads the value and writes the same one back.
   This comes from reading the source of the three versions. What the chip's ROM really does with these
   values has not been tested.
5. Use only the three programs of step 3, with only the options shown there. Never use `-j` (jumploader),
   `-o` (offset), `-k` (skips a check) or `-r` (sends reboot commands to stock firmware).
6. Do not use a web flasher or an updater meant for another model, not even an F98 Pro V3.
7. In OpenOCD never run an unlock, mass-erase or flash-write command.

## Tools

Screwdriver and plastic picks, multimeter with continuity and diode mode, tweezers, a phone with a
macro mode. For steps 8 and 9: a logic analyser with 8 channels at 24 MS/s or more. For step 4: an
ST-Link V2 or another SWD probe, and thin wire.

## Step 1: open it

1. Switch to wired mode, pull the cable, open the case. **Unplug the battery** before anything else.
2. Wait ten seconds. Look for cables between the board and the screen or knob before you lift it.

## Step 2: photos

Straight from above, in focus, bright light from the side, chip markings readable. Take each once
more with the light from the other side.

| # | Photo | Read off it |
|---|---|---|
| 1 | Whole board, back | position of all parts; board name, revision and date |
| 2 | Whole board, front, a few keycaps off | LED type, one LED per key or more, side lights |
| 3 | Main chip, close | marking (expected `HFD80CP100` or `SN32F299`), pin 1 dot, 80 pins |
| 4 | Around the main chip, all four sides | test pads: `BOOT`, `GND`, `RST`, `SWDIO`, `SWCLK`, `3V3` |
| 5 | Under the space bar and beside the 8-pin flash chip | the two BOOT pads |
| 6 | Radio module, close | marking (`CH582F` or another), pads, any version code |
| 7 | 8-pin chips, close | the SPI flash (`25Q...`); a clock chip (`8563`); a charger |
| 8 | Battery connector and the small parts around it | charger, gauge chip, divider resistors |
| 9 | Screen, both sides, and its cable and connector | panel code, number of contacts, contact 1 |
| 10 | Knob from below | number of contacts, small board or not |
| 11 | Rows of small 3-pin and 6-pin parts | the LED transistors; or a driver chip (then stop, see step 7) |
| 12 | Label under the keyboard | model, FCC ID, position or batch code (AULA changed the Bluetooth chip) |

If the main chip has another marking, **stop**. This port is for one chip only.

## Step 3: confirm the chip and the BOOT pads (writes nothing)

1. Find BOOT with the meter, battery and USB unplugged. On the SN32F299 it is pin 74 (P1.3). The
   other pad of the pair must be connected to ground. If a pair fits only one of these, it is not the BOOT pair.
2. Battery still unplugged. Hold the two pads together with tweezers, plug in USB, wait two seconds,
   then let go. The pin is only read at power-on.
3. `lsusb` must show `0c45:7140`. The keyboard is dark and types nothing in this state. That is
   normal and does not mean it is broken.
4. Get three programs from the [SonixFlasherC](https://github.com/SonixQMK/SonixFlasherC) source. Rename them
   as shown and remove any other `sonixflasher`, so that no command can start the wrong one.
   - `sonix-info`: version 3.1.0 as it is. **Only for `-i`**; its `-f` is the dangerous one of rule 4.
   - `sonix208-read`: version 2.0.8 with one added line, so that it stops after reading the code option.
     Without it, 2.0.8 goes on to erase the chip a few seconds later, even if the file to flash is unusable:

         sed '/Expected: 0x%04X Received/a exit(received_code_option == 0xFFFF ? 0 : 1);' -i sonixflasher.c

   - `sonix208`: a fresh copy of version 2.0.8 with another added line, so that it stops by itself if the
     value is a different one:

         sed '/Expected: 0x%04X Received/a if (received_code_option != 0xFFFF) exit(1);' -i sonixflasher.c

   Look at the changed place in both before `make`: the new line must follow the `printf` in
   `sn32_check_isp_code_option`.
5. Ask the ROM. Neither command writes to the flash or the option word:

       sonix-info -v 0c45/7140 -i
       sonix208-read -v 0c45/7140 -f /dev/null

   From the first, write down the chip (must be SN32F29x), the security level and the checksum, and ignore
   its code option. The second must say **`Received: 0xFFFF`**. With any other value, or none, **stop: do not
   flash this keyboard**.
6. Pull USB. With the battery unplugged this is a full power-off, and the stock firmware starts next
   time. With the battery connected, a replug alone is not enough.

If `0c45:7140` never appears, **do not flash by any other route**. At least one AK820 Pro owner on a
newer stock version reported that the pads did not work at all. If it does appear, that shows the pads work
now. It does not promise that they will after a flash (step 10).

Fill in `F98_CHIP` and `F98_BOOT_PADS_WORK`.

## Step 4: the way back

The USB bootloader cannot read the flash. No official stock image for the F98 Pro V2 was found. So
without a dump of your own, the first flash permanently costs you:

- the stock firmware, with its screen menus, its lighting effects and the AULA software support
- the option to return, sell or repair the keyboard in its original state
- the only working reference if the port gets the screen, radio or colours wrong
- your stored macros and key changes

The pictures and GIFs in the separate SPI flash are not touched, but this port cannot show them.
Cable typing is the part most likely to work soon. **Wireless may never work** if the radio module
is not a CH582F.

A dump is possible on related boards, even with read protection CS1 (shown on an MSI GK600 with this
chip; see [gk600-firmware-re](https://github.com/konstantinsartinin/gk600-firmware-re)). It has not
been tried on an F98. In outline:

1. Battery unplugged. Connect the probe to GND, SWDIO (P3.5, pin 55) and SWCLK (P3.6, pin 58). Do
   **not** connect its 3.3 V; the keyboard is powered by USB. Hold BOOT to ground at power-on, so that
   the chip waits in its ROM.
2. Protection makes direct memory reads return zero. The GK600 method runs a very small program in RAM
   that loads flash words into registers, and reads the registers. Follow its notes exactly.
3. Read all 256 KB **twice** and compare. Then add up the 16-bit halfwords. The low 16 bits must equal the checksum from
   step 3. Only then is it a backup. Keep two copies.
4. Separately, read the SPI flash with a clip or on a test socket if you want the stock pictures back
   some day.

The dump is AULA's code. Keep it for yourself and do not publish it.

Fill in `F98_STOCK_IMAGE`: `F98_STOCK_IMAGE_SAVED` only if the checksum matched, otherwise
`F98_STOCK_IMAGE_GIVEN_UP`, and only if the owner has read this list and said so.

## Step 5: key matrix

Everything unplugged, meter on continuity. Make a table: key, pad A net, pad B net.

1. Start at the switch of Esc. Each switch has one side on a column line and one side on a small diode,
   and the diode leads to a row line. Follow both to the nearest chip pin.
2. Use the pin table in the SN32F299 datasheet to turn a pin number into a port name. Then
   P0 = A, P1 = B, P2 = C, P3 = D, so P1.14 is `B14`. Count pins from the dot, twice.
3. Find all keys on the same row line, then all on the same column line. 95 keys on 6 rows need at
   least 16 columns.
4. Diode mode gives the direction. Hold a key down, red probe on its column line, black probe on its row
   line. A reading of roughly 0.2 to 0.8 V means current flows from column to row: `COL2ROW`. If only the
   swapped probes give one, it is `ROW2COL`. Repeat on three keys. Do not go by drawings: published AK820
   notes contradict each other here. The driver works only with `COL2ROW`. If yours is `ROW2COL`, stop and
   report it.
5. Enter the pins, `F98_DIODES` and the 95 `F98_KEY_` cells. Run `./build.sh`: it finds cells used twice,
   pins with two jobs, and pins that must not be used.
6. If it says "PWM output unknown" for a column pin, look the pin up in the SN32F299 manual, p. 86-94, and
   fill in `F98_COL_PWM_EXTRA`.

## Step 6: knob

Three contacts on one side are A, ground, B; two on the other side are the push switch. Follow A and B to the
chip. Follow the switch: either to a row and column (`F98_KEY_KNOB`) or to a pin of its own
(`F98_KNOB_PIN`). Turn it one click with the meter on A: one contact change per click usually means 2 or 4
pulses; step 10 settles it (`F98_KNOB_PULSES`).

## Step 7: LEDs

1. Follow one key's LED. It has a common contact and three colour contacts. If they go through
   transistors to the main chip: `F98_LEDS_ON_MCU`. If they go to a driver chip, stop: this port has
   no code for that. Send photo 11.
2. The common contacts should be on the key columns, through one transistor each. Compare three keys
   far apart. If every LED uses its key's row and column, `F98_LED_CELLS_MATCH_KEYS` is 1.
3. The three colours of each key row end at three chip pins, 18 in all. Find the colour with the
   meter in diode mode on the bare LED: it glows faintly. Enter them as red, blue, green, row 0 first.
4. Transistor type, from its marking: a PNP or P-channel column switch is on when the pin is low
   (`F98_LED_COL_ON` 0), an NPN or N-channel row switch is on when the pin is high (`F98_LED_ROW_ON` 1).
   **A wrong level here means full current through LEDs at start.** Check two of each.
5. Count side lights (`F98_SIDE_LEDS`) and follow separate Caps and Win-lock LEDs, if there are any.

## Step 8: screen and SPI flash

Unpowered, with the meter: find SCK, MOSI, CS, D/C and RESET from the screen connector to the chip, and
the backlight contact through its transistor. Find CS of the 8-pin flash (its pin 1). In the manual,
p. 86-94, look up which mux code puts `SCK0` and `MOSI0` on the pins you found.

Then record the start-up of the stock firmware with the logic analyser on SCK, MOSI, CS, D/C, RESET and the
backlight. **The battery stays unplugged**; the cable powers the board. Attach the wires with the cable pulled
too, then plug it in. Pull it again before you move a wire. If the board does not start without its battery, do
without this recording. Decode as SPI:

| Bytes with D/C low | Followed by | Entry |
|---|---|---|
| `04`, or the panel code of photo 9 | | `F98_LCD` |
| `36` | 1 byte | `F98_LCD_MADCTL` |
| `21` or `20` | | `F98_LCD_INVERT` 1 or 0 |
| `2A` | first and last column | `F98_LCD_X0`; width = last - first + 1, for a full picture |
| `2B` | first and last row | `F98_LCD_Y0` and the height |
| all others before `29` | | keep the recording; for `F98_LCD_EXTRA_INIT` if needed |

Without a recording, these four can only be found by trial in stage 4, one reflash per attempt.
Start `F98_LCD_CLKDIV` at 2.

## Step 9: radio, battery, clock

1. Unpowered, follow the radio module's two serial lines, the mode slide switch, the charger's status outputs and,
   if there is a clock chip, its SDA and SCL.
2. Battery still unplugged, wires attached before the cable is plugged in, as in step 8: with the stock
   firmware running from the cable, record both serial lines at 115200 baud, 8N1, while you: start in
   Bluetooth, type A, turn the knob, press Caps Lock, change the slot, pair, and start in 2.4 GHz mode.
   Save every recording. **This cannot be repeated after the first flash.**
3. Typing A should send `A1 00 00 04 00 00 00 00 00 A5`, and every frame should be answered with
   `61 0D 0A`. Only then enter `F98_RADIO_CH582F`. If the frames differ, enter `F98_RADIO_NONE`; the
   keyboard then works by cable only.
4. `A6 53` followed by `5C`, a percentage and a sum means `F98_BATTERY_FROM_RADIO`. If there is a gauge chip
   instead, enter `F98_BATTERY_NONE` for now: the screen then shows no level.
5. Pull the cable and take all wires off.

## Step 10: bring-up

**Check that the battery is unplugged.** It stays so until the stage 5 image has been flashed and has started
from the cable; only then connect it for the tests of stage 5. Unplug it again before any later flash.

**The real risk.** The bootloader is in ROM, so a bad image cannot erase it. But the way into it can be lost:

- An AK820 Pro did not show up on USB after a flash whose checksum was right. Shorting the pads did not help
  either, and its owner gave it up
  ([issue 3](https://github.com/fpb/ajazz-ak820-pro/issues/3), the comments of 27 October 2026). The first
  reporter there had the same fault and did get back in through the pads.
- A related keyboard never started again after the option word and an image were written in one go. The cause was
  not found ([aula-f75-max-screen-designer](https://github.com/tarikkemalyanik/aula-f75-max-screen-designer/blob/main/spec/flashing-protocol.md),
  the paragraph on op 3). The first flash of a protected chip does the same two things.

Nobody can say yet whether an F98 comes through this. If the security level in step 3 was not CS0, the first flash
is the most dangerous one.

Install what `./build.sh` lists. Build one stage, flash it, test it, then build the next.

    ./build.sh build 1

Read the three `_ON`, CS and backlight entries once more before the first flash. Then enter the bootloader
(step 3) and read the code option again, before every flash:

    sonix208-read -v 0c45/7140 -f /dev/null

Go on only if it says `Received: 0xFFFF`. Then flash:

    sonix208 -v 0c45/7140 -f ~/qmk_firmware/.build/aula_f98prov2_default.bin

It must say `Received: 0xFFFF` again and end with a matching checksum. Do not pull the cable while it runs. If it
fails, **leave the cable in**, stay in the bootloader and repeat both commands. If the code option is no longer
`0xFFFF`, do not flash again and do not unplug: ask for help first, because the bootloader may not come back
after a power-off. After a good flash unplug USB and plug it in again.

| Stage | Adds | Test before going on |
|---|---|---|
| 1 | USB, keys | shows up as `feed:f982`; all 95 keys right, no double or ghost keys; LEDs dark; nothing gets warm; **bootloader reached by software** (below) |
| 2 | lighting | Static red, green, blue, white on every key; no key lights the wrong one; keys still right; board stays cool for 10 minutes; current at full white below 400 mA (USB allows 500) |
| 3 | knob | one click = one volume step, right = louder; push = mute |
| 4 | screen | picture upright, right colours, no stripes at the edges; clean while typing fast; menu, themes, games; settings survive a power cut |
| 5 | radio, battery, clock | battery connected; each slot pairs, reconnects and types; no stuck keys; level and charging; clock keeps time overnight |

From stage 1 on there are three ways into the bootloader. Test the first two at once, so that the case does not
have to be opened for every stage:

1. Hold Esc while plugging in.
2. Hold Fn+Backspace for three seconds.
3. BOOT pads. They do not depend on the firmware, so they are the way back if it does not start. They usually
   work, but not always: see "The real risk" above.

Typical faults:

| What you see | Look at |
|---|---|
| Dead and dark | `lsusb`. `0c45:7140`: it is in the bootloader; unplug fully or flash again |
| No USB at all | BOOT pads (make sure the tweezers touch metal: one owner's pads were under a plastic film), back to the last good stage. Keep `CORTEX_ENABLE_WFI_IDLE FALSE`: its opposite hung AK820 Pro boards |
| A whole row or column dead | that pin in step 5 |
| A pressed key lights others | `MATRIX_UNSELECT_DRIVE_HIGH` must stay; then the LED levels |
| Red and green swapped | order in `F98_LED_ROW_PINS` |
| Screen lit but white or black | RESET, D/C, mux codes, then `F98_LCD_EXTRA_INIT` |
| Picture shifted, mirrored or negative | X0/Y0, `MADCTL`, `INVERT` |
| Specks on the screen while typing | the key scan disturbs SPI (seen on the F75 Max, which holds the scan back during each byte); try `F98_LCD_CLKDIV` 5 |

To return to stock: flash your verified dump the same way, with the same two commands. The chip then stays
unprotected; no harm from that is known.

## What the port does not do yet

- **Pictures and GIFs:** none. Where the stock firmware keeps them is unknown, and the SPI flash is left alone.
  The code to receive and play them is there and waits for two things: `F98_SLOTS_START` and `F98_SLOTS_SIZE` in
  `board_unknowns.h`, chosen after the whole flash chip has been saved, and four functions for the chip,
  `f98_chip_read`, `_program`, `_erase` and `_busy` (`../link/f98_link.h`). Program and erase must return at once.
  If the flash shares its bus with the screen, that is fine: the two never talk at the same time.
- **Side lights:** stay dark.
- **Screen brightness:** only on and off. The backlight pin of the related boards has no hardware PWM.
- **Sleeping computer:** screen and lights go off with it on cable, and a key wakes it if it allows that. Some
  computers keep USB active while they sleep; then only the sleep time counts.
- **Battery life:** screen and lights switch off after the sleep time, but the chip itself does not sleep.
  Expect much less time per charge than with the stock firmware.
- **Battery level from a gauge chip.**
- **Lighting effects:** written from names and descriptions, so they will look different from stock.
- **AULA software:** cannot talk to this firmware. F98 Control can, with `f98-control os status`, `os time`, `os set`
  and so on (`../link/PROTOCOL.md`). The clock can also be set with a raw HID packet to usage page `FF60`:
  `07 10 01`, then year - 2000, month, day, weekday, hour, minute, second.

## What has been checked

`./build.sh check` does this again at any time, without a keyboard:

- The unfilled `board_unknowns.h` stops the build. The generator refuses double cells, double pins, the BOOT and
  debug pins, unknown PWM outputs, the wrong diode direction, missing pins, and words or numbers that an entry does
  not know. If `board_unknowns.h` changes after the generator has run, the build stops too.
- With invented pins, the port and the core compile for Cortex-M0 without warnings, in all five stages.
  Together they need about 66 KB of flash and 5.3 KB of static RAM, of 256 KB and 32 KB; pictures would add 4.4 KB and
  2.1 KB. QMK comes on top.
- The port and the core run together on the PC against a simulated board: keys, knob, settings, clock chip,
  radio frames and lost answers, screen writes and timing, sleep, a sleeping computer, reports from F98 Control.

Not checked: compiling against the real QMK and ChibiOS sources (the check uses hand-copied declarations), linking,
total size, timing, and anything electrical.

## Licences and sources

Everything in this folder is GPL-2.0-or-later.

| Source | Licence | Used for |
|---|---|---|
| [fpb/qmk_firmware](https://github.com/fpb/qmk_firmware), commit `2ba355b9`, (c) 2026 Fernando Birra | GPL-2.0-or-later | adapted: `config.h`, `mcuconf.h`, SPI and serial settings; the build uses this QMK |
| [fpb/ajazz-ak820-pro](https://github.com/fpb/ajazz-ak820-pro) | GPL-2.0 | pin and PWM facts, radio protocol notes |
| [elibosley/aula-f75-max](https://github.com/elibosley/aula-f75-max) | GPL-2.0-or-later | leads only |
| [jdlien/ak820-pro](https://github.com/jdlien/ak820-pro) | GPL-3.0 | facts only, no code or text |
| [gk600-firmware-re](https://github.com/konstantinsartinin/gk600-firmware-re) | MIT | facts only |
| [aula-f108-pro-patched-firmware](https://github.com/mantikafasi/aula-f108-pro-patched-firmware) | none stated | facts only |
| [aula-f75-max-screen-designer](https://github.com/tarikkemalyanik/aula-f75-max-screen-designer) | GPL-3.0 | facts only |
| [SonixFlasherC](https://github.com/SonixQMK/SonixFlasherC) 2.0.8, 3.0.0, 3.1.0 | GPL-3.0 | separate program; its source was read to write the rules above |
