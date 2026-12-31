# Changelog

## 0.1.1 (unreleased)

- Firmware: the flash tool accepts any firmware version of the first F98 Pro and the V2, and replaces it by 1.07 or 1.01. Untested on a real keyboard, and there is no way back. Other models, such as the V3, are still refused.
- If no F98 Pro is found, the app lists the names and USB IDs of the keyboards it sees.

## 0.1.0 (unreleased)

First version of F98 Control, for the AULA F98 Pro V2 on its USB cable. The [README](README.md#what-works) says what has been confirmed on a real keyboard.

### Added

- Lighting: 19 built-in effects, and a painter for the colour of each key.
- Keys: new actions for the normal layer and the Fn layer. Ten Fn shortcuts are fixed by the keyboard.
- Macros: record, edit, import, export, and put on a key.
- Screen: pictures, GIFs and videos with cropping, colour, timing and text, 17 built-in animations, and a library.
- Clock: set it once, or keep it right automatically.
- Live: 13 effects drawn by the computer and never stored in the keyboard.
- Games: Blocks and Pong on the key lights.
- Profiles: save, import and export complete setups.
- Command line for lighting, screen, clock, sleep, locks and profiles, with `--dry-run`.
- Simulated keyboard for trying the app without hardware (`F98_FAKE=1`).
- Checked against the official V2 firmware: mouse buttons, key response, effect directions, shortest frame time and the macro limit were corrected. Old profiles are converted.
- Alt+Tab and Alt+F4 locks are set again when the keyboard reconnects.
- F98 OS for the keyboard's own screen: patcher, flashing tools and [instructions](firmware/INSTALL.md).
- `os` commands for the USB link of the unfinished QMK port (tested in simulation only).
- Installer for one user, udev rule, and an AppImage build script.

- Firmware: an experimental F98 OS for the first F98 Pro, `firmware/flash.sh --first`. Tested only in an emulator.
- The first F98 Pro (`AULA-F98Pro`) is accepted, untested so far. Fn shortcuts and pictures are turned off there.
- If no keyboard is found, the app says why: another F98 version, update mode, or nothing on USB.
- The installer applies the permission rule without replugging.

### Safety

- Screen uploads are limited to 141 frames, with no way around it.
- Quitting during an upload or while settings are being sent finishes the job first, then closes the app.
- Settings that failed to reach the keyboard stay marked as not sent, even after a restart.
- Reverting or loading a profile asks before macros are removed, and keeps a backup.
- Only known commands can be sent. Reset and firmware commands do not exist in the app.

### F98 OS (experimental firmware)

- Clock, menu, 19 themes, 8 picture slots and two games, running in a simulator on the PC.
- An unfinished port that cannot be built for a keyboard yet, because the board's wiring is unknown.
