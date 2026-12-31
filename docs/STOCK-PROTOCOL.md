# What the stock firmware does (AULA F98 Pro V2)

Facts from a static reading of the official firmware image (version 1.01, checksum 59DF) and the official Windows
driver. Nothing was sent to a keyboard. "Emulated" means the image ran in a small processor emulator with the hardware
stubbed out, and the result was read from its memory.

Confidence: **proven** = clear in the code and, where possible, emulated; **likely** = clear in the code, but it depends
on hardware or a path that was not emulated; **guess** = inferred. Proven refers to the image, not to a test on a
keyboard. Other firmware versions may differ.

## 0. Risks first

- Nothing the app can send today can brick the keyboard. **Proven** for the command list, given the frame limit below.
- **Macros over 48 packets are harmful.** Macro memory is 3072 bytes. A 49th packet erases the stored Fn layer and
  overwrites its start. With 50 or more, the command is acknowledged but the data is then refused, and nothing is
  stored. The app can produce 49 or 50 packets, from 327 steps (macros count as steps too). **Proven, emulated.**
- **Pictures over 141 frames destroy the built-in screen graphics.** There is no bounds check. The app's limits of 141
  frames and 2231 pages are right. **Proven.**

Never send:

| What | Effect |
|---|---|
| `04 38` | screen write that starts at address 0 of the graphics memory, over the built-in graphics |
| any 64-byte packet, data too, that starts `AA 42 89 5A FF 71 62 CC` | jumps to the bootloader at once, at any moment |
| `04 72` with more than 2231 pages | overwrites the built-in graphics |
| `04 15` with more than 48 packets | damages the Fn layer, or is refused |
| `04 11`, `13`, `17`, `23`, `27` without the data that belongs to them | each erases its table as soon as the command arrives, before any data |

No USB command for a factory reset was found among all 256 command bytes; it is a long press on the keyboard (Fn+Esc).
No encoder in the app produces the bootloader packet today. A check in the send function would keep it that way.

## 1. Transport

- Only packets with first byte `04` are commands. An unknown command gets `FF` in reply byte 3. **Proven, emulated.**
- Reading the acknowledgement is what moves the keyboard on to the data phase. **Proven, emulated.**
- The commit reply carries the 32-bit sum of the data in bytes 4 to 7. **Proven, emulated.**
- Any unfinished transfer is dropped after 2.0 s without a packet. **Proven, emulated** (2001 ticks of 1 ms).

| Command | Meaning | Flash |
|---|---|---|
| 18, 02, F0 | begin, commit, save current state | F0 erases and rewrites a 1 KB state page every time |
| 19, 15 | begin macros, write macros | erased as the data arrives |
| 11, 13, 17, 23, 27 | write base layer, lighting, settings, key colours, Fn layer | erased on the command |
| 20 | live colours | none |
| 28 | clock | none |
| 72 | screen picture | graphics memory |
| 05, 10, 12, 14, 16, 22, 26, F5 | read, see section 8 | none |
| AB, E0, F1, F2, F3 | acknowledged, no effect seen | none |
| F6 | returns one status byte of unknown meaning | none |

## 2. Settings table (`04 17`, one packet)

| Byte | Meaning | Values | Confidence |
|---|---|---|---|
| 1 | no effect seen; the driver sends 1 | | proven |
| 2 | Alt+Tab lock | 0, 1 | proven, emulated; the driver agrees |
| 3 | Alt+F4 lock | 0, 1 | proven, emulated; the driver agrees |
| 4 | Win key lock (also right Win and Menu), Windows mode only | 0, 1 | proven, emulated; the driver agrees |
| 5 | Fn key: 0 hold, 1 switches on and off | 0, 1 | proven |
| 6 | sleep: 0 never, 1 = 1 min, 2 = 5 min, 3 = 30 min; others act as 5 min | 0-3 | proven, emulated; wireless only |
| 8 | key response (debounce) level | 1-5 | proven, emulated |
| 62, 63 | `AA 55` | | proven |

- Only send 0 or 1 to the locks. A 2 can switch on a neighbouring lock.
- **Response levels start at 1.** The driver labels level 1 "2-3 ms", 2 "5-6 ms", 3 "8-9 ms", 4 "13-14 ms" and 5 "17-18 ms"
  (wired). The firmware needs 3, 5, 7, 9 or 11 equal scans. Zero, or anything above 5, acts exactly like level 2. The
  factory value is 2. Levels are proven; the milliseconds are the maker's figures.
- **What survives a power cycle** (emulated restart): sleep, Fn mode and response do. The Win lock does only if `04 F0`
  follows. The Alt+Tab and Alt+F4 locks never do, not even with F0, so they must be sent again after each connect.
- Windows or Mac mode is not in this table. It is chosen with keys on the keyboard. **Proven.**
- **Polling rate:** no command or setting exists in the firmware, and the driver offers none. **Likely** not settable.

## 3. Screen pictures (`04 72`)

- One picture slot. The slot byte is ignored; every upload starts at the same address. **Proven, emulated.**
- Delay unit is 2 ms. **Likely** (timer setup; it agrees with the 2.0 s timeout measured on the keyboard).
- **Delays 0 to 15 are replaced by 25, that is 50 ms.** The fastest usable value is 16 (32 ms), the slowest 255 (510 ms).
  **Proven.** The driver tells its users 30 to 500 ms.
- Frame limit 141; see section 0. The driver enforces the same number.
- If pages are missing, the transfer ends after 2 s but the screen stays in upload mode. A complete new upload probably
  recovers it without a replug. **Guess.**
- The first F98 Pro, firmware 1.07 and 1.20, read in the code but not emulated: an upload also starts at 0x740000, has no
  bounds check, and is played from 0x740100 in steps of 64800 bytes. AULA's software for it says "Maximum allowable 141
  frames". **Likely.**

## 4. Effects and lighting (`04 13`)

Bytes: 0 effect, 1-3 red, green, blue, 8 rainbow, 9 brightness, 10 speed, 11 direction, 14-15 `AA 55`. **Proven;** the
driver builds the same packet.

| No. | Name in the driver | Own colour | Direction |
|---|---|---|---|
| 0 | off | | |
| 1 | Static | yes, no movement | |
| 2, 3, 4, 5 | Single on, Single off, Glittering, Falling | yes | none |
| 6 | Colourful | no, always many colours | none |
| 7 | Breath | yes | none |
| 8 | Spectrum | no, always many colours | none |
| 9 | Outward | yes | none |
| 10 | Scrolling | yes | **0 down, 1 up** |
| 11 | Rolling | yes | **0 right, 1 left** |
| 12-18 | Rotating, Explode, Launch, Ripples, Flowing, Pulsating, Tilt | yes | none |
| 19 | Shuttle | yes | rows move against each other; 1 swaps them |
| 80 hex | stored per-key picture | | |

- Effects 1-19 were all run in the emulator with directions 0-3. Only 10, 11 and 19 react. 1 and 2 mean the same, 0 and
  3 mean the same. In Shuttle, direction 0 moves the F-key row to the right and the number row to the left. **Proven.**
- The ways above come from the rainbow version of each effect, using the driver's key positions.
- Brightness 0 (dark) to 5. Speed 1 (slow) to 5 (fast); 0 works and is a little slower than 1. Speeds above 5 are outside
  the driver's range; from 8 on the step time becomes zero. **Proven.**
- Effect numbers 14 hex and up, other than 80 hex, are ignored. **Proven.**
- Lighting survives a power cycle only if `04 F0` follows, as the app does. **Likely.**

## 5. Macros (`04 15`)

- 400 bytes of pointers, so 100 macros, then for each macro a record count, 6 unused bytes and 4-byte records. The
  driver writes the same layout. **Proven.**
- Limit: 48 packets (3072 bytes) in total. The official driver allows about 2700 bytes of steps on top of the pointers,
  so it can probably hit the same overflow.
- Delay is in ms. **Likely** (tick setup). The firmware accepts far more than 65535, but the driver sends 10 to 65535.
- The delay after the last event is ignored. Between two repeats there are always 10 ms. **Proven, emulated.**
- Key binding `06 number mode count`, all **proven, emulated**:

| Mode | Behaviour |
|---|---|
| 0 | once; count ignored |
| 1 | `count` times, also when the key is released early |
| 2 | repeats until the key is pressed again |
| 3 | repeats while held, and at least `count` times |
| 4 | steps: one event on press, the next on release |

- The firmware does not check the macro number. A key bound to a missing macro can crash it. The app is right to refuse
  that. **Likely.**
- A wheel record type exists, but it does not send a report by itself. Avoid it. **Likely.**

## 6. Key bindings (4 bytes per key, `04 11` and `04 27`)

| Bytes | Action | Confidence |
|---|---|---|
| `00 00 00 00` | default function of the key | proven |
| `01 01 01 00`, `01 01 02 00`, `01 01 04 00` | left, right, middle mouse button | proven, emulated; same in the driver |
| `01 01 08 00`, `01 01 10 00` | back, forward (sent by the driver too) | bytes proven; see note |
| `01 01 03 00` | left and right together (the driver's fourth mouse entry, in the place of "double click") | proven |
| `01 03 01 00`, `01 03 FF 00` | wheel up, wheel down | proven, emulated; same in the driver |
| `02 mods key 00` | key with modifiers | proven, emulated |
| `03 lo hi 00` | media code, up to 033C hex (e.g. `03 92 01 00` calculator) | proven, emulated |
| `04 bit 00 00` | system: 1 power off, 2 sleep, 4 wake | bytes proven, names from the report descriptor |
| `05 03 00 00` | disabled | proven, emulated |
| `05 02 x 00` | tells the driver on the PC to do something (open a program and so on); useless without it | likely |
| `06 number mode count` | macro | proven, emulated |
| `07 k1 k2 k3` | **types three keys one after another** | proven; the driver uses it for its multi-key entry |
| 08 and up | key does nothing | proven, emulated |

Note on back and forward: the keyboard sends five button bits but declares only three buttons, so a PC may not
recognise these two. **Guess.** Needs a test.

## 7. Fn layer (`04 27`)

- **Safe to write. An all-zero entry means "built-in function" and does not erase it.** The factory image itself has an
  all-zero layer, and a factory reset puts it back to zero. **Proven, emulated.**
- Writing the layer replaces custom Fn bindings stored earlier, for example by the Windows driver. Those can be read back
  first (command 26).
- These Fn combinations kept their built-in function even when a custom binding was stored (emulated, Windows mode):
  Esc, F5, F6, Backspace, `\`, `/`, right Shift, left Win, right Alt, right Ctrl. Offer no choice there. The other 84 keys
  can be changed.
- Built-in media and editing functions that a custom entry would replace: F1-F4 and F7-F12 (brightness, windows, media,
  volume), U I O (Print Screen, Scroll Lock, Pause), K L (Home, End), `,` `.` (Page Up, Page Down).
- Some built-in functions may still act besides a custom one, for instance on the arrow keys. This was not checked.

## 8. Reading back

All these are harmless: none wrote to flash in the emulator, and the blocks matched the stored tables. **Proven, emulated.**

| Command | Content | Packets n |
|---|---|---|
| 05 | device information: USB ids, version (`01 01` = 1.01) | 2 |
| 10 | base layer | 9 |
| 12 | lighting | 1 |
| 14 | macros | 48 at most |
| 16 | settings | 1 |
| 22 | stored key colours | 9 |
| 26 | Fn layer | 9 |
| F5 | colours lit right now, as index, red, green, blue | 9, of which 8 hold data |

Sequence: send `04 cmd` with n in byte 8; read the acknowledgement; read once more and discard it, as it repeats the
acknowledgement; read n blocks; then send `04 02` and read its reply. Always finish with the commit, above all after F5.
The checksum in that reply did not match for 05 and 10, so compare two readings instead.

Battery level: no command returns it over USB. **Likely** not available.

## 9. Live colours (`04 20`)

- The picture stays for 5 s after the last `04 20`, then the built-in effect returns. **Proven.**
- Each packet is shown as it arrives; there is no frame switch. Each record carries its own key index. **Proven.**
- Why a lost packet blocks for 2 s: the keyboard counts packets. If one is missing, it takes the commit for the last data
  packet, then refuses everything except another commit until 2 s pass. **Proven** in the code. For stored tables, where
  the same counting applies, this was emulated. A second commit ends it at once, as the app already does.
- Why packets are lost: there is one receive buffer. Commands are handled in the main loop, which is sometimes busy
  drawing the screen. A packet that arrives before the last one was handled overwrites it. **Likely.**
- So wait 2-3 ms after reading the acknowledgement of `04 20`, before the first data packet. The app waits 0 ms there.
  **Likely** to help; no fixed frame rate limit was found.

## 10. App compared with the firmware

| Topic | App now | Firmware | Change needed |
|---|---|---|---|
| Macro size | up to 3584 bytes, 56 packets | 3072 bytes, 48 packets | **Yes, first.** Limit to 48 in `encode_macros` and in `COMMANDS`; add only the padding that is needed |
| Mouse bindings | `07 ...` | that types keys | **Yes.** Use the set now called `MOUSE_ALTERNATIVE`; convert saved profiles |
| Key response | values 0-4, labels one step off, default 0 | values 1-5 | **Yes.** Same labels on 1-5, default 2 |
| Directions | Scrolling right/left; Rolling, Rotating, Flowing, Tilt down/up | see section 4 | **Yes.** Scrolling down/up, Rolling right/left, add Shuttle, remove from the other three |
| Frame delay under 16 | accepted | played as 50 ms | **Yes.** Minimum 16 units (32 ms) |
| Locks after a restart | not repeated | Alt locks are lost, Win lock needs F0 | **Yes.** Send the settings again on connect; F0 after settings keeps the Win lock |
| Fn layer | blocked | safe | Can be switched on; hide the 10 fixed combinations |
| Live frame timing | 0 ms after the acknowledgement | main loop needs a moment | Try 2-3 ms |
| Data packet check | none for the bootloader pattern | accepted at any time | Add a refusal in the send function |
| Backup | none | tables can be read | Optional: back up before the first write |
| `ping` | begin, then F0 | F0 rewrites a flash page | Use begin, then command 05 with its full read sequence, or only begin |
| Lock positions 2, 3, 4; sleep; Fn switch | as in section 2 | same | None. `PROTOCOL.md` 2.8 has the Win lock and Alt+Tab swapped |
| Macro modes and step layout | as in section 5 | same | None |
| Delay unit 2 ms, 141 frames, 2231 pages | same | same | None |

## 11. Still open

- Real milliseconds of the response levels, and whether PCs accept the back and forward buttons.
- Whether an interrupted picture upload recovers without a replug.
- Meaning of the `F6` status byte.
- Everything here still needs a short check on the real keyboard before the app calls it confirmed.
