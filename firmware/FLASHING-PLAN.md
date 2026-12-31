# Flashing plan: F98 OS on the AULA F98 Pro V2 with the case closed

Written 2026-12-31 from reading files and public projects. **Since then** the dry visit and three flashes went well
on one real keyboard, all from Linux. This page keeps the reasoning; the instructions are in [INSTALL.md](INSTALL.md).

**How sure:** *proven* = read in the V2's own updater or firmware file. *Proven on a sister model* = done on real
hardware with the same chip, not on an F98. *Likely* and *guess* mean what they say.

## The short answer

- **A flash that breaks off halfway** (cable pulled, computer crash) can **likely** be rescued with the case closed.
  The chip's bootloader is in ROM and cannot be erased, and an unfinished flash lacks its "valid" mark, so the
  chip should wait as USB device `0c45:7140`. No published test of this was found.
- **A flash that finishes but contains bad firmware** is the real danger. The mark is then in place, so the chip starts the
  bad firmware every time. If that hangs before USB works, the only known way back is the BOOT pads inside the case.
- **Recommended: route A.** Patch the official firmware, leave its start-up untouched, and let F98 OS start only when
  asked, some seconds after power-up. A crash then ends in a restart into normal, updatable firmware.
- F98 OS **fits**: it needs about 56 KB of flash and 4.4 KB of RAM. About 155 KB and probably 20 KB are free.
- **First step:** a visit to the bootloader that writes nothing, only asks the chip who it is, and leaves again.

## 1. What the official updater does

The updater is a renamed Sonix ISP tool, 2.1.2.6. Everything in this table is *proven* by reading it, for the chip type it is
set to (SN32F290). All traffic is 64-byte HID feature reports. Commands are a number followed by `AA 55 00`.

| Order | Step | Note |
|---|---|---|
| 0 | Looks for `0c45:800a`; if absent, for a waiting bootloader `0c45:7140` | setting `CheckBootLoaderID=1` |
| 1 | Sends the magic `AA 42 89 5A FF 71 62 CC` | the running firmware jumps into the ROM |
| 2 | Command 1: asks for the chip | stops if it is not family 32, type 5 |
| 3 | Command 2: erases the code option | |
| 4 | Command 3: writes the code option | lower half exactly as the chip reported it, upper half `5A5A` (read protection CS1) |
| 5 | Command 4: erases 256 pages of 1 KB from page 0 | waits, then expects checksum 0 ("blank check") |
| 6 | Command 5: writes 4096 packets of 64 bytes, from address 0 upward | the last packet holds the "valid" mark |
| 7 | Compares the ROM's 16-bit sum with its own | no byte-by-byte comparison; the ROM cannot read flash back |
| 8 | Command 7: restarts the keyboard | |

What it checks and what it does not:

- **Image:** no signature found, no model check, no check of the end mark. It carries the expected sum (`59DF`) as a separate
  record, but sister-model patches replace only the image and still flash, so that record is not enforced (*likely*).
- **Password:** none on this path. **Security level:** the "CS3, unsupported" stop is skipped for this chip type.
- **Code option:** it copies the lower half, so it is as good or bad as what the chip reports. Bits 0 (start through the ROM)
  and 2 (BOOT pads) must be 1. Sister models report `FFFF`. **This keyboard's value is unknown**; step 2 of the plan reads it.
- Steps 3 and 4 come *before* the erase, so losing power there most likely leaves the old firmware (*likely*).
  A half-written code option cannot be excluded, but the moment is very short.

After step 1 the keyboard goes dead but **keeps the ID `0c45:800a`**; it does not reconnect as a new device (*proven on
sister models*). That is normal.

## 2. How the bootloader is reached

**By command (*proven*).** The stock firmware compares the first 8 bytes of a received feature report with the magic. The check
sits in the USB interrupt, not in the main loop, so it can still work when the main loop hangs. On a match it stops
timers, lights and interrupts and jumps to the ROM at `0x1FFF0301`. It is the only such jump found in the image.

**By key: none in the stock firmware (*proven* for the jump, see above).** The BOOT pin (P1.3) is not one of the pins that the
key scan uses, so no key can pull it (*likely*).

**By the chip itself, at power-up:**

| Condition | Result | Confidence |
|---|---|---|
| Code option bit 0 is 1 | the ROM runs first at every power-up | documented in the chip manual, as quoted by sister projects |
| BOOT pin held to ground | stays in the bootloader | proven on sister models; needs an open case |
| Last 4 bytes of flash are not `55 55 AA AA` | stays in the bootloader | **likely**. The image ends with this mark; several independent projects treat it as "firmware valid". None shows the test in the ROM |
| Empty or damaged vector table, but mark present | probably starts it anyway and hangs | guess; nothing found that says the ROM checks the vectors |

**Power lost in the middle:**

| Moment | Expected | Confidence |
|---|---|---|
| Before the erase | old firmware starts | likely |
| During the erase | `0c45:7140`. A project that read this ROM family's code notes that erase always clears the **last page first**, so the mark goes first | likely |
| During writing | `0c45:7140`, because the mark is in the very last packet | likely |
| After the last packet, sum wrong | starts damaged firmware; **do not unplug, flash again at once** | likely |

If only the computer or the updater dies while the keyboard keeps its power, it stays in the ROM and can be flashed again
(*likely*; the makers of F75 Max tools describe it that way).
The keyboard loses power on unplugging only with its switch on wired; otherwise the battery keeps the chip on.

**Crash of the running firmware (*proven*):** a hard fault triggers a restart, and the watchdog is set to restart it when the main loop stops feeding it
(such restarts were seen on the F108 Pro).
Neither leads to the bootloader. Firmware that crashes at start therefore restarts forever.

## 3. How F98 OS keeps a way back

Must stay as they are in every image:

| What | Where |
|---|---|
| End mark `55 55 AA AA` | `0x3FFFC` |
| Vector table and start code | `0x0000`-`0x015B`, and `0x13158` onward |
| USB interrupt with the magic check, and the jump to the ROM | `0x0F40`-`0x102E`, `0x18E6`-`0x1948`, `0x014C` |
| Hard fault restart, watchdog start and its feeding in the main loop | `0x0998`, `0x12514`, `0x07E2` |
| Settings pages; the firmware erases and rewrites them, so never put code there | `0x8000`-`0xAFFF` |
| USB ID, device version `0101`, report layout | the updater must recognise the keyboard |
| Code option | never write it ourselves (commands 2 and 3) |

**Rule for route A: asleep at start.** The new code must not run during start-up.

1. The patch hooks only the main loop. For the first 10 seconds it does nothing at all.
2. F98 OS starts with a gesture first, later by itself.
3. Holding Esc during those 10 seconds keeps it off until the next power-up.
4. Before F98 OS starts, it sets a "running" word in RAM that the stock firmware does not use, and clears it after a minute. If the word is
   already set, the last start crashed: stay off. (Whether this word survives a watchdog restart must be tested.)

Then a crash costs one restart, and the stock USB code answers the updater again.

**A door for firmware that replaces the start code (route B).** The very first instructions, before clocks, memory setup, USB or
screen, must:

1. switch the row pin of Esc to input with pull-down, drive its column pin high, wait some microseconds;
2. read the pin several times; if Esc is held each time, release the pins and jump to `0x1FFF0301`;
3. otherwise continue.

Pins from the stock scan code: Esc is column P0.4, row P1.14. The pins are *proven*; that the table's first cell is
Esc's switch is *likely*. It uses no RAM variables and no interrupts. The QMK port's present "hold Esc while plugging in" must be moved to
this early place, because a check that comes after USB and screen setup does not help when those hang. A second door is a restart counter: three
crashes in a row lead to the ROM. QMK projects on this chip use the same jump successfully (*proven on a sister model*).

The door only helps if the door itself works. **The first image that contains it is the one that can kill the keyboard.** Route A avoids that.

## 4. Two routes

### Facts for route A, from the V2 image

| Item | Finding |
|---|---|
| Flash | code and data end at `0x192B0` (101 KB, including 12 KB for settings). Free: `0x192B0` to `0x3FFFB`, 155 KB (*proven* empty in the image) |
| RAM used by stock | `0x20000000`-`0x20002D8F`, 11.4 KB, including 0.5 KB heap and 1 KB stack. No address above it appears in the code (*proven*) |
| RAM of the chip | 32 KB by the manual; two ports for sister models use the top of it on real hardware. Leaves about 20 KB (*likely* here; one project believes 12 KB) |
| Screen | ST7789 type, 240x135, offset 40/52, on SPI0. D/C P3.14, CS P1.8, reset P0.17, backlight P0.16 |
| Screen routines | send command `0xE054`, data `0xE04C`, set window `0xE2DE`, fill rectangle `0xE36C`, copy picture from the picture chip `0xE3CE` (71 callers) |
| Picture copy runs in the background | wait until the byte at `0x2000027C` is 1 before drawing |
| Main loop | `0x07E2`-`0x0822`: feed watchdog, input, wireless and so on, knob and menu (`0x0804` calls `0xFA18`), drawing (`0x0808` calls `0xE51C`) |
| Current page of the stock menu | byte at `0x20000205`; page `0x0D` switches drawing off for a test mode |
| Knob | turn on P3.5/P3.6, push on P1.17. In menu mode it posts events 8 and 9 (turn) and 6 (push) through `0xF9E8` |

P3.5 and P3.6 are also the chip's debug pins, which matters for anyone who later wants to read it out with a debugger.

**Does it fit?** Yes. `make size` today: 55.6 KB flash and 4.4 KB RAM for 240x135 with all 19 themes. Two limits need care:

- The stock stack is only 1 KB and F98 OS has single functions that take 288 bytes. Give F98 OS its own stack in the free RAM.
- The watchdog must be fed between strips, and key scanning must not wait for drawing. Both can be measured only on the keyboard.

### Comparison

| | A: patch the official firmware | B: replace it with the QMK port |
|---|---|---|
| Typing, wireless, charging, lights | AULA's code, unchanged | all rewritten; wireless may never work |
| Way back with the case closed | the updater keeps working, unless start-up is damaged | depends on our own door; back to stock needs the ROM |
| Case must be opened | no | in practice yes, at least for the BOOT pads as a safety net |
| Unknown wiring | not needed | much can now be read from the image (keys, knob, screen); lights and radio remain |
| Shown before | F108 Pro, several flashes and one return to stock | AK820 Pro and F75 Max; also boards that died |
| Open source | only our part. AULA's code must not be shared, so publish a patcher that works on the owner's own copy | completely |
| F98 OS features | clock, themes, menu, games; settings through stock routines that must still be found | everything |
| Main risks | a wrong hook, too little time or stack, a hidden RAM user | no USB after the first flash; lost radio; LED levels |

**Recommendation: A.** It is the only route whose way back does not depend on code we wrote. Its price is that the firmware stays
partly closed. B stays possible later, best on an opened board. Do not mix QMK or other people's GPL code into the patch; F98 OS's own core can be used.

## 5. Plan

**One new thing per flash.** Stop at the first result that is not in the "check" column.

| # | Step | Who | Check | Way back |
|---|---|---|---|---|
| 1 | Prepare: second keyboard ready; note lighting, key changes and macros (a flash erases them); two copies of the official image (and of the updater, as a fallback). Compare model label and position code. | owner | image sum is `59DF`; the keyboard reports `0c45:800a`, version `0101` | nothing changed |
| 2 | **Dry visit.** A small tool sends only: magic, command 1 (identity), command 6 (checksum), command 7 (leave). It must contain no code for commands 2 to 5 and be tested against a pretend bootloader first. | `tools/dry_visit.py`, **owner ran it on 2026-12-31: passed** (sum `C32D`) | family 32, type 5; code option `FFFF`; security `5A5A` or `FFFF`; the keyboard types again. The checksum will differ from `59DF`, because settings are stored in the same flash | switch on wired, pull the cable, wait 10 s, plug in |
| 3 | **Official image, unchanged**, with `tools/f98flash.py`. Advice, not a rule: it separates "writing works" from "the patch works". The owner has chosen to skip it and to start with step 8. | **owner** | "DONE"; all keys, knob, screen, lights, Bluetooth, 2.4 GHz, charging work; version still `0101` | `f98flash.py --rescue` |
| 4 | Build the patcher and an emulator test that starts the patched image, runs the main loop and shows the screen. | we | only the expected bytes differ; the table in section 3 is unchanged; stock and patched image behave the same until the gesture | nothing on the keyboard |
| 5 | **Smallest patch:** a gesture draws one coloured square and a turn of the knob removes it. | **owner flashes** | everything of step 3, plus the square | official image |
| 6 | **Return to stock** from the patch, on purpose. | **owner** | as step 3 | `f98flash.py --rescue` |
| 7 | Safety test: a gesture that hangs on purpose, and one that crashes. | **owner flashes** | each time a restart into working stock firmware; F98 OS then stays off; the official image can still be written | official image |
| 8 | F98 OS clock with one theme, by gesture. Measure free stack and time per strip. | **owner flashes** | no lost or doubled keys while drawing; an hour without restart; wireless stays connected | official image |
| 9 | Menu and themes, then games, then storing settings, each as its own flash. | **owner flashes** | as step 8 | official image |
| 10 | Start by itself after 10 seconds. | **owner flashes** | Esc keeps it off; after a crash it stays off | Esc, then official image |

**Stop before step 3** if the code option in step 2 is not `FFFF`, the chip is another type, or the keyboard does not come back by itself or by
replugging.

Only the owner can: accept that the keyboard may be lost, start a flash, check the keys, pull the cable, and decide about opening the
case. No program or assistant should flash by itself.

### Flashing from Linux

    python3 firmware/tools/f98flash.py --official STOCK.bin NEW.bin --plan   # shows everything, opens nothing
    sudo python3 firmware/tools/f98flash.py --official STOCK.bin             # the official image
    sudo python3 firmware/tools/f98flash.py --official STOCK.bin NEW.bin     # an image made by patch/f98patch.py
    sudo python3 firmware/tools/f98flash.py --official STOCK.bin --rescue    # after trouble; official image only

`f98flash.py` accepts only the official image (by sha256) and images that differ from it where the patcher may change something. It
cannot send commands 2 and 3. It starts the keyboard only after a right sum, starts over up to five times, and at the end
leaves an empty memory rather than a wrong one: without the mark the chip should wait in the bootloader, while wrong
firmware with the mark could hang for good.

**Why this way:**

| Way | Shown on real hardware | Not shown |
|---|---|---|
| Our tool, Linux hidraw | On this keyboard: magic, 1, 6 and 7 through the same hidraw device, about a second in the bootloader. On an F75 Max: the whole exchange without commands 2 and 3 from Linux ([quill-f75](https://github.com/ERDQ/quill-f75), `quill_install.py`; its author reports a flash). On an AK820 Pro: from stock through hidraw, interface 3 ([ak820-pro pull request 6](https://github.com/jdlien/ak820-pro/pull/6); that tool also wrote the code option) | erase and write on any F98 Pro V2; `f98flash.py` on any keyboard |
| Official updater in a virtual machine | nothing found | a change of the ID to `7140` halfway drops the keyboard out of the machine unless the port is passed through |
| Official updater under Wine | nothing found | whether its HID calls work at all |

**The risk added by not using the official updater:** it is AULA's own and made for this keyboard; our program has only met a pretend
bootloader. A mistake in it, or in what we believe about erasing and writing, would show for the first time on the real keyboard.
It also leaves the code option alone, so read protection may stay lowered after the erase. In return the most dangerous
step of the updater, writing the code option, is gone.

**What Linux does to the bootloader:**

- *Lamps.* Caps, Num or Scroll Lock on **any** keyboard can make the system send a lamp report into the middle of the packets. Touch no key.
  The sum should show it and the tool would start over.
- *Port reset.* The kernel resets a port when a device's input fails for about a second (`usbhid`, `hid_io_error`). The bootloader would
  then come back as `0c45:7140`. The visit was too short to show this. The tool waits 3 seconds for it before it erases, and can go on there.
- *`0c45:7140` gets no hidraw device on Linux* (seen on the AK820 Pro and F75 Max). `f98flash.py` talks to it through usbfs.
- *Other programs.* Wine opens every HID device as soon as any Windows program starts; this was seen on the owner's computer. Close
  Wine, Proton, OpenRGB, F98 Control and virtual machines, and stop everything that starts them by itself. The tool refuses to begin
  while one has the keyboard open, and locks the device files for the time of the flash.
- *Sleep and shutdown* are blocked through systemd. Killing the program is not.
- *Pace.* The updater waits 1 ms after each packet for this chip (read in its code); the tool waits 2 ms, after a failure 10 ms.

The tool needs `sudo`, so no udev rule is needed. For other tools that should reach the waiting bootloader without root:

    SUBSYSTEM=="usb", ATTR{idVendor}=="0c45", ATTR{idProduct}=="7140", TAG+="uaccess"

**While flashing:** a **second keyboard connected**, switch on wired, charged battery, cable straight into the computer, no hub. It takes
about a minute, with failures up to a quarter of an hour. Never pull the cable before the tool reports a result.
If it fails, **leave the cable in** and run `--rescue`. Once an erase has begun, `/var/lib/f98flash/erase-started` says so until good firmware
was seen on the USB; while it is there, do **not** run `dry_visit.py`, because it would start whatever is in the memory.
Never use an image or updater for another model or version, nor SonixFlasherC 3.x (see `port/PORTING.md`).

**If the keyboard looks dead:**

1. Do not unplug. Run `--rescue`. It handles both `0c45:7140` and `0c45:800a` (waiting in the ROM, or hanging firmware that still hears USB).
2. `--rescue` fails twice: the official updater on a Windows PC, still without unplugging if possible. It looks for both IDs
   (*proven* in its code, not tried).
3. Nothing on the USB list at all: switch on wired, unplug for 10 seconds, plug in, also try another cable. An AK820 Pro came back this way.
4. Still nothing: only the BOOT pads are left. Their place on this board is unknown. On sister boards they are near the 8-pin flash chip
   or under the space bar, and in rare reports they did not help.

## 6. What is still open

- **The largest risk:** an image that passes the checksum but hangs before USB starts. Only care prevents it.
- Whether this chip's ROM really tests the end mark. A copy of the 4 KB ROM would settle it; the emulator could then
  replay a broken flash. A harmless patch could show the ROM through USB, as was built for the F75 Max.
- Whether the updater's image suits this exact unit. ID, name and version match, but AULA used two Bluetooth chips in the F98 Pro.
- The real RAM size of this keyboard. (Its code option is `FFFF`, security `5A5A`: read on 2026-12-31.)
- Whether a flash loses the pairing with the 2.4 GHz receiver. The firmware stores a small record outside the normal flash (`0x1FFF0C00`).

## Sources

The V2 updater and image (private, not part of this project), and:

- F108 Pro patches: [Fitertom](https://github.com/Fitertom/aula-f108-pro-custom-firmware) (docs 01, 05, 08),
  [XanterProject](https://github.com/XanterProject/aula-f108-pro-custom-firmware) (FLASH_LOG, ROLLBACK, PORT_1.13)
- Bootloader commands: [AuRoN89](https://github.com/AuRoN89/AULA-F108-PRO-Reverse-Engineering),
  [SonixFlasherC](https://github.com/SonixQMK/SonixFlasherC),
  [tarikkemalyanik](https://github.com/tarikkemalyanik/aula-f75-max-screen-designer/blob/main/spec/flashing-protocol.md) (dry visits and flashes on a real F75 Max
  without commands 2 and 3)
- Erase clears the last page first: [Dark Project KD87A tool](https://github.com/19medved91-web/Dark-Project-KD87A-NumPad), `KdRomProtocol.cs`
- Mark, ROM dump method: [gk600-firmware-re](https://github.com/konstantinsartinin/gk600-firmware-re)
- Chip manual notes, door by key: [jdlien/ak820-pro](https://github.com/jdlien/ak820-pro) docs; first flash with the case closed: its pull request 3
- Bootloader keeps the ID `800a`: [ajazz-ak820-pro issue 5](https://github.com/fpb/ajazz-ak820-pro/issues/5),
  [aula-f75-max issue 12](https://github.com/elibosley/aula-f75-max/issues/12). Dead boards: ajazz-ak820-pro issues 3 and 8
