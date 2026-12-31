# F98 Control

A native Linux app for the **AULA F98 Pro V2** keyboard, with early support for the first F98 Pro: lighting, keys, macros, the small screen, and two games on the key lights.

This is an unofficial hobby project. It is not made by, affiliated with or endorsed by AULA.

![The Lighting page with a rainbow painted over the keys](assets/screenshots/lighting-per-key.png)

| Screen | Live effects | Games |
| --- | --- | --- |
| ![A picture being prepared for the keyboard's screen](assets/screenshots/screen.png) | ![The Aurora effect on the keys](assets/screenshots/live.png) | ![Blocks played on the key lights](assets/screenshots/games.png) |

The screenshots come from the built-in simulator, so they say "Simulated keyboard".

This repository holds two separate things:

- **F98 Control**, the desktop app (MIT). This page is mostly about it. The [user guide](docs/USER-GUIDE.md) explains every page.
- **F98 OS**, an experimental open system for the keyboard's small screen (GPL-2.0-or-later), with themes and games you play with the knob. [It runs on a real keyboard](#f98-os-the-firmware), but flashing it is risky.

## What works

The newest release is [0.1.1](https://github.com/Jacob7122/aula-f98-pro-v2-linux/releases/tag/v0.1.1). "Confirmed" means it was seen working on a real F98 Pro V2.

| Feature | Status |
| --- | --- |
| Connecting over the USB cable | Confirmed |
| 19 built-in lighting effects with colour, brightness and speed | Confirmed |
| A colour for each key | Confirmed |
| Live effects drawn by the computer, up to 16 frames a second | Confirmed |
| Setting the clock | Confirmed |
| Still pictures and short animations on the screen | Confirmed |
| Changing keys in the normal layer, media keys included | Confirmed |
| Macros that play once | Confirmed |
| Blocks and Pong on the key lights | Confirmed |
| Playing speed of animations on the screen | Matches the keyboard's own firmware, not tried on a real one yet |
| Direction of the built-in effects | Matches the keyboard's own firmware, not tried on a real one yet |
| Music lighting with real sound | Not confirmed yet |
| Mouse buttons and wheel on keys | Matches the keyboard's own firmware, not tried on a real one yet |
| Macros that repeat, toggle or play while held | Matches the keyboard's own firmware, not tried on a real one yet |
| Sleep time, key response, Fn hold or toggle | Matches the keyboard's own firmware, not tried on a real one yet |
| Blocking the Windows key, Alt+F4 and Alt+Tab | Matches the keyboard's own firmware, not tried on a real one yet |
| Changing the Fn layer | Safe by the keyboard's own firmware, not tried on a real one yet. Ten Fn shortcuts are fixed |
| Reading the settings back from the keyboard | Not possible: no known way |
| Battery level, polling rate | Not possible over USB: no known way |
| 2.4 GHz and Bluetooth | Not supported, use the cable |

## Read this first

- **Your current setup cannot be backed up.** The keyboard does not report its settings. The app shows what it sent last, not what the keyboard holds. The first time you send keys, macros or keyboard settings, they replace what is there, and the app asks before it does that.
- **The screen takes at most 141 frames.** On a related model, the F108 Pro, longer animations are reported to overwrite the keyboard's own menu graphics for good. The app checks the limit when it prepares the data and again before sending, and the check cannot be turned off. Other tools may not check it.
- **Do not unplug the keyboard during a screen upload.** It cannot be stopped once it starts. A still picture takes about 2 seconds, 141 frames about 5 and a half minutes. If an upload does get cut off, unplug the keyboard, plug it back in once, and send the picture again.
- **Only two keyboards are accepted: the F98 Pro V2 and the first F98 Pro.** The V3 and other AULA models share their USB ID, so the app also checks the name (`AULA-F98Pro V2` or `AULA-F98Pro`).
- **Support for the first F98 Pro is new and little tested.** AULA's own software uses the same commands for it. Pictures and animations can be sent to its screen: its firmware (1.07 and 1.20) stores them as the V2 does, and AULA's software sets the same limit of 141 frames, and it works on the one real keyboard tried so far, with F98 OS on 1.20. Changing Fn shortcuts is turned off there, because a mistake could do lasting damage. Please open an issue saying what works.
- **The firmware, F98 OS, runs on the V2.** There is an experimental build for the first F98 Pro (`--first`), tested in an emulator and written to one real keyboard so far. That keyboard came back on USB as firmware 1.07, but its knob and screen did not work, because 1.07 does not fit its board. AULA's 1.20, without F98 OS, brought both back. F98 OS for 1.20 (`--first-1.20`) now runs on that keyboard, the only one it has been written to. Never flash one version's file to the other, and never to a V3.

### Keyboard not detected?

1. Set the switch to **wired** and use the USB cable. The 2.4 GHz receiver and Bluetooth do not work with this app.
2. See what your keyboard calls itself. If it is not exactly `AULA-F98Pro V2` or `AULA-F98Pro`, it is a version this app does not support yet; please open an issue with that name.

   ```sh
   grep -h . /sys/bus/usb/devices/*/product
   ```
3. If the name is right, run `./install.sh` again and say yes to the permission rule, then replug the keyboard.
4. Still nothing: open an issue with the text from Settings > Diagnostics. From version 0.1.1 on it lists the keyboards your computer sees. An older version? Close F98 Control (also in the tray), then run `git pull && ./install.sh`.
- **The app has no reset or firmware commands.** Flashing is a separate script. The driver refuses to send anything outside a short list of known commands.

AULA has not published the protocol. Use this at your own risk.

## Install

You need Linux and Python 3.11 or newer. In a terminal:

```sh
git clone https://github.com/Jacob7122/aula-f98-pro-v2-linux.git
cd aula-f98-pro-v2-linux
./install.sh
```

The installer adds missing packages (Arch, Fedora, Debian and Ubuntu; only tried on Arch so far), puts F98 Control in your menu, and installs [a small rule](packaging/70-aula-f98pro-v2.rules) that lets you open the keyboard's settings. It asks before every step that needs `sudo`. If the app then says that it may not open the keyboard, unplug it once and plug it back in.

The app itself is installed for your user only. To update, run `git pull` and `./install.sh` again.

Two optional extras: `ffmpeg` for video files, and `parec` and `pactl` (PulseAudio tools) for music lighting.

### Or use the AppImage

One file for 64-bit x86 Linux that needs no installation. Download `F98_Control-0.1.1-x86_64.AppImage` from the [releases page](https://github.com/Jacob7122/aula-f98-pro-v2-linux/releases), then make it executable and start it:

```sh
chmod +x F98_Control-0.1.1-x86_64.AppImage
./F98_Control-0.1.1-x86_64.AppImage
```

It cannot open the keyboard until the permission rule is installed. Download `70-aula-f98pro-v2.rules` from the same page, run this next to it, then replug the keyboard:

```sh
sudo install -Dm644 70-aula-f98pro-v2.rules /etc/udev/rules.d/70-aula-f98pro-v2.rules
sudo udevadm control --reload
```

The AppImage holds only the app, not F98 OS. It has been started on one computer so far (Arch-based). `packaging/build-appimage.sh` builds it; that needs `curl`, `uv`, and `podman` or `docker`.

### The permission rule

[The rule](packaging/70-aula-f98pro-v2.rules) gives the logged-in user access to the screen and settings interfaces of this model. It leaves out the two interfaces that carry your typing.

The exception is the first F98 Pro with firmware 1.07, which F98 OS for it is built on. Linux gives its settings interface no file of its own, so the rule opens the whole USB device for that name and version. Programs you run can then also reach the interfaces that carry typing.

### Try it without a keyboard

```sh
F98_FAKE=1 python3 -m f98control
```

### Remove it

```sh
packaging/uninstall.sh
sudo rm /etc/udev/rules.d/70-aula-f98pro-v2.rules
```

Your profiles, macros and clips are kept. Add `--delete-data` to the first command to delete them too.

## F98 OS, the firmware

![The 19 themes and Blocks, drawn by the finished firmware in the emulator](assets/screenshots/firmware-themes.png)

F98 OS is an open system for the keyboard's little screen: a clock, 19 themes, a menu for the lights and the sleep time, and the games Blocks, Pong, Breakout and a 3D maze, played with the knob. It is added to AULA's own firmware, which keeps handling keys, lights and wireless.

**It runs on a real F98 Pro V2, but on only one so far. It has been written to one first F98 Pro, where the knob and the screen did not work with it. A bad flash can break the keyboard for good.** Read [firmware/INSTALL.md](firmware/INSTALL.md) completely before you try it. In short:

```sh
firmware/flash.sh prepare   # takes AULA's firmware out of their driver and adds F98 OS
firmware/flash.sh check     # asks the chip who it is, writes nothing
firmware/flash.sh flash     # writes it
firmware/flash.sh restore   # brings AULA's original firmware back
```

AULA's firmware is not in this repository. You can also try F98 OS on a PC, without a keyboard: see [firmware/README.md](firmware/README.md).

## How to help

- **Tried F98 OS?** Open an issue saying how it went, also if it went well.
- **Photos of the circuit board** help the separate, unfinished port that would replace AULA's firmware completely. If you have an F98 Pro V2 open anyway, the [photo list](firmware/port/PORTING.md#step-2-photos) says what to capture. Unplug the cable and the battery first, and cover serial numbers.
- **Try something marked "not confirmed yet"** and open an issue saying what happened. In the app, Settings > Diagnostics gives you a text to paste. It holds no names, files or serial numbers.
- **Tell us about other revisions** of the F98 Pro. Do not change the app to accept them; just report the name your keyboard gives:

  ```sh
  grep -h AULA /sys/bus/usb/devices/*/product
  ```

## Credits

The protocol was worked out by other people first. Thank you to:

- [b-goose/aula-f98pro-linux](https://github.com/b-goose/aula-f98pro-linux) (MIT)
- [thibaultmiclo/aula-driver](https://github.com/thibaultmiclo/aula-driver) (MIT)
- [WangPeng3215/keylight-studio](https://github.com/WangPeng3215/keylight-studio) (MIT), which credits Keysim
- [Dahuum/aula-studio](https://github.com/Dahuum/aula-studio) (MIT)
- [hello-nexus/openrgb-headless](https://github.com/hello-nexus/openrgb-headless) (GPL-2.0; facts only, no code used)

What each one contributed is in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Licences

- Everything outside `firmware/`: [MIT](LICENSE). Notices for other people's work are in [THIRD_PARTY.md](packaging/THIRD_PARTY.md).
- `firmware/`: [GPL-2.0-or-later](firmware/LICENSE).

AULA and other product names belong to their owners and are used here only to say which keyboard this is for.
