# AULA F98 Pro V2: custom firmware feasibility

Researched 2026-12-31, reading only. Nothing was downloaded except web pages and repository text; file sizes come from HTTP headers. Nothing was sent to the keyboard.

Tags: **[V2]** confirmed for the F98 Pro V2. **[F98P]** confirmed for an F98 Pro, but another or unstated version. **[SIB]** confirmed for a sibling board only. **[INF]** inferred.

Line numbers refer to the repositories' default branches on 2026-12-31. Source keys are listed at the end.

## Verdict

**Possible with hardware access.** Every close relative that has been opened or whose updater has been unpacked uses the same chip, and two of them already run open firmware with a screen, knob and wireless. Nobody has published a port, a teardown or a pin map for any F98 Pro. Two things block a safe start: no stock image confirmed for the V2, and no confirmation of the V2's chip.

Two routes:

| Route | Keeps stock features | Open source | State |
|---|---|---|---|
| A. Patch the stock image (add pages, themes, games in empty flash) | Yes, by construction | Only the patch; AULA's code stays closed and cannot be redistributed | Done on F108 Pro and F75 Max [SIB] [MANT] [FIT] [QUILL] |
| B. Full QMK port | No, each one is rewritten | Yes, GPL | Done on AK820 Pro and F75 Max [SIB] [FPB] [JD] [ELI] |

Route A needs the exact V2 image. Route B needs the pin map, and the V2 image as the way back. The owner asked for open source, so B is the literal match and A is the lower-risk one.

## 1. Chips

| Part | Finding | Certainty |
|---|---|---|
| MCU | **HFD80CP100**, a clone of the SONiX SN32F299 (Cortex-M0, 48 MHz, 256 KB flash, 32 KB RAM) | V2: **[INF]**, strong. V3: **[F98P]**, AULA's own updater is named `F98PRO_V3__SI-2838_..._HFD80CP100_V1.29_...` [DAH-DL:57]. Unstated version: **[F98P]**, an F98 Pro updater named `HFD80CP100_V1.20 ... 0x4ACA` with USB ID 0C45:800A and 95 keys was unpacked by two people [M87] [GK-ISSUE] |
| Display | 1.14 inch, 240x135 | V3: **[F98P]** [DAH-DL:57] [BGOOSE:18]. V2: **[INF]** |
| Display controller | ST7789 likely | F108 Pro uses ST7789 at 240x135 [MANT-FW:15] **[SIB]**; M87 Pro the same [FPB#6]. F98 Pro: **[INF]** |
| SPI flash | Puya PY25Q128HA, 16 MB, holds the menu pictures and GIFs | AK820 Pro [FPB:136], GK600 [GK600:15], M87 Pro [FPB#6] **[SIB]**. F98 Pro: **[INF]** |
| LED driver | None: the MCU drives the LEDs through transistors, sharing the key matrix columns | AK820 Pro [MATRIX:4-14] **[SIB]**. F98 Pro: **[INF]** |
| Wireless | WCH CH582F on its own firmware, linked by UART at 115200 baud | AK820 Pro [FPB:133] [CH582], GK600 [GK600:14], TH80 V2 Pro [HWB] **[SIB]**. F98 Pro: **[INF]**, and weaker: AULA says the F98 Pro shipped with **two different Bluetooth chips**, split at position code 2403 [AULAKB] **[F98P]** |
| Clock chip | PCF8563 type on I2C | AK820 Pro [FPB:140], F108 Pro [MANT-FW:18] **[SIB]** |

Teardown, PCB photo or FCC internal photos of any F98 Pro: **not found**.

**Do versions differ?** Yes in software: AULA publishes separate drivers for the original, V2 and V3 [VIG:583-586, 741-743] [AULASTAR]. The V2 is sold as the "lower light position" model, so its LED layout differs from the original [VIG:741] **[V2]**. The V3 has its own firmware line (SI-2838) [DAH-DL:57]. Chip differences: **not found**. `bcdDevice 0101` probably means stock V1.01, because it tracks the firmware version on the F75 Max [TARIK-FL:19] **[SIB]**; one AK820 Pro owner disputes that rule [WSCLX:54].

## 2. How firmware is flashed

- **The bootloader is in mask ROM** (4 KB at `0x1FFF0000`), separate from user flash [JD-MCU:80] [GK600:33]. Bad user firmware cannot erase it [TARIK:76] [AURON-FL:13] **[SIB, same chip]**.
- **Hardware route:** short the BOOT and GND pads while plugging in USB. The board appears as `0C45:7140`. Shown on AK820 Pro (under the space bar) [FPB:294-295], M87 Pro [M87], GK600 [GK600:116-124] and F75 Max (under the 8-pin SPI flash) [KURT:26-41] **[SIB]**. Pad location on the F98 Pro: **not found**.
- **Software route:** stock firmware on this platform accepts a vendor report that jumps into the ROM with the case closed. Confirmed on AK820 Pro [FPB#5] [JD#3], F75 Max [TARIK:21-22], NOVA75 [MXN:22-34] **[SIB]**. The keyboard keeps its `0C45:800A` ID and looks frozen, which is why many tools time out [MXN:22-28]. On the S75 Pro the request froze the board as expected and a replug restored it, but no ROM reply has been shown [ELI#12]. On the F98 Pro V2: **untested**. It works only while stock firmware is alive, so it is not a recovery route [FPB#5].
- **Tools:** SonixFlasherC (Linux; supports SN32F29x at 7140) [SFC:97], skbflash (Windows) [MXN], fwflasher (Windows) [AURON-FL], AULA's updater (Windows).
- **A known danger:** ROM command 3 writes security and boot options. A wrong value can close USB flashing for good [AURON-FL:35] [TARIK-FL:56]. SonixFlasherC does rewrite the option table when it differs [FPB#3], so its behaviour must be read before use. Never use its jumploader option or an offset on this chip [GK600:164].

## 3. Backup and official images

**Reading the chip.** The USB bootloader has no read command; it only returns a 16-bit checksum [MXN:18-20] [TARIK:85]. Stock boards report read protection CS1 [FPB#5] [M87]. Lowering the level mass-erases the chip [JD-MCU:1133]. One person did dump a CS1 HFD80CP100 over SWD, by making the CPU read flash into registers, using a cheap ST-Link and wires soldered to MCU pins 55 and 58; two dumps matched each other and the ROM checksum [GK600:36-124] **[SIB]**. So a real backup is possible, with soldering. The wireless module has not been dumped by anyone [GK600:14].

**Official images** (sizes from HTTP headers on 2026-12-31; not downloaded):

| File | Source page | Bytes | Right for V2? |
|---|---|---|---|
| `F98PRO_V3__SI-2838_10000mAh___RGB_1.14_HFD80CP100_V1.29_20260402__0x4172.exe` | https://www.aulagaming.com/pages/download | 2,234,368 | **No**, V3 |
| `f98pro-firmware.exe` | https://mykeeb.com/downloads/ (listed as "F98PRO", no version) | 2,234,368 | **Unknown** |
| `SI-2195 ... F98 Pro ... HFD80CP100_V1.20 ... 0x4ACA.exe` | bundled in Womier's M87 Pro driver [M87] | not found | **Unknown** |
| `AULA-F98Pro V2-1.0.0.0.exe` (driver, V2) | link recorded from AULA's Chinese site [VIG:741-743], on `cdn2.aulacn.com/apps/keyboard/` | 32,416,448 | Right model, but a **driver**. Whether it contains firmware is not known |

The V2 driver is about four times the size of the original's (8,346,600 bytes). AULA's F108 Pro driver 1.0.0.3 did bundle a firmware updater [PARS-FW:69-73], so this is the first place to look. **A firmware image confirmed for the F98 Pro V2: not found.**

The hex at the end of an updater's name is the image's checksum, the same sum the ROM reports [GK-ISSUE]. That allows matching an image to a board, but only roughly: stock firmware saves settings in the same flash, so a used keyboard gives a different sum [TARIK:85].

## 4. How the existing ports work

| | AK820 Pro (QMK) | F75 Max (QMK) | F108 Pro (stock patch) |
|---|---|---|---|
| Screen | 128x128 GC9107 | 128x128 | 240x135 ST7789 |
| Drive | SPI0 at 24 MHz, with DMA straight from SPI flash to the LCD [JD-MCU:878] [FPB:11-19] | SPI at 8 MHz, 2048-byte tiles, no full framebuffer [ELI-T:59, 65] | Stock routines plus own strip drawing [MANT-FW:59] |
| Measured speed | Full clear 43 ms; GIF at 100 ms per frame [JD-DISP:145, 746] | Full repaint: no measured figure found | Scrolling title at up to about 30 fps [MANT-FW:60] |
| Images | RGB565 in SPI flash, or built into the firmware [FPB:9-17] | Built into the firmware [TARIK:93] | Stock pictures in SPI flash |
| Wireless | Bluetooth and 2.4G work [FPB:28] | Bluetooth works [ELI-HW:5]; 2.4G reported working by a derived project [TARIK:24, 94] | Stock code |
| Battery | Percentage from the radio module (`A6 53` poll, `5C` reply) [CH582:95, 126] | Separate gauge chip at I2C 0x63 [ELI-S75:47] | Stock code |
| Knob | Works [FPB:27] | Works [ELI-HW:5] | Stock code |

Memory for all of them is 256 KB flash and 32 KB RAM [JD-MCU:59-60]. The F108 Pro's stock code uses about 104 KB, leaving roughly 150 KB free for a patch [MANT-FW:3].

**Tetris and Pong [INF].** A 240x135 RGB565 frame is 64,800 bytes, twice the whole RAM, so there can be no full framebuffer. Pushing a full frame takes at least 22 ms at 24 MHz or 65 ms at 8 MHz. Both games only redraw small rectangles, so this is not a barrier. The knob and keys are enough for input.

**Themes** need no new firmware on this platform in principle: the menu pictures live in SPI flash and have been replaced on the F108 Pro [AURON:39-80] **[SIB]**. That writes from address 0 with no read-back [MXN-G:66-72], and no F98 Pro picture dump was found, so a mistake could not be undone.

## 5. What would be lost or need work on the V2

| Item | State |
|---|---|
| Radio protocol | Documented for the AK820 Pro's CH582F [CH582]. Probably reusable; unproven on the F98 Pro, given its two Bluetooth chips |
| Battery | Unknown which method the V2 uses (radio module or gauge chip) |
| Key matrix pins | **Not found.** AK820 Pro and GK600 use the same six row pins (P1.14, P1.15, P1.19, P3.19, P0.19, P0.18) [FPB:206-211] [GK600:75], so the F98 Pro probably does too [INF]; columns differ with key count |
| LED pins and colour order | **Not found.** Software-side key indices for the original F98 Pro (95 positions) are published [DAH-F98:18] |
| Display pins | F108 Pro and AK820 Pro agree: D/C P3.14, CS P1.8, reset P0.17, backlight P0.16, SPI flash CS P0.13 [MANT-FW:15-16] [FPB:270-292]. Probably the same [INF]. Panel offsets and inversion vary even within one model [FPB:86-98] |
| Stock lighting effects | 20 named effects are listed for the F98 Pro [DAH-F98]. They must be rewritten and matched by eye; an AK820 Pro user found QMK's set more limited than stock [FPB#4] |
| AULA's PC software | Stops working under route B [TARIK:45] **[SIB]** |
| Stored settings, macros, remaps | Erased by any flash [JD:403-406] **[SIB]** |

The pins can also be recovered from a stock image by running its scan code in an emulator, as was done for the S75 Pro [ELI-S75:13-19]. That avoids tracing them on the board, but again needs the right image.

## 6. Checklist for the opened board

1. Keyboard switched to wired, cable out, **battery unplugged**.
2. Photograph both sides of the PCB in focus. Note the board name, SI number, V-number and date.
3. Read the large 80-pin chip. Expected: `HFD80CP100` or `SN32F299`. **Anything else ends this plan.**
4. Read the 8-pin SPI flash (expected `PY25Q128HA`), the radio module (expected `CH582F`), and any small chip near the battery connector.
5. Find the two BOOT/GND pads. Look near the MCU, by the SPI flash, and under the space bar. Do not short anything yet.
6. Read the label and pin count on the screen's ribbon cable.
7. Copy the version sticker and position code from the underside.
8. Before any flash: a stock image that matches this board, and proof that the BOOT pads bring up `0C45:7140`.

## 7. Reports of dead boards

| Board | What happened | Outcome |
|---|---|---|
| AK820 Pro V02 | QMK builds with external flash support: no USB, blank screen | Recovered by shorting the pads; a rebuild with sleep (WFI) disabled booted [FPB#3] |
| AK820 Pro | Not seen on USB after a flash; pad short did not help | **Not recovered**; owner calls it bricked [FPB#3, 2026-10-27] |
| AK820 Pro | On stock 1.14, cannot enter the bootloader, pads do not help | **Open** [FPB#8] |
| AK820 Pro | Vendor's site posted another model's firmware: wrong keys, garbled screen | Fixed once the vendor emailed the right image [FPB#4] [FPB#6] |
| AK820 Pro | Looked dead after the first flash without opening the case | A full power-off fixed it [JD#3] |
| F75 Max | Official update moved the Fn key | Two-byte patch [MARCO] |
| F75 (different chip family) | Wrong firmware, unresponsive | Reported fixed with AULA's updater (search summary only, threads not opened) |
| S98 Pro | Screen graphics corrupted | **Open**, no factory picture image found [MANT#1] |
| VSG VG-KM983 (older SN32F24xB) | Unknown vendor commands sent to a live board; no backup | Revived through ROM with another model's patched firmware; original lost [BCLAY:37-63] |

For the F98 Pro itself: **none found**. The bootloader looks exactly like a dead board (no keys, dark), so check for USB ID `7140` first [JD-HW:41-51]. On battery boards a replug is not a power-off unless the switch is on wired [TARIK-FL:30].

## Sources

- [FPB] https://github.com/fpb/ajazz-ak820-pro README.md; [CH582] docs/CH582F_PROTOCOL.md; [MATRIX] docs/matrix.md; [FPB#n] its issues
- [JD] https://github.com/jdlien/ak820-pro README.md; [JD-MCU] docs/sn32f299.md; [JD-DISP] docs/display.md; [JD-HW] docs/hardware.md; [JD#3] pull/3
- [ELI] https://github.com/elibosley/aula-f75-max; [ELI-T] firmware/targets/f75max/README.md; [ELI-S75] firmware/targets/s75pro/README.md; [ELI-HW] docs/HARDWARE_STATUS.md; [ELI#12] issues/12
- [TARIK] https://github.com/tarikkemalyanik/aula-f75-max-screen-designer README.md; [TARIK-FL] spec/flashing-protocol.md
- [QUILL] https://github.com/ERDQ/quill-f75; [KURT] docs/KURTARMA.md
- [MANT] https://github.com/mantikafasi/aula-f108-pro-patched-firmware; [MANT-FW] docs/firmware-notes.md; [MANT#1] issues/1
- [FIT] https://github.com/Fitertom/aula-f108-pro-custom-firmware
- [AURON] https://github.com/AuRoN89/AULA-F108-PRO-Reverse-Engineering README.md; [AURON-FL] Tools/fwflasher/README.md
- [MXN] https://github.com/menaceXnadin/sonix-kb-flasher README.md; [MXN-G] docs/GUIDE.md
- [GK600] https://github.com/konstantinsartinin/gk600-firmware-re README.md
- [GK-ISSUE] https://github.com/Iroamstaff/gk600-tft-gif-usb/issues/2; [M87] https://github.com/dot-Justin/m87-control/issues/1
- [DAH-DL] https://github.com/Dahuum/aula-studio docs/DOWNLOAD_CATALOG.md; [DAH-F98] docs/F98_RESEARCH.md
- [PARS-FW] https://github.com/parsiya/f108-pro ai-docs/firmware-update.md
- [BGOOSE] https://github.com/b-goose/aula-f98pro-linux README.md
- [VIG] https://github.com/evren-oct/vigil-watt docs/hardware/reference/aula-sources.json
- [WSCLX] https://github.com/wsclx/ak820pro-modder docs/research/2026-10-25-board-scan.md
- [SFC] https://github.com/SonixQMK/SonixFlasherC README.md
- [BCLAY] https://github.com/BclayDrius/sonix-sn32f24xb-keyboard-recovery README.md
- [MARCO] https://github.com/marcoantonio-cyber/AULA-F75-Max-Firmware-Fix---Space-Fn-Ctrl
- [AULAKB] https://aulakeyboard.com/download/aula-f98-pro/
- [AULASTAR] https://www.aulastar.com/search.html?typeid=28&method=1&channelid=4&type=sonself&keywords=F98PRO
- [HWB] https://hwbusters.com/peripherals/epomaker-th80-v2-pro-mechanical-keyboard-review/4/

## Second search, 2026-12-31: a route without opening the case

- **Patching the official firmware works on the sister model F108 Pro** (also 0c45:800a, 240x135 screen, same chip family). Two projects change an exact official image and flash it with AULA's own updater over the cable, case closed: https://github.com/Fitertom/aula-f108-pro-custom-firmware and https://github.com/XanterProject/aula-f108-pro-custom-firmware (both MIT). They add menu pages and their own screen drawing. One unit was returned to stock with the official updater (Xanter, docs/FLASH_LOG.md). A failed flash has never been tested, and flashing erases settings.
- On the F108 Pro, bcdDevice 0x0113 is firmware 1.13. Our keyboard reports 0x0101, so its firmware is probably 1.01 (inferred). No official image with that version was found.
- The patches fit the F108 Pro only. The F98 Pro V2 needs its own official image first: to patch, to return to stock, and to read the pin assignments from.
- No photos of an F98 Pro board were found. Womier's M87 Pro has board photos in https://github.com/dot-Justin/m87-control/issues/1, but it is another board.
