# Official feature list, AULA F98 Pro

Compiled 2026-12-31 from public pages, manuals and other people's static analysis. No installer was downloaded or run.
Tags: **F98** stated for an F98 Pro (revision given where known); **V3** F98 Pro V3 only; **SIB** sibling only; **INF** inferred.

**Nothing found describes the V2's software screen by screen.** AULA does publish a separate V2 driver, so the closest evidence is the unlabelled F98 Pro driver plus the F108 Pro driver from the same program family (`DeviceDriver.exe`).

## 1. Revisions and drivers

| Revision | Driver listed by AULA China | Source |
|---|---|---|
| F98 Pro | "RGB Driver V1.1" and "1.0.0.0 (new Bluetooth)" | [A] |
| **F98 Pro V2** ("south-facing light, smart screen") | "AULA-F98Pro V2-1.0.0.0" | [A] |
| F98 Pro V3 | "F98Pro V3 Driver-1.0.0.1" | [A] |

[A] evren-oct/vigil-watt (MIT) docs/hardware/reference/aula-sources.json, entries 240, 220, 180.

- https://aulakeyboard.com/download/aula-f98-pro/ splits by position code: below 2403 = Driver A, 2403 and up = Driver B. How this maps to V1/V2: not found.
- https://www.aulagaming.com/pages/download lists an F98 Pro driver and a firmware for **V3 only**; no V2 entry.

## 2. Applies to the F98 Pro

### Hardware
| Item | Finding | Source |
|---|---|---|
| Screen | 1.14-inch colour LCD | https://keeb-finder.com/keyboards/aula-f98-pro ; V3: https://detail.zol.com.cn/2173/2172913/param.shtml |
| Resolution | not found on any official page. 240x135 INF from the F108 Pro's 1.14-inch panel; `PROTOCOL.md` 2.10 has F98 code evidence | |
| Keys | 95 keys in the vendor layout, sold as "98%" | Dahuum/aula-studio (MIT) docs/F98_RESEARCH.md:18 |
| Knob | rotate to choose, press to confirm | manual [M] |
| Connections | USB-C, 2.4 GHz, three Bluetooth slots | [M] |
| Battery | 4000 mAh (keeb-finder); V3 8000 mAh (zol) | V2: not found |
| Side lights | RGB on both sides | keeb-finder |
| Polling rate | V3: 1000 Hz wired, 125 Hz wireless (zol) | V2: not found |

[M] https://www.manualslib.com/manual/3807017/Aula-F98-Pro.html (revision not stated)

### On the keyboard's own screen [M]
- Shows date, time, battery, system (Win/Mac/iOS/Android), connection, Win lock, Caps.
- Menu: Connect, System, Effect, Colour, Brightness, Speed, Volume, Language. Chinese by default, English available.

### In the software
- Works **only over the cable** [M]. Sets date and time [M]. Music rhythm lighting [M, p. 8].
- Custom screen images (keeb-finder); custom GIFs (retail listing seen only as a search snippet).
- Per-key lighting, custom effects and macros (manuals.plus F98 Pro pages, search snippets only).
- **Lighting effects, in the driver's order** (F98 Pro executable, Dahuum docs/F98_RESEARCH.md:26-53):

| ID | Name | Brightness | Speed | Colour |
|---|---|---|---|---|
| 0 | LED Off | | | |
| 1 | Static | x | | x |
| 2 | SingleOn | x | x | x |
| 3 | SingleOff | x | x | x |
| 4 | Glittering | x | x | x |
| 5 | Falling | x | x | x |
| 6 | Colourful | x | x | |
| 7 | Breath | x | x | x |
| 8 | Spectrum | x | x | |
| 9 | Outward | x | x | x |
| 10 | Scrolling | x | x | x |
| 11 | Rolling | x | x | x |
| 12 | Rotating | x | x | x |
| 13 | Explode | x | x | x |
| 14 | Launch | x | x | x |
| 15 | Ripples | x | x | x |
| 16 | Flowing | x | x | x |
| 17 | Pulsating | x | x | x |
| 18 | Tilt | x | x | x |
| 19 | Shuttle | x | x | x |

Plus custom per-key. Brightness and speed run 0-5; control defaults are 5 and 3. This matches the "19 effects, 20 options" in shop text. Some modes have a direction choice.

### Fn shortcuts found for the F98 Pro
| Keys | Action | Source |
|---|---|---|
| Fn+Esc, hold 3 s | factory reset | aulakeyboard.com download page |
| Fn+Win | lock Win key | manuals.plus (snippet) |
| Fn+Left Alt | brightness | manuals.plus (snippet) |
| Fn+1/2/3 | Bluetooth slots | V3 manual (snippet) |

Complete Fn table: **not found**.

## 3. Sibling only: F108 Pro V1 driver (same program family)

Expected on the F98 Pro V2 (INF), to be checked. Sources: parsiya/f108-pro ai-docs (PAR), kidush/omarchy-aula-f108pro docs/protocol.md (KID), bacoinz/AULA-Studio docs/protocol.md (BAC).

| Page | Options | Source |
|---|---|---|
| Lighting | 20 presets, brightness, speed, direction, colour, colourful | KID 5.4 |
| Custom light | per-key colours, live preview | KID 5.7, 7 |
| Music rhythm | foreground, background, brightness | BAC:33-37 |
| Key assignment | normal and Fn layers: key/combo, mouse, media, macro, disable, system shortcuts (Win+D, Win+E, Win+L, Ctrl+W, Alt+Tab, Ctrl+C/V/X), launch program, open URL, switch profile | KID 5.6, 6 |
| Macros | record keyboard, mouse or both; delays recorded, none or fixed (default 10 ms); repeat 1-99, toggle, while held; up to 100 | PAR macro-protocol.md:110-140 |
| Device settings | Fn hold/toggle, sleep, key response 1-5, block Win / Alt+F4 / Alt+Tab | KID 5.5 |
| Screen | 240x135 GIF, **141 frames**, one animation; cable only | KID 1 |
| Other | reset keymap, factory reset, separate firmware updater | KID 5.11, 1 |

- Sleep choices never / 1 / 5 / 30 minutes come from the AK820 driver (igordev96 docs/01-protocol.md:486). For the F98: not found.
- "Gaming mode" by that name: not found; the three shortcut blocks are the nearest thing.
- Changing polling rate in software: not found.
- F108 Pro side-light keys: strips Fn+RShift effect, Fn+/ colour, Fn+RAlt brightness; light bar Fn+LShift, Fn+Z, Fn+LAlt, Fn+LCtrl (BAC:63-70). The software cannot control them there.
- F108 Pro system keys: Fn+Q/W/E/R Android/Windows/Mac/iOS; Fn+~ 2.4 GHz; Fn+4 USB (PAR hid-protocol.md:36-82).

## 4. Feature to protocol

| Feature | Protocol known | Proven on |
|---|---|---|
| Effects, colour, brightness, speed | yes | AK820 Pro, F108 Pro |
| Per-key saved | yes, colour order unsure on F98 | AK820 Pro, F108 Pro |
| Per-key live, music mode | yes | AK820 Pro, F108 Pro |
| Remap, Fn layer | yes | AK820 Pro, F108 Pro (Fn on AK820) |
| Macros | yes | AK820 Pro, F108 Pro |
| Fn mode, sleep, response, blocks | yes, lost at power-off on AK820 | AK820 Pro, F108 Pro |
| Clock | yes | AK820 Pro, F108 Pro |
| Screen image/GIF | yes, risky | AK820 Pro, F108 Pro |
| Launch program / URL / profile key | host-side; keyboard sends an event | code only |
| Battery level | dongle only | F108 Pro |
| Read current settings, side lights, knob, polling rate, factory reset over cable | no command found | |

## 5. Not retrieved
manuals.plus, device.report and Newegg (403), mirdomov.by (402), the Epomaker and AULA product pages (429), yunzhan365 (404). Facts marked "snippet" come from search results only and are weak.
