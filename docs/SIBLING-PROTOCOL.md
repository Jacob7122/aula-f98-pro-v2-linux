# Sibling protocol notes for the AULA F98 Pro V2 (0c45:800a)

Compiled 2026-12-31 by reading repositories and one official-looking set of pages. Nothing was sent to any keyboard.
Companion to `PROTOCOL.md` (F98-specific repos). This file covers the AJAZZ AK820 Pro and AULA F108 Pro repos.

**No source here names or tested the F98 Pro V2.** Every write is inferred for it until tried.

Tags: **CODE** seen in code or static analysis; **HW** the repo reports it as tested on hardware (its own board); **INF** inferred.

## 0. Sources

| Key | Repo | License | Commit |
|---|---|---|---|
| FPB | fpb/ajazz-ak820-pro | GPL-2.0, facts only | 161a36f |
| DED | deddroid/ak820-rs | MIT | 649b8bc |
| WSC | wsclx/ak820pro-modder | MIT | 55a2ca2 |
| IGO | igordev96/AJAZZ-AK820-Pro-Driver | MIT | 1894021 |
| HCR | hcristosm/ak820-linux | MIT | af6eeb3 |

Read only to settle disagreements:

| Key | Repo | License | Board |
|---|---|---|---|
| GHA | gha-projects/ak820-mac | MIT, abd46c4 | AK820 Pro 800A |
| BAC | bacoinz/AULA-Studio | MIT, 5d97fc6 | F108 Pro |
| PAR | parsiya/f108-pro (copied in nopickart/Aula-F108-Pro-Web-and-Electron-Based-Controller) | MIT, f7782b0 | F108 Pro |
| KID | kidush/omarchy-aula-f108pro | MIT, aa794b2 | F108 Pro |
| DAH | Dahuum/aula-studio | MIT, f27dd54 | F98 Pro and S75 Pro executables, static only |
| FIT | Fitertom/aula-f108-pro-custom-firmware | non-standard, facts only | F108 Pro |
| VIK | ViktorGozhiy/aula-f108-pro-v2 | MIT, 573a29b | F108 Pro V2, different protocol |

## 1. Two incompatible families share the same USB IDs

| | FF13 family (**this keyboard**) | AA/55 "web driver" family |
|---|---|---|
| Commands | usage FF13, 64-byte **feature** reports `04 xx` | usage FF68, 64-byte **output** reports `AA ..`, replies `55 ..` |
| Screen | usage FF68, 4096-byte output reports | usage FF67, 4104-byte output reports |
| Read-back | none except possibly key colours | yes |

- The plugged-in keyboard's descriptors (kernel copy in sysfs, no device opened) are byte-identical to `CONTROL_DESC` and `DATA_DESC` in WSC crates/ak820-protocol/src/legacy_tft.rs:182-191. That proves the transport, not the opcodes.
- Both families exist under 0c45:800a: IGO saw an 800A without FF13 (docs/01-protocol.md:33, docs/02-hardware-tests.md:911). **Choose by descriptor and product string, never by VID:PID.**
- The F108 Pro (V1) is FF13; the F108 Pro **V2** is AA/55 (VIK protocol.py). "V2" on one model says nothing about another.
- Never mix commands. In the AA/55 family `0F` is factory reset and 128-134 are firmware update (WSC docs/PROTOCOL.md:56-311).

## 2. Framing and timing

- 65-byte SET_FEATURE: report ID 0, then 64 bytes. Command: `[0]=04 [1]=cmd [2]=arg [8..9]=count LE`. CODE DED src/protocol.rs:108-117.
- Vendor sleeps **35 ms** before packets; without it commands are often ignored. HW DED docs/PROTOCOL.md:31-32, BAC docs/protocol.md:41-44, WSC docs/PER-KEY-RGB.md:42-49.
- Reply by GET_FEATURE: `04 cmd xx status`, status 01 ok, FF rejected. A read straight after a write returns your own frame with status 00, so wait or poll. HW IGO docs/01-protocol.md:88.
- After a table commit, payload bytes 4-5 are the 16-bit sum of the data sent. CODE DED src/device.rs:247-254. Useful check for writes that cannot be read back. PAR (ai-docs/hid-protocol.md:139) and BAC (docs/protocol.md:61) read those bytes as "current mode"; unresolved, so log it before relying on it.
- `/dev/hidraw` works for this on Linux (HIDIOCSFEATURE/HIDIOCGFEATURE). HW KID docs/protocol.md section 7 (F108 Pro).

## 3. Commands

| Cmd | Purpose | Persists |
|---|---|---|
| `18` | begin | |
| `02` | commit | |
| `F0` | finish/save | |
| `13` | lighting effect | yes |
| `23` | per-key colours, saved | yes |
| `20` | per-key colours, live | no |
| `11` / `27` | key table, normal / Fn | yes |
| `19` then `15` | macros: begin/erase, then data | yes |
| `17` | device settings | no on AK820 (section 8) |
| `28` | clock | |
| `72` | screen image/animation | yes |
| `F5` | key-colour reader in vendor code | read, unproven |

DED docs/PROTOCOL.md:34-46; KID docs/protocol.md section 7. Factory reset opcode in this family: **not found** (the vendor app resends defaults, KID section 5.11).

## 4. Reading state back

- **No read command for effect, settings, keymap or macros.** IGO README:99; GHA docs/PROTOCOL.md; PAR ai-docs/hid-protocol.md:142-155; KID section 10. The app must keep its own copy.
- **`04 F5` conflict.** IGO labels it "firmware version" and only ever got the echo `04 F5 00 01` (docs/01-protocol.md:284, docs/02-hardware-tests.md:143). Static analysis says it is the per-key **colour** reader with byte 8 = 9 (KID section 7; DAH docs/S75_READ_CONTRACT.md:46-74; F98 exe, DAH docs/F98_RESEARCH.md:106). WSC tried getters and never got a complete bank (docs/PER-KEY-RGB.md:97-99, HW). Treat as unusable.
- Firmware version: only USB `bcdDevice` (0101 on this keyboard). KID section 8.
- Battery over the cable: WSC sends feature `20 01` without the `04` prefix, FF = sentinel (legacy.rs:279-305, CODE); GHA says no wired battery read exists. Show "unknown" when wired.

## 5. Lighting

Sequence `18`(count 1), `13`(count 1), data, `02`, `F0`. HW IGO docs/01-protocol.md:399, tests 15-16; KID section 7 (F108 Pro).

| Byte | Meaning |
|---|---|
| 0 | mode |
| 1-3 | R G B |
| 8 | 1 = rainbow/colourful |
| 9 | brightness 0-5 |
| 10 | speed 0-5 |
| 11 | direction |
| 14-15 | `AA 55` |

Modes: 0 off, 1 static, 2 single on, 3 single off, 4 glittering, 5 falling, 6 colourful, 7 breath, 8 spectrum, 9 outward, 10 scrolling, 11 rolling, 12 rotating, 13 explode, 14 launch, 15 ripples, 16 flowing, 17 pulsating, 18 tilt, 19 shuttle, 0x80 per-key. CODE DED src/lighting.rs:63-87. The **F98 Pro** executable uses the same list and byte layout (DAH docs/F98_RESEARCH.md:26-76, static).

Mode 0: leave all parameters zero (KID section 5.4). Direction: 0 = right/down and 1 = left/up agree in two hardware reports (DED, IGO test 16); meanings of 2 and 3 conflict.

### Per-key, saved
1. Lighting record with mode 0x80 and brightness, as above.
2. `18`, `23`(count 9), 576 bytes in nine raw packets, `02`, `F0`.

Slot at index x 4 = `[index, c1, c2, c3]`; `AA 55` at 574-575; unlisted keys go dark. HW IGO test 25, BAC docs/protocol.md:61, WSC docs/PER-KEY-RGB.md:59-78.

**Colour order conflict.** RGB is confirmed by eye on the AK820 800A (WSC docs/PER-KEY-RGB.md:11-13) and F108 Pro (BAC:61). DAH reads the **F98 Pro** executable as B,G,R (docs/F98_RESEARCH.md:90-102, static only). Test one pure-red key on the F98 before shipping.

### Per-key, live
`20`(count 8), 512 bytes of consecutive `[index,R,G,B]` (max 128 keys), `02`. No `18`, no `F0`. About 22 fps; not stored; the saved effect returns when frames stop; list every key each frame. HW BAC docs/protocol.md:132-141, GHA docs/PROTOCOL.md:146-150. This is how music mode works over the cable (GHA:150).

### Side lights
Not reachable over HID on the F108 Pro, only Fn combinations. HW BAC docs/protocol.md:63-70. F98 Pro: not found.

## 6. Key tables

`18`(0), `11` or `27`(count 9), 576 bytes in nine packets, `02`, `F0`. Slot = index x 4. `AA 55` at 574-575 is validated: commit returned FF without it (HW IGO test 3); reversed order fails silently (HW PAR ai-docs/key-remap-protocol.md:3-6).

| Record | Meaning |
|---|---|
| `00 00 00 00` | factory behaviour (PAR:86, BAC, GHA). IGO docs/01-protocol.md:205 disagrees for the top layer ("no key") |
| `02 mods usage 00` | key or combo; mods Ctrl 01, Shift 02, Alt 04, Win 08, right side 10/20/40/80 |
| `03 lo hi 00` | consumer usage; many verified in IGO test 28 (docs/02-hardware-tests.md:806) |
| `01 01 btn 00` | mouse button 1 left, 2 right, 4 middle |
| `01 03 01/FF 00` | wheel up/down |
| `06 id mode count` | macro: 0 once, 1 n times, 2 toggle, 3 while held, 4 step |
| `05 03 00 00` | disabled (CODE only) |
| `05 02 n` | PC-side action (launch program, URL): keyboard only notifies the host (KID sections 5.6, 6) |
| `07 a b c` | multi-key, unproven |

PAR reads the `01` records as lock keys (key-remap-protocol.md:93-108); others tested them as mouse, so mouse wins.

The whole layer is replaced on every write. Fn-layer keys locked on the AK820: Esc 1, `\` 67, Win 92, Fn 96, Backspace 103, Home 117, Delete 119 (CODE DED src/keys.rs:120). F98 list: not found.

### Key indices for the F98 Pro
From the F98 Pro vendor layout as recorded in DAH data/models.json (id `f98-pro`, 95 keys, matrix index = light index). I compared it with PAR ai-docs/key-map.md: **all 94 shared usages have the same index on the F108 Pro**. V2 is INF.

```
Esc1 F1-F12=2-13 Del119
`19 1-0=20-29 -30 =31 Bksp103 | NumLk32 /33 *34 -122
Tab37 QWERTYUIOP=38-47 [48 ]49 \67 | 7=50 8=51 9=52 +123
Caps55 ASDFGHJKL=56-64 ;65 '66 Enter85 | 4=68 5=69 6=70
LShift73 ZXCVBNM=74-80 ,81 .82 /83 RShift84 Up101 | 1=86 2=87 3=88 NumEnter106
LCtrl91 LWin92 LAlt93 Space94 RAlt95 Fn96 RCtrl98 Left99 Down100 Right102 | 0=104 .105
```
Not present on it: PrtSc, ScrLk, Pause, Ins, Home, PgUp, End, PgDn, Menu.

Knob: firmware-controlled on the F108 Pro, not remappable (PAR ai-docs/hid-protocol.md:172-202).

## 7. Macros

`19`(0), `15`(count = packets), block, `02`. No `18`. Send before key tables that use them. HW GHA docs/PROTOCOL.md:81-95, BAC docs/protocol.md:107-119; CODE DED src/macros.rs:1-20,158-173.

- Bytes 0-399: 100 entries of 4 bytes, offset LE16 + `00 00`; empty = `FF FF FF FF`.
- Each macro: event count LE16, 6 zero bytes, then 4-byte events.
- Events: `00 00 key B0` down, `00 00 key 30` up, `00 00 btn 90/10` mouse down/up, `lo hi 00 50` delay in ms (minimum 10).
- `AA 55` in the last two bytes. Block limit 0xE00 = 3584 bytes. PAR also reports a wired vendor check of (macros + events) x 8 <= 2700 (ai-docs/macro-protocol.md, "Size Limit"); stay under both.
- The first upload is sometimes lost while flash erases: compare the checksum and retry (CODE DED src/device.rs:517-534).

PAR's command table marks its own macros, settings and per-key commands as unverified; BAC and GHA verified them.

## 8. Device settings

`18`, `17`(arg 1, count 1), data, `02`. IGO docs/01-protocol.md:486, tests 17 and 21-24.

| Byte | Meaning |
|---|---|
| 1 | 01 |
| 2 | block Alt+Tab |
| 3 | block Alt+F4 |
| 4 | block Win key |
| 5 | Fn: 0 hold, 1 toggle |
| 6 | sleep: 0 never, 1 = 1 min, 2 = 5 min, 3 = 30 min |
| 8 | key response 1-5 |
| 62-63 | `AA 55` |

Always send the full record. On the AK820 all of it resets at power-off (HW IGO tests 22, 24), so the app should resend on connect. Sleep only acts on battery (GHA).

## 9. Clock

`18`(1), `28`(1), data, `02`; no `F0`. HW IGO docs/01-protocol.md:291, PAR hid-protocol.md "LCD Clock/DateTime Sync", KID section 7.

Data: `[0]=00 [1]=01 [2]=5A [3]=year-2000 [4]=month [5]=day [6]=hour [7]=min [8]=sec [9]=00 [10]=weekday, Sunday 0 ... [62-63]=AA 55`. Plain binary.

## 10. Screen upload

1. `18`(0).
2. `72`: byte 2 = slot **1**, bytes 8-9 = page count LE16.
3. 4096-byte output reports on the FF68 interface using `write()`. After each, wait for input `01 5A 02`.
4. `02`. **Not `F0`**: "SAVE would corrupt the image" (CODE DED src/device.rs:573-604).

Buffer: 256-byte header, then frames, padded with FF to 4096. Header `[0]` = frame count, `[1+i]` = delay, rest FF. Pixels RGB565 little-endian, row-major.

| | AK820 Pro | F108 Pro | F98 Pro |
|---|---|---|---|
| Size | 128x128 | 240x135 (BAC:76-86 HW) | see `PROTOCOL.md` 2.10; not found by me for V2 |
| Bytes per frame | 32768 | 64800 | |
| Limit | 140 | **141** = 2231 pages | |

- **Delay unit: 2 ms.** BAC docs/protocol.md:82 verified 500 ms = 250 on an F108 Pro; DED and GHA agree. This contradicts the 20 ms figure `PROTOCOL.md` quotes from one project.
- Ack times: about 130 ms first, 38 ms middle, 115 ms last (HW GHA docs/pantalla.md:36-37). The vendor uses a 300 ms timeout; allow more on the first page.
- Vendor app hides screen upload over 2.4 GHz (`menu_wireless screen="0"`, KID section 1).

## 11. 2.4 GHz receiver

F108 Pro dongle is 05AC:024F; AK820 is 0c45:fdfd. 32-byte reports: `[order][len][chunk][28 data][sum of bytes 0-30]`; the reply echoes the first three bytes. Orders: 02 info, 03/0D one key, 05 lighting, 07 settings, 09 macros, 0B music levels, 0C clock, 10/12 key tables, 14 key colours, 20 battery. KID section 5; IGO docs/01-protocol.md:548; BAC docs/protocol.md:26-37 (battery byte 3 = percent, HW). **`0F` = factory reset and `1F` = keymap reset here** (KID section 5.11). F98 Pro V2 dongle: not found. Bluetooth has no configuration channel.

## 12. Dangers and recovery

| # | Danger | Evidence | Recovery |
|---|---|---|---|
| 1 | **Too many frames overwrites the menu graphics.** No bounds check in firmware | HW, 214 frames on an F108 Pro: PAR ai-docs/lcd-upload-investigation.md:399-480 | **None known.** Fn+Esc, firmware update and re-upload all failed; menus still work blind |
| 2 | Wrong resolution changes the total size, so the same overrun is possible | INF | Refuse any upload over 2231 pages |
| 3 | Interrupted upload freezes every key until all pages arrive; `F0` does not cancel | HW IGO test 14 | Unplug, replug, upload again in full. GHA docs/pantalla.md:38-40 cleared a stuck "loading" by sending the clock |
| 4 | Page count sent as one byte: commit FF, mixed frames | HW IGO test 13 | Upload again |
| 5 | Screen pages sent as control SET_REPORT crash the firmware | HW PAR lcd-upload-investigation.md:137-148 | Replug; use `write()` only |
| 6 | Two programs at once steal each other's replies | HW IGO test 6 | Exclusive lock |
| 7 | **`04 19` is not a read.** IGO's probes send it, but it begins/erases macros | DED, GHA, BAC | Never probe with it |
| 8 | `1F` in the vendor 33-byte command set reboots an F108 Pro to its bootloader (0c45:7140). KID calls `1F` "reset keymap" on the dongle | FIT docs/05-recovery.md:30, docs/06-protocol.md:109-110 | Never send |
| 9 | Unknown-opcode sweeps | INF | Allowlist only |
| 10 | Flash wear: effect writes persist even without commit | HW WSC docs/MACOS-800A.md:170-178 | Explicit Apply; use `20` for animation |

Bricking by ordinary configuration commands: **not found** (WSC README:33 reports none).
Last-resort firmware recovery is documented for the **AK820 only**: short two pads under the space bar while plugging in, then flash stock firmware (FPB README:101-127, 294-296). F98 Pro pads and a stock V2 image: **not found**. AULA's site offers firmware for the **V3 only**; do not use it on a V2.

## 13. Contradictions

| Topic | Positions | Use |
|---|---|---|
| Per-key colour order | RGB (HW, two siblings) vs BGR (static, F98 Pro) | test one key |
| Settings bytes 2-4 | DED docs/PROTOCOL.md:74, GHA: 2 = Win, 4 = Alt+Tab. IGO, BAC (HW), KID: 2 = Alt+Tab, 4 = Win | IGO |
| Sleep byte | WSC legacy.rs:103 uses 8 (key response); the rest 6 | 6 |
| Trailer | WSC legacy.rs:85 and PAR macro notes `55 AA`; the rest `AA 55` | `AA 55` |
| Screen slot | IGO 3; the rest 1 | 1 |
| Clock byte 10 | constant 04 (DED, WSC, GHA) vs weekday | weekday |
| Clock ending | WSC adds `F0`; the rest do not | none |
| Direction 2/3 | IGO 2 up, 3 down; DED 2 left/up, 3 right/down | test |
| `04 F5` | version vs colour read | do not use |
| Zero record, top layer | factory vs "no key" | test one key |
| Off | mode 0 vs brightness 0 | mode 0 |
