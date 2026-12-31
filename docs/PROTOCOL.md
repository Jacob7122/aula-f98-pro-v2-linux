# AULA F98 Pro V2 (0c45:800a) USB HID protocol reference

> Where this differs from [STOCK-PROTOCOL.md](STOCK-PROTOCOL.md), which was read from the V2's own firmware, that file is right.

Compiled 2026-12-31 from five open-source projects by reading only. Nothing here has been sent to the V2 keyboard.
**No source was tested on, or names, the F98 Pro V2.** Treat every WRITE as unproven on V2 until it is checked there.

## 0. Sources and evidence tags

| Tag | Repository @ commit | Target device | License |
| --- | --- | --- | --- |
| **G** | b-goose/aula-f98pro-linux @ a93790d | F98 Pro **V3** | MIT |
| **M** | thibaultmiclo/aula-driver @ abd11df | **EA75MAX** (not an F98) | MIT |
| **K** | WangPeng3215/keylight-studio @ a6b7a50 | F98 Pro **V3**; edits vendor XML files, no USB code | MIT |
| **D** | Dahuum/aula-studio @ f27dd54 | F98 Pro, **revision not stated**; static analysis of the vendor exe, never run on a keyboard | MIT |
| **O** | hello-nexus/openrgb-headless @ 22ab61a | **F75 Max**; "built blind", no device | GPL-2.0 (**facts only, copy no code**) |

File short names: `G/rgb` = aula_f98pro_rgb.py, `G/screen` = aula_f98pro_screen.py, `G/music` = aula_f98pro_music.py, `G/rtc` = aula_f98pro_rtc_sync.py, `G/proto` = docs/protocol.md; `M/protocol`, `M/hid`, `M/lcd`, `M/wireless`, `M/keycodes` = aula/*.py; `D/F98` = docs/F98_RESEARCH.md, `D/f98.rs`, `D/sonix.rs` = crates/aula-models/src/*, `D/MM` = docs/MULTI_MODEL_RESEARCH.md, `D/S75` = docs/S75_READ_CONTRACT.md; `O/ctl`, `O/rgb`, `O/det` = AULAKeyboardController.cpp, RGBController_AULAKeyboard.cpp, AULAKeyboardControllerDetect.cpp. Numbers after `:` are lines at those commits.

Status tags:

- **CODE**: seen in code or in a written protocol note; no specific hardware claim.
- **HW-V3**: G's code. G says its notes are taken from its own measurements (G/proto:3). That is one blanket statement, not a per-feature test log.
- **HW-EA75**: M's README table says "tested on hardware" (EA75MAX).
- **STATIC**: D read it out of a vendor executable; never run on hardware.
- **INF**: inferred by me.

### Which hardware revision each source covers

| Source | V1 | V2 | V3 |
| --- | --- | --- | --- |
| G, K | no | no | **yes** (G/README.md:1, K/README.md:3) |
| M | no F98 at all | | |
| D | probably (INF) | no evidence | no: it lists the V3 firmware package but did not download it (D/data/download-catalog.json:390-400) |
| O | matches any 0c45:800a with usage FF13:0001 (O/det:20-23, 53), so it would also attach to a V2, labelled "AULA F75 Max". Its LED order comes from an "F98Pro.js" of unstated revision (O/rgb:21-28) | | |

- D's vendor package declares the product string exactly `AULA-F98Pro` (D/F98:16). The device here says `AULA-F98Pro V2`. In the related S75 Pro executable the match is exact and case-sensitive (D/S75:25). So that package probably does not accept a V2 (INF).
- bcdDevice `0101` is not mentioned in any source.
- `0c45:800a` is shared by the S75 Pro, F108 Pro, F75 Max, EA75MAX and F98 Pro (D/S75:13-15, O/det:20-21, M/hid:22-23). **Identify the keyboard by product string, never by VID:PID alone.**

## 1. Transport

### 1.1 Interfaces

| If | Usage | Use | Evidence |
| --- | --- | --- | --- |
| 0 | keyboard | boot keyboard | M/hid:5 |
| 1 | several | consumer, system, NKRO, mouse | M/hid:6 |
| 2 | FF68:0061 | screen data, 4096-byte **output** reports; 64-byte input reports as acks | G/screen:27,31, G/proto:12, M/hid:7,138-141 |
| 3 | FF13:0001 | all configuration, 64-byte **feature** reports | G/proto:8, G/rtc:21-22, M/hid:8 |

The V2's report descriptors (read from sysfs) match this: if2 has 64 in / 4096 out, if3 has 64 in / 64 out / 64 feature, neither has a report ID. Interface 1 has report IDs 1 (NKRO bitmap), 2 (system), 3 (consumer), 5 (vendor page FFFF, 7 input bytes) and 6 (mouse).

Unknown: in the S75 Pro vendor app a passive reader handles input data beginning `05`, sometimes `A6`, "associated with notifications/control handling" (D/S75:92). Report ID 5 on interface 1 may be that stream (INF). Its contents: not found.

### 1.2 Feature reports (interface 3)

| Item | Value | Evidence |
| --- | --- | --- |
| Write | `HIDIOCSFEATURE(65)` = `0xC0414806`; buffer = `00` + 64 payload bytes | M/hid:47-48,123-128; G/rtc:168-171,209-210; same 65-byte framing in the F98 exe, D/F98:57. HW-V3, HW-EA75 (hex values INF) |
| Read | `HIDIOCGFEATURE(65)` = `0xC0414807`; buffer[0]=`00`; drop the first returned byte | M/hid:130-135; G/rtc:173-187; G/screen:153-161. HW-V3, HW-EA75 |
| Forgetting the leading `00` | shifts the whole report by one byte | G/rtc:209 |
| Errno 11 / 16 on read | retry every 10 ms until a timeout of 0.6 to 1 s | G/rtc:182-185; G/screen:162-165 |
| Exclusive use | `flock(LOCK_EX)` on the node for a whole transaction | M/hid:114-116 |

**All offsets below are payload offsets (0..63), without the leading `00`.** Always send the full 64 bytes, zero padded. (G/music:60-61,282-290 sends shorter buffers for `04 20` and `04 02`; do not copy that. INF)

O uses output reports plus `hid_read` on the same collection instead (O/ctl:92-118,140,163-164). It was never tried on a device (O/rgb:31). Use feature reports.

### 1.3 Command packet, ack, checksum

| Offset | Meaning |
| --- | --- |
| 0 | `04` for every command packet |
| 1 | command |
| 2 | sub-parameter: `01` for `04 17`, slot for `04 72`, else 0 |
| 8 (and 9 for `04 72`) | number of data reports or pages that follow, little endian |
| others | 0 |

(M/protocol:52-57,335-339; D/sonix.rs:76-82; CODE)

**Ack**: read the feature report after the write. The reply repeats the command and has **byte 3 = `01`**: for example `04 18` gives `04 18 00 01 00...` and `04 28 .. [8]=01` gives `04 28 00 01 00 00 00 00 01`. G/rtc:37-48,213-219 requires an exact match (HW-V3); M/protocol:335-339 checks bytes 1 and 3 (HW-EA75); the S75 exe tests the same byte (D/S75:71, STATIC).

**Checksum: none.** Data blocks carry the literal marker `AA 55` (D/F98:78; M/protocol:22). Its position differs per block:

| Block | Marker at |
| --- | --- |
| lighting (64 bytes) | 14, 15 |
| settings, clock (64 bytes) | 62, 63 |
| 576-byte tables (remap, stored per-key) | 574, 575 |
| macros | last 2 bytes of the last report |
| live colour (512 bytes) | **no marker** (G/proto:46) |

### 1.4 Transaction and delays

General form: `04 18` begin, `04 xx` command, data reports, `04 02` apply, `04 F0` finish.

| Feature | `04 18` | Command | Data reports | `04 02` | `04 F0` | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Lighting | yes | `04 13` [8]=1 | 1 | yes | yes | G/rgb:88-99; M/protocol:362-369; D/F98:88 |
| Per-key, stored | yes | `04 23` [8]=9 | 9 | yes | yes | M/protocol:384-388; D/F98:104 |
| Live colour | **no** | `04 20` [8]=8 | 8 | yes | **no** | G/music:282-291; D/MM:128 |
| Remap base / Fn | yes | `04 11` / `04 27` [8]=9 | 9 | yes | yes | M/protocol:390-395; D/MM:138 |
| Settings | yes | `04 17` [2]=1 [8]=1 | 1 | yes | **no** | M/protocol:397-401 |
| Macros | **`04 19` instead** | `04 15` [8]=count | n | yes | **no** | M/protocol:403-410; D/MM:140 |
| Clock | yes | `04 28` [8]=1 | 1 | yes | **no** | G/rtc:190-195; M/protocol:412-416 |
| Screen | yes | `04 72` | pages on **if2** | yes | **no** | G/screen:308-345; M/protocol:418-436 |
| Colour readback | not stated | `04 F5` [8]=9 | 9 **reads** | yes | no | D/S75:46-74 |

The exact meaning of `04 F0` is unknown (D/sonix.rs:92-95). No source proves which step writes to flash (D/sonix.rs:88).

| Delay | Value | Evidence |
| --- | --- | --- |
| After each write, and after each read | 35 ms (vendor `cmd_delaytime`) | M/protocol:23,322-333 |
| Same, clock | 36 ms | G/rtc:23,211,220 |
| Same, lighting | 50 ms, then 40 ms | G/rgb:73-85 |
| Before and after macro data | extra 30 ms | M/protocol:407-409 |
| Live colour | 3 ms after each write | G/music:36,282-291 |
| Screen: after begin / after metadata / before the final `04 02` | 200 / 50 / 100 ms | G/screen:317,329,342 |
| Screen: per page | 100 ms, or wait up to 300 ms for the input report | G/screen:340,365; M/protocol:428-431 |

**Reads after writes.** G says every write must be followed by a read or later writes may be lost (G/proto:11). In practice neither source reads after every data page: both read once after the last page of a table (G/music:285-288; M/protocol:341-344). M does not read after the lighting data, the settings data, or the lighting `04 F0` (M/protocol:362-369,397-401). Safe rule (INF): read and check the ack after every `04 xx` packet and after the last data page.

## 2. Commands

### 2.0 Summary

| Bytes | Dir | Purpose | Best evidence |
| --- | --- | --- | --- |
| `04 18` | WRITE | begin | HW-V3, HW-EA75 |
| `04 02` | WRITE | apply | HW-V3, HW-EA75 |
| `04 F0` | WRITE | finish | HW-V3, HW-EA75 |
| `04 13` | WRITE | lighting effect | HW-V3, HW-EA75, STATIC (F98) |
| `04 20` | WRITE | live per-key colour | HW-V3 |
| `04 23` | WRITE | stored per-key colour | HW-EA75, STATIC (F98) |
| `04 11` / `04 27` | WRITE | remap base / Fn | HW-EA75 |
| `04 19`, `04 15` | WRITE | macros | HW-EA75 |
| `04 17` | WRITE | settings | Win lock HW-EA75, rest CODE |
| `04 28` | WRITE | clock | HW-V3, HW-EA75 |
| `04 72` | WRITE | screen | HW-V3 (blanket claim only) |
| `04 F5` | READ | per-key colour | STATIC only |

`04 18` followed by `04 F0`, checking the ack, is M's presence check (M/protocol:357-360). It changes no settings in M's use.

### 2.1 Device info, firmware version, battery: not found

No source has a command for firmware version, model identity or battery. M says the keyboard "never reports its configuration" (M/protocol:7-8). D found no wired read selector for settings, keymaps, macros or identity in the S75 exe (D/S75:90). USB descriptors are the only identification found. **There is no known way to back up the keyboard's current settings**, so the app must keep its own copy.

### 2.2 Lighting effect: WRITE

`04 18` / `04 13 00 00 00 00 00 00 01` / data / `04 02` / `04 F0`

| Data offset | Field | Range |
| --- | --- | --- |
| 0 | effect id | 0..19 |
| 1, 2, 3 | **R, G, B** | 0..255 |
| 4..7 | 0 | |
| 8 | colourful / rainbow | 0 = use RGB, 1 = rainbow |
| 9 | brightness | 0..5 |
| 10 | speed | 0..5 |
| 11 | direction | see below |
| 12, 13 | 0 | |
| 14, 15 | `AA 55` | |
| 16..63 | 0 | |

Evidence: G/rgb:47-60, G/proto:28-36 (HW-V3); M/protocol:64-79 (HW-EA75); D/F98:63-76, D/f98.rs:27-40 (STATIC, F98 exe). All three agree. For effect 0, G and M leave 1..11 at zero.

Example, static red, brightness 5, speed 3: `01 FF 00 00 00 00 00 00 00 05 03 00 00 00 AA 55` then zeros (M tests/test_protocol.py:9-12).

| Id | Name | Bright. | Speed | Colour | Direction (M) |
| ---: | --- | --- | --- | --- | --- |
| 0 | Off | no | no | no | |
| 1 | Static | yes | no | yes | |
| 2 | SingleOn | yes | yes | yes | |
| 3 | SingleOff | yes | yes | yes | |
| 4 | Glittering | yes | yes | yes | |
| 5 | Falling | yes | yes | yes | |
| 6 | Colourful | yes | yes | no | |
| 7 | Breath | yes | yes | yes | |
| 8 | Spectrum | yes | yes | no | |
| 9 | Outward | yes | yes | yes | |
| 10 | Scrolling | yes | yes | yes | left/right |
| 11 | Rolling | yes | yes | yes | up/down |
| 12 | Rotating | yes | yes | yes | up/down |
| 13 | Explode | yes | yes | yes | |
| 14 | Launch | yes | yes | yes | |
| 15 | Ripples | yes | yes | yes | |
| 16 | Flowing | yes | yes | yes | up/down |
| 17 | Pulsating | yes | yes | yes | |
| 18 | Tilt | yes | yes | yes | up/down |
| 19 | Shuttle | yes | yes | yes | |

Names and capabilities: D/F98:26-47 (F98 exe) and M/protocol:29-45 (EA75MAX exe) agree. The direction column is M only. M sends direction as 0 or 1 (M/protocol:77); G accepts 0..3 (G/rgb:108) without saying what they do; D leaves the meaning open (D/F98:53). Which value means which way: not found.

Side light or underglow: M says it is firmware-controlled and reachable only through Fn shortcuts on the EA75MAX (M/README.md:41-43). For the F98: not found.

### 2.3 Stored per-key colour: WRITE

M sends two transactions (M/protocol:371-388, HW-EA75):

1. Lighting transaction (2.2) with data `[0]=80`, `[9]=brightness 0..5`, `[14..15]=AA 55`, rest 0. This selects custom mode.
2. `04 18` / `04 23 00 00 00 00 00 00 09` / 9 reports = 576 bytes / `04 02` / `04 F0`.

576-byte table: the record for a key sits at `index * 4`; unused slots are 0; `AA 55` at 574..575.

| Record byte | M (tested, EA75MAX) | D (static, F98 exe) |
| --- | --- | --- |
| 0 | light index | light index |
| 1 | **R** | **B** |
| 2 | G | G |
| 3 | **B** | **R** |

M: M/protocol:82-90. D: D/F98:92-100, D/f98.rs:65-88. **Unresolved conflict for the F98: test one key with pure red first.** Keys missing from the table go dark (M/protocol:372-373).

Page count and `04 23` selector: M and D agree (D/F98:104).

### 2.4 Live (streamed) per-key colour: WRITE, not stored

One frame (G/music:282-291, G/proto:38-50, HW-V3):

1. `04 20 00 00 00 00 00 00 08`, wait 3 ms, read.
2. 8 reports = 512 bytes, 3 ms after each; read once after the eighth.
3. `04 02`, wait 3 ms, read.

Table: 128 slots of 4 bytes, `[index, R, G, B]` at offset `index * 4`; unused slots 0; **no `AA 55`** (G/proto:45-47; G/music:276-280).

- Must be sent continuously. When it stops, the keyboard returns to its built-in effect within a few hundred ms (G/proto:40).
- Frame rate: G allows 1..20 fps and recommends 12..16 (G/music:297,307-308; G/README.md:56,98).
- Record placement: G uses `index * 4`. The S75 exe (D/MM:128) and O (O/rgb:191-208) pack records one after another. Each record carries its own index, so both may work (INF); use G's form.
- Channel order R, G, B: G and O (O/rgb:205-208). D gives S75 channel order as unknown (D/sonix.rs:151).
- O claims the firmware shows a frame only after the full set of reports (O/rgb:21-26); O was untested.

### 2.5 Read back per-key colour: READ, untested

`04 F5 00 00 00 00 00 00 09`. From the **S75 Pro** exe (D/S75:46-74, STATIC):

1. Send the request, wait 5 ms.
2. The vendor app first tries a 9-byte GET_FEATURE, then retries with 65 bytes up to ten times, 5 ms apart.
3. Require payload byte 3 = `01`.
4. Read 9 more 64-byte feature reports, 3 ms apart: 576 bytes.
5. Send `04 02`.

The F98 exe also uses `04 F5` with 9 pages; the author calls its first-read length and ack handling "a material unresolved safety issue" (D/F98:106). M lists `04 F5` as "colour readback" but does not implement it (M/README.md:123). The closing `04 02` may have effects of its own (D/S75:86).

### 2.6 Key remap: WRITE

`04 18` / `04 11` (base) or `04 27` (Fn), `[8]=09` / 9 reports = 576 bytes / `04 02` / `04 F0`. M/protocol:390-395 (HW-EA75); D/MM:138 (S75, STATIC). Not verified for any F98.

- Record for a key at `index * 4`; `AA 55` at 574..575 (M/protocol:170-177).
- **The whole layer is replaced each time.** `00 00 00 00` means "default" in M (M/protocol:111-112).
- Layers found: base and Fn only. Any other layer: not found.
- Some models reserve Fn-layer keys; the vendor XML marks them `fnlayer_disable="1"` (M/tools/layout_from_vendor.py:43). The F98 list: not found. D protects the Fn key itself, index 96 (D/F98:18); do the same.

| Action | Bytes | Evidence |
| --- | --- | --- |
| Default | `00 00 00 00` | M/protocol:111 |
| Disable | `05 03 00 00` | M/protocol:113 |
| Key, with optional modifiers | `02 mods usage 00` | M/protocol:115-118 |
| Modifier alone | `02 bit 00 00` | M/protocol:116-117 |
| Media key (one-byte consumer usage) | `03 usage 00 00` | M/protocol:119 |
| Macro | `06 macro mode count` | M/protocol:123 |
| Mouse | `07 buttons wheel 00` | M/protocol:121; M/keycodes:36-41 |
| Special | `01 p1 p2 00` | M/protocol:125; M/keycodes:43-47 |

- Modifier bits: usage E0+i is bit i: LCtrl 01, LShift 02, LAlt 04, LWin 08, RCtrl 10, RShift 20, RAlt 40, RWin 80 (M/keycodes:27).
- Consumer: play/pause CD, stop B7, previous B6, next B5, volume up E9, down EA, mute E2 (M/keycodes:31-34).
- Mouse: left `07 01 00 00`, right `07 02 00 00`, middle `07 04 00 00`, wheel up `07 00 01 00`, wheel down `07 00 FF 00`.
- Special: Caps Lock `01 01 02 00`, Num Lock `01 01 01 00`, Scroll Lock `01 01 04 00`, Calculator `01 03 01 00`.
- Macro number starts at 0 (M/protocol:163 shows number + 1). Mode: 0 once, 1 N times (`count`), 2 toggle, 3 while held, 4 click (M/protocol:106; M/README.md:141-142).
- Knob remap: not found.

### 2.7 Macros: WRITE

M/protocol:211-276,403-410 (HW-EA75). D/MM:140-142 found the same format in the S75 exe (STATIC).

`04 19` / `04 15 00 00 00 00 00 00 <reports>` / 30 ms / data / 30 ms / `04 02`. No `04 18`, no `04 F0`. **All macros are sent together and replace the old set.**

| Offset in data | Content |
| --- | --- |
| 0..399 | 100 pointers of 4 bytes: u16 LE offset of the macro, then `00 00`. An empty macro is `FF FF FF FF`. Slots after the last macro stay `00` in M |
| 400.. | macros, one after another |

Each macro: u16 LE record count, 6 zero bytes, then records of 4 bytes. Every event is an action record followed by a delay record, and **both are counted**.

| Record | Bytes |
| --- | --- |
| Key down / up | `00 00 usage B0` / `00 00 usage 30` |
| Mouse down / up | `00 00 button 90` / `00 00 button 10` (left 1, right 2, middle 4) |
| Delay | `lo hi 00 50`, ms, minimum 10, maximum 65535; waits after the event |

- Reports to send: `end // 64 + 1` if `end % 64 == 0`, else `end // 64 + 2`, where `end` is the offset after the last macro. `AA 55` goes in the last 2 bytes (M/protocol:270-276).
- Limits: 100 macros; `(macros + events) * 8 <= 2700`; buffer at most 0xE00 bytes (M/protocol:25-27,251-273).
- Example, A down 10 ms, A up 300 ms: `00 00 04 B0 0A 00 00 50 00 00 04 30 2C 01 00 50` (M tests/test_protocol.py:55-65).
- Remap bindings refer to macros by position, so resend the remap tables when the order changes (M/protocol:105; M/aula/profile.py:78-80).

### 2.8 Settings (sleep, debounce, locks): WRITE

`04 18` / `04 17 01 00 00 00 00 00 01` / data / `04 02`. M/protocol:184-204,397-401.

| Data offset | Field | Values | Status |
| --- | --- | --- | --- |
| 0, 1 | `00 01` | fixed | |
| 2 | Win key lock | 0 / 1 | HW-EA75 |
| 3 | Alt+F4 lock | 0 / 1 | CODE, "not yet confirmed" |
| 4 | Alt+Tab lock | 0 / 1 | CODE, "not yet confirmed" |
| 5 | Fn mode | 0 hold, 1 toggle | CODE, "not yet confirmed" |
| 6 | Sleep | 0 never, 1 = 1 min, 2 = 5 min, 3 = 30 min | CODE, "not yet confirmed" |
| 7 | 0 | meaning not found | |
| 8 | Key response (debounce) | 0..4: about 2-3, 5-6, 8-9, 13-14, 17-18 ms | CODE, "not yet confirmed" |
| 62, 63 | `AA 55` | | |

Status column: M/README.md:27-28. All fields are written together and cannot be read back. F98: not verified by any source.
Polling rate and game mode (beyond these locks): not found.

### 2.9 Clock: WRITE

`04 18` / `04 28 00 00 00 00 00 00 01` / data / `04 02`. G/rtc:25-66,188-195 (HW-V3); M/protocol:283-295,412-416 (HW-EA75).

| Data offset | Field |
| --- | --- |
| 0, 1, 2 | `00 01 5A` |
| 3 | year - 2000 |
| 4, 5 | month, day |
| 6, 7, 8 | hour (24 h), minute, second |
| 9 | 0 |
| 10 | weekday, Sunday = 0 (M); constant `05` (G) |
| 62, 63 | `AA 55` |

- All values are plain binary, not BCD. 2026-09-19 16:49:38, a Saturday: `00 01 5A 1A 09 13 10 31 26 00 06` (M tests/test_protocol.py:79-82).
- On the V3 the reply to the data packet is an exact echo of it (G/rtc:193,213-215; G/proto:85).
- M resyncs every 10 minutes because the clock "drifts and resets when unpowered" (M/aula/gui/page_screen.py:100; M/aula/cli.py daemon).

### 2.10 Screen image and animation: WRITE

| Item | F98 Pro V3 (G) | EA75MAX (M) |
| --- | --- | --- |
| Resolution | **240 wide x 135 high** (G/screen:28, from the vendor layout XML, :4-5) | 135 x 240 (M/data/ea75max.json) |
| Pixel | RGB565, **little endian**, row by row from top left (G/screen:216-226) | same (M/lcd:7,36-47) |
| Bytes per frame | 64800 | 64800 |
| Header | 256 bytes | 256 |
| Frame limit | **141** (G/screen:32) | 141 |
| Page | 4096 bytes on if2 | same |
| Slot | default 1; vendor `gif_count=1` (G/screen:5,33) | 1 (M/protocol:418) |
| Hardware claim | blanket HW-V3 | **never run on hardware** (M/README.md:30) |

Buffer:

| Offset | Content |
| --- | --- |
| 0 | frame count, 1..141 |
| 1..N | delay byte per frame |
| up to 255 | unused: `00` (G/screen:291-294), `FF` (M/lcd:89) |
| 256 + i * 64800 | frame i |
| end | pad to a multiple of 4096: `00` (G), `FF` (M/lcd:100) |

- **Delay unit conflict:** G uses 2 ms (`round(seconds * 500)`, G/screen:229-230, G/proto:73). M uses 20 ms (`round(ms / 20)`, M/lcd:5,92). Both clamp to 1..255. Factor of ten: must be measured on the V2.
- 1 frame = 16 pages. 141 frames = 9,137,056 bytes = **2231 pages, the hard maximum** (M tests/test_protocol.py:120-121; recomputed).
- A still image is one frame. G uses delay byte 50 for it (G/screen:364).

Upload:

1. Empty the if2 input queue (G/screen:309; M/hid:153-155).
2. if3: `04 18`, read ack, wait 200 ms (G).
3. if3: `04 72 <slot> 00 00 00 00 00 <pages lo> <pages hi>`, read ack, wait 50 ms (G/screen:319-329; M/protocol:427).
4. if2: write each page with `write()`: **`00` + 4096 bytes = 4097 bytes** (M/hid:157-162). Then wait for a 64-byte input report, up to 300 ms (M/protocol:428-431), or pause 100 ms (G/screen:340). M expects one report per page but only logs a miss. The content of that report: not found.
5. Wait 100 ms; if3: `04 02` (G/screen:342-344).

**Do not copy G's page write.** G/screen:200-205,333 writes 4096 bytes with no leading `00`. Linux drops the first byte of an output report when it is `00` (kernel drivers/hid/usbhid/hid-core.c, `usbhid_output_report`; Documentation/hid/hidraw.rst). A page that starts with a `00` byte, for example a black pixel, is then sent one byte short, while `write()` still reports 4096 (INF from kernel source). M's 4097-byte form is correct.

Transfer time at 100 ms per page: about 1.6 s for one frame, 3 min 43 s for 141 frames (INF).

G describes the result as the **power-on animation**: it appears after a power cycle, or when the knob is turned to the animation page (G/screen:12-13,449). Separate still-image slots, reading the screen back, brightness or menu control: not found.

### 2.11 Factory reset: not found

No source has a reset command, and none should be guessed. "Reset" in M only sends an empty remap table (M/README.md:75).

### 2.12 2.4 GHz dongle and Bluetooth

- 2.4 GHz, M: a different protocol, decoded and unit-tested but **no dongle tested** (M/README.md:32). 32-byte packets `[cmd, length, index, up to 28 data bytes, checksum]`, checksum = sum of bytes 0..30 mod 256 (M/wireless:1-46). Commands: 05 lighting, 07 settings, 09 macros, 0C clock, 10 remap, 12 Fn remap, 14 per-key (M/wireless:28-34).
- 2.4 GHz, G: says the vendor channel works over cable or dongle (G/README.md:28, G/rgb:18), but its own error text asks for the cable (G/rtc:145).
- Bluetooth: no configuration channel (G/README.md:28; M/README.md:35-39).
- Support the USB cable only.

## 3. Key-index map

The F98 layout has **95 lit keys**, not 98. The remap index and light index are equal for every key (D/F98:18; D/data/models.json:11053-12202). I compared the lists by script:

- D (vendor `KeyboardLayout.xml`, F98 Pro) and G (vendor `rgb-keyboard.xml`, V3, G/music:38-53): the same 95 indices.
- O's F98 frame order (O/rgb:102-110): the same set except 0x20 (NumLock).
- M's EA75MAX table: same usage at every index it shares. It has two others: Home 117 and End 120.
- K lists the same 95 HID usages, Fn as vendor code 175 = 0xAF (K/src/adapters/f98/layout.ts:14-53), and no indices.

So V3 and the unlabelled F98 Pro share one map. That the V2 uses it too is likely but INF. Quick check: light P (47) and R (41) live, as G does (G/proto:56-59).

Table offset = index * 4, for live, stored-colour and remap tables. x, y, w, h are the vendor drawing coordinates from D's models.json. Row numbers are from G; G puts Num + on row 2 and Num Enter on row 4, and both are two rows tall.

| Row | Key | HID usage | Index | Hex | Offset | x, y, w, h |
| --- | --- | --- | ---: | --- | ---: | --- |
| 0 | Esc | 0x29 | 1 | 0x01 | 4 | 0, 0, 31, 31 |
| 0 | F1 | 0x3A | 2 | 0x02 | 8 | 47, 0, 31, 31 |
| 0 | F2 | 0x3B | 3 | 0x03 | 12 | 86, 0, 31, 31 |
| 0 | F3 | 0x3C | 4 | 0x04 | 16 | 124, 0, 31, 31 |
| 0 | F4 | 0x3D | 5 | 0x05 | 20 | 162, 0, 31, 31 |
| 0 | F5 | 0x3E | 6 | 0x06 | 24 | 204, 0, 31, 31 |
| 0 | F6 | 0x3F | 7 | 0x07 | 28 | 243, 0, 31, 31 |
| 0 | F7 | 0x40 | 8 | 0x08 | 32 | 280, 0, 31, 31 |
| 0 | F8 | 0x41 | 9 | 0x09 | 36 | 318, 0, 31, 31 |
| 0 | F9 | 0x42 | 10 | 0x0A | 40 | 361, 0, 31, 31 |
| 0 | F10 | 0x43 | 11 | 0x0B | 44 | 399, 0, 31, 31 |
| 0 | F11 | 0x44 | 12 | 0x0C | 48 | 437, 0, 31, 31 |
| 0 | F12 | 0x45 | 13 | 0x0D | 52 | 473, 0, 31, 31 |
| 0 | Delete | 0x4C | 119 | 0x77 | 476 | 518, 0, 31, 31 |
| 1 | Grave | 0x35 | 19 | 0x13 | 76 | 0, 49, 31, 31 |
| 1 | 1 | 0x1E | 20 | 0x14 | 80 | 38, 49, 31, 31 |
| 1 | 2 | 0x1F | 21 | 0x15 | 84 | 75, 49, 31, 31 |
| 1 | 3 | 0x20 | 22 | 0x16 | 88 | 112, 49, 31, 31 |
| 1 | 4 | 0x21 | 23 | 0x17 | 92 | 149, 49, 31, 31 |
| 1 | 5 | 0x22 | 24 | 0x18 | 96 | 186, 49, 31, 31 |
| 1 | 6 | 0x23 | 25 | 0x19 | 100 | 224, 49, 31, 31 |
| 1 | 7 | 0x24 | 26 | 0x1A | 104 | 262, 49, 31, 31 |
| 1 | 8 | 0x25 | 27 | 0x1B | 108 | 299, 49, 31, 31 |
| 1 | 9 | 0x26 | 28 | 0x1C | 112 | 336, 49, 31, 31 |
| 1 | 0 | 0x27 | 29 | 0x1D | 116 | 372, 49, 31, 31 |
| 1 | - | 0x2D | 30 | 0x1E | 120 | 408, 49, 31, 31 |
| 1 | = | 0x2E | 31 | 0x1F | 124 | 446, 49, 31, 31 |
| 1 | Backspace | 0x2A | 103 | 0x67 | 412 | 482, 49, 68, 31 |
| 1 | NumLock | 0x53 | 32 | 0x20 | 128 | 571, 49, 31, 31 |
| 1 | Num / | 0x54 | 33 | 0x21 | 132 | 607, 49, 31, 31 |
| 1 | Num * | 0x55 | 34 | 0x22 | 136 | 644, 49, 31, 31 |
| 1 | Num - | 0x56 | 122 | 0x7A | 488 | 679, 49, 31, 31 |
| 2 | Tab | 0x2B | 37 | 0x25 | 148 | 0, 86, 50, 31 |
| 2 | Q | 0x14 | 38 | 0x26 | 152 | 60, 86, 31, 31 |
| 2 | W | 0x1A | 39 | 0x27 | 156 | 97, 86, 31, 31 |
| 2 | E | 0x08 | 40 | 0x28 | 160 | 133, 86, 31, 31 |
| 2 | R | 0x15 | 41 | 0x29 | 164 | 169, 86, 31, 31 |
| 2 | T | 0x17 | 42 | 0x2A | 168 | 205, 86, 31, 31 |
| 2 | Y | 0x1C | 43 | 0x2B | 172 | 242, 86, 31, 31 |
| 2 | U | 0x18 | 44 | 0x2C | 176 | 278, 86, 31, 31 |
| 2 | I | 0x0C | 45 | 0x2D | 180 | 315, 86, 31, 31 |
| 2 | O | 0x12 | 46 | 0x2E | 184 | 353, 86, 31, 31 |
| 2 | P | 0x13 | 47 | 0x2F | 188 | 389, 86, 31, 31 |
| 2 | [ | 0x2F | 48 | 0x30 | 192 | 426, 86, 31, 31 |
| 2 | ] | 0x30 | 49 | 0x31 | 196 | 462, 86, 31, 31 |
| 2 | Backslash | 0x31 | 67 | 0x43 | 268 | 501, 86, 48, 31 |
| 2 | Num 7 | 0x5F | 50 | 0x32 | 200 | 571, 86, 31, 31 |
| 2 | Num 8 | 0x60 | 51 | 0x33 | 204 | 607, 86, 31, 31 |
| 2 | Num 9 | 0x61 | 52 | 0x34 | 208 | 644, 86, 31, 31 |
| 2 | Num + | 0x57 | 123 | 0x7B | 492 | 679, 86, 31, 65 |
| 3 | Caps | 0x39 | 55 | 0x37 | 220 | 0, 122, 65, 31 |
| 3 | A | 0x04 | 56 | 0x38 | 224 | 69, 122, 31, 31 |
| 3 | S | 0x16 | 57 | 0x39 | 228 | 107, 122, 31, 31 |
| 3 | D | 0x07 | 58 | 0x3A | 232 | 143, 122, 31, 31 |
| 3 | F | 0x09 | 59 | 0x3B | 236 | 179, 122, 31, 31 |
| 3 | G | 0x0A | 60 | 0x3C | 240 | 215, 122, 31, 31 |
| 3 | H | 0x0B | 61 | 0x3D | 244 | 251, 122, 31, 31 |
| 3 | J | 0x0D | 62 | 0x3E | 248 | 287, 122, 31, 31 |
| 3 | K | 0x0E | 63 | 0x3F | 252 | 324, 122, 31, 31 |
| 3 | L | 0x0F | 64 | 0x40 | 256 | 361, 122, 31, 31 |
| 3 | ; | 0x33 | 65 | 0x41 | 260 | 398, 122, 31, 31 |
| 3 | ' | 0x34 | 66 | 0x42 | 264 | 435, 122, 31, 31 |
| 3 | Enter | 0x28 | 85 | 0x55 | 340 | 474, 122, 76, 31 |
| 3 | Num 4 | 0x5C | 68 | 0x44 | 272 | 571, 122, 31, 31 |
| 3 | Num 5 | 0x5D | 69 | 0x45 | 276 | 607, 122, 31, 31 |
| 3 | Num 6 | 0x5E | 70 | 0x46 | 280 | 644, 122, 31, 31 |
| 4 | Shift L | 0xE1 | 73 | 0x49 | 292 | 0, 160, 80, 31 |
| 4 | Z | 0x1D | 74 | 0x4A | 296 | 88, 160, 31, 31 |
| 4 | X | 0x1B | 75 | 0x4B | 300 | 124, 160, 31, 31 |
| 4 | C | 0x06 | 76 | 0x4C | 304 | 160, 160, 31, 31 |
| 4 | V | 0x19 | 77 | 0x4D | 308 | 196, 160, 31, 31 |
| 4 | B | 0x05 | 78 | 0x4E | 312 | 232, 160, 31, 31 |
| 4 | N | 0x11 | 79 | 0x4F | 316 | 268, 160, 31, 31 |
| 4 | M | 0x10 | 80 | 0x50 | 320 | 305, 160, 31, 31 |
| 4 | , | 0x36 | 81 | 0x51 | 324 | 342, 160, 31, 31 |
| 4 | . | 0x37 | 82 | 0x52 | 328 | 379, 160, 31, 31 |
| 4 | / | 0x38 | 83 | 0x53 | 332 | 417, 160, 31, 31 |
| 4 | Shift R | 0xE5 | 84 | 0x54 | 336 | 456, 160, 57, 31 |
| 4 | Up | 0x52 | 101 | 0x65 | 404 | 525, 166, 31, 31 |
| 4 | Num 1 | 0x59 | 86 | 0x56 | 344 | 571, 160, 31, 31 |
| 4 | Num 2 | 0x5A | 87 | 0x57 | 348 | 607, 160, 31, 31 |
| 4 | Num 3 | 0x5B | 88 | 0x58 | 352 | 644, 160, 31, 31 |
| 4 | Num Enter | 0x58 | 106 | 0x6A | 424 | 679, 160, 31, 66 |
| 5 | Ctrl L | 0xE0 | 91 | 0x5B | 364 | 0, 196, 42, 31 |
| 5 | Win L | 0xE3 | 92 | 0x5C | 368 | 49, 196, 42, 31 |
| 5 | Alt L | 0xE2 | 93 | 0x5D | 372 | 94, 196, 42, 31 |
| 5 | Space | 0x2C | 94 | 0x5E | 376 | 143, 196, 223, 31 |
| 5 | Alt R | 0xE6 | 95 | 0x5F | 380 | 370, 196, 31, 31 |
| 5 | Fn | none (vendor AF) | 96 | 0x60 | 384 | 407, 196, 31, 31 |
| 5 | Ctrl R | 0xE4 | 98 | 0x62 | 392 | 444, 196, 31, 31 |
| 5 | Left | 0x50 | 99 | 0x63 | 396 | 488, 205, 31, 31 |
| 5 | Down | 0x51 | 100 | 0x64 | 400 | 525, 205, 31, 31 |
| 5 | Right | 0x4F | 102 | 0x66 | 408 | 562, 205, 31, 31 |
| 5 | Num 0 | 0x62 | 104 | 0x68 | 416 | 607, 196, 31, 31 |
| 5 | Num . | 0x63 | 105 | 0x69 | 420 | 644, 196, 31, 31 |

Unused indices in 1..123: 14-18, 35, 36, 53, 54, 71, 72, 89, 90, 97, 107-118, 120, 121. Index 0 is never used.

The knob has no index in any source. For drawing, prefer the coordinates above: K's hand-made geometry overlaps (its Num . and Num Enter share a cell).

## 4. DANGER

| # | Danger | Reported consequence | Rule for the app | Source |
| --- | --- | --- | --- | --- |
| 1 | More than **141 frames / 2231 pages** in a screen upload | Firmware writes to SPI flash with **no bounds check** and overwrites its built-in menu graphics. **Permanent, no known recovery.** Reported on the F108 Pro | Check the limit when building and again just before sending. Check that the header count matches the page count. No override | M/lcd:10-13,103-117; M/README.md:92-104 |
| 2 | Sending screen pages as control transfers (SET_REPORT) on if2 | "Crashes the firmware" | Only `write()` on the if2 node; never `HIDIOCSOUTPUT` or a feature ioctl there | M/hid:138-141; M/README.md:115-117 |
| 3 | Interrupted screen upload | Keyboard stays waiting for data | Unplug and replug USB **once**; do not retry repeatedly. Do not close the app or unplug during an upload | G/screen:13,445; G/README.md:99; G/proto:77 |
| 4 | Screen slot other than 1 | Not reported. Vendor `gif_count=1` and there is no bounds check, so another slot may point elsewhere in flash | Fix the slot at 1 | G/screen:5,33 (danger is INF) |
| 5 | Partial remap table | The whole layer is replaced; wrong data "could disable keys" | Always build the full table, never remap Fn (96), keep a "restore defaults" action that sends the empty table | D/MM:138; D/F98:18 |
| 6 | Bluetooth "OTA Channel" GATT service | Firmware update path | Never touch | M/README.md:37-39 |
| 7 | Vendor firmware updater, e.g. the "F98 pro v3 Firmware" package | Not run by anyone here. It is for the **V3**; flashing it on a V2 could brick it (INF) | Never download, run or flash | D/data/download-catalog.json:390-400 |
| 8 | Reset, firmware and bootloader commands | D says firmware/reset/LCD-clock writers were left out of its work on purpose; no bytes given | Allowlist only: `04` + 18, 02, F0, 13, 20, 23, 11, 27, 19, 15, 17, 28, 72 (and F5 once proven). **Never sweep other values** | D/F98:137 |
| 9 | Another `0c45:800a` keyboard | Same USB ID, different layouts and screens | Require product string `AULA-F98Pro V2` | D/S75:29 |
| 10 | Unfinished `04 xx` transactions, or two programs at once | Reports would interleave | One lock per transaction; stop on a missing ack | M/hid:114-116; G/rtc:216-219 |

Bricking reports in these sources: only #1, and it is second-hand. M cites github.com/parsiya/f108-pro, `ai-docs/lcd-upload-investigation.md`, which I did not read because it was outside the given sources.

Flash wear: no source gives numbers. Use the live channel (2.4) for animation, and send stored writes only on Apply (INF).

General recovery found: replug USB. Firmware recovery mode: not found.

## 5. Disagreements and open questions

| Topic | Positions | Do this on the V2 |
| --- | --- | --- |
| Stored per-key order (`04 23`) | M: R,G,B (tested, EA75MAX). D: B,G,R (F98 exe, static) | Send one key pure red |
| Live order (`04 20`) | G and O: R,G,B. D: unknown for S75 | R,G,B first |
| Screen delay unit | G: 2 ms. M: 20 ms, never run | Two frames, delay byte 50: 0.1 s or 1 s each |
| Screen page write | G: 4096 bytes. M: `00` + 4096 | Use M's form (2.10) |
| Screen padding | G: `00`. M: `FF` | Not known to matter |
| Page pacing | G: fixed 100 ms. M: wait for input report, 300 ms | Wait for the report, with 100 ms as fallback |
| Effect ids | G offers 0..31. M and D: 0..19 | 0..19 only |
| Custom mode value | M: `80`. D: custom mode "20", separate path (D/F98:49) | Use `80`; meaning of 20..31 not found |
| Direction | G: 0..3. M: 0..1. D: raw | Try 0 and 1 |
| Clock byte 10 | G: constant 05. M: weekday, Sunday = 0 | Use the weekday |
| Read after write | G text: always. G and M code: not after each data page | See 1.4 |
| `04 20` table | G: `index * 4`. D (S75), O: packed; O sends 7 pages plus an empty one | G's form |
| if3 report type | G, M, D: feature. O: output | Feature |
| 2.4 GHz | G: works. M: separate protocol | Cable only |
| Reading settings | M: "write-only", yet lists `04 F5`. D: `04 F5` reads colours only | Do not rely on it |

**V2 against V3:** no source compares them. Only V3 is named, by G and K. D's catalog lists a V3-only firmware whose file name contains `HFD80CP100` and `V1.29`; that looks like a chip and version name, so the V3 may use a different controller from the V2 (INF). G's effect sequence was itself taken from an F75 with the same USB ID (G/rgb:4), which suggests the family shares the protocol (INF).

G bug to avoid: G/music:402-405 imports `RgbPush`, which does not exist in G/rgb. The error is swallowed, so its promised "restore white light on exit" never happens.

Suggested order of first tests, least risky first (INF): (1) `04 18` + ack + `04 F0`; (2) one live frame; (3) lighting effect; (4) clock; (5) stored per-key; (6) settings; (7) remap; (8) macros; (9) a one-frame screen image, 16 pages.

## 6. Licenses

| Source | License | Use |
| --- | --- | --- |
| G | MIT, (c) 2026 Goose | Code may be reused with the notice |
| M | MIT, (c) 2026 aula-driver contributors | same |
| K | MIT, (c) 2026 Mayn; Keysim credit in THIRD_PARTY_NOTICES.md | same |
| D | MIT, (c) 2026 AULA Studio contributors | same |
| O | **GPL-2.0** (LICENSE); file headers say GPL-2.0-or-later | **Facts only, no code** |

No code from any source is copied into this file. The key maps and limits in G, M and D come from AULA's own software, which none of them redistribute; do not ship vendor files.
