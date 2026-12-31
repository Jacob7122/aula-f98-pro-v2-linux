# Installing F98 OS on the keyboard

F98 OS adds a new system for the small screen to AULA's own firmware: a clock, 19 themes, a menu for
the lights, and the games Blocks and Pong, all worked with the knob. Keys, lights, wireless and
AULA's updater stay AULA's code.

## Read this before you start

- **This can break your keyboard.** If a flash finishes but the keyboard no longer starts, USB cannot
  save it: the case has to be opened, and even that may not help. You do this at your own risk, and it
  may cost you the warranty.
- **It has been flashed on one keyboard so far.** Three earlier builds ran on that F98 Pro V2. The build
  in this repository changes only when the screen opens by itself, and has passed its tests in an
  emulator, but has not been on a keyboard yet.
- **Only two keyboards:** the AULA F98 Pro V2, made for firmware 1.01, and, as an experiment, the first
  F98 Pro, made for 1.07. Another version number is accepted at your own risk, see [below](#another-firmware-version-very-risky).
  The V3 is not supported. The tools check the USB ID, the name
  and the chip, and stop at anything else. Do not change them to accept another model.
- **Never use one version's file on the other.** It can break the keyboard for good.
- **A flash erases your settings:** lights, changed keys, macros, and perhaps the pairing with the
  2.4 GHz receiver.
- Bluetooth, 2.4 GHz and sleep have not been tried with F98 OS.

## Which version do you have?

Plug the keyboard in with the cable, switch on **wired**, and run:

```sh
grep -H . /sys/bus/usb/devices/*/product | grep AULA
lsusb -v -d 0c45:800a 2>/dev/null | grep bcdDevice
```

| Name | Version | What to do |
| --- | --- | --- |
| `AULA-F98Pro V2` | 1.01 | follow the steps below |
| `AULA-F98Pro`, nothing after it | 1.07 | read [The first F98 Pro](#the-first-f98-pro-experimental) |
| one of these two names | another, such as 1.25 | no way back; read [Another firmware version](#another-firmware-version-very-risky) |
| `AULA-F98Pro V3`, or anything else | any | not supported, stop here |

## What you need

- Linux, Python 3.11 or newer, `curl`, `sudo`
- **a second keyboard**, plugged in and working, in case this one stays dead for a while
- the switch on **wired**, the cable straight in the computer (no hub), a charged battery
- F98 Control, OpenRGB, and all Wine programs closed: they hold the keyboard open

## Steps

These are for the F98 Pro V2. For the first F98 Pro, see [below](#the-first-f98-pro-experimental).

**1. Prepare the firmware.** AULA's firmware belongs to AULA, so it is not in this repository. This step
downloads their Windows driver from their own server, takes the firmware out without running anything,
checks it, and adds F98 OS to it. If you already have the driver, add its path.

```sh
firmware/flash.sh prepare
```

**2. Check the chip.** This visits the chip's bootloader, asks who it is, and leaves again. It cannot
write. Go on only if it ends with `GO ON` and keys, knob and screen still work.

```sh
firmware/flash.sh check
```

**3. Flash.** Type the words it asks for. Then **take your hands off every keyboard and leave the cable
in** until it says `DONE`. It takes about a minute, or up to 15 if it has to try again.

```sh
firmware/flash.sh flash
```

`firmware/flash.sh plan` shows beforehand what would be sent.

## Using it

The new screen opens by itself: about 10 seconds after a flash, about 1.5 seconds after plugging in.

| What | How |
| --- | --- |
| Open or close it | hold **Fn + left Ctrl** for 1.5 seconds (from 10 seconds after the start) |
| Volume | turn the knob on the clock |
| Menu | push the knob; turn to move, push to choose, hold to go back |
| AULA's own menu | Fn + knob |
| Keep it off until the next start | hold Esc while the keyboard starts |

Themes, lights, sleep time and best scores are saved about 2 seconds after the last key press. **Do not
unplug the keyboard within 5 seconds of changing the lights or the sleep time.**

The entries for screen brightness and Mac/Windows do nothing yet.

## Going back

Close F98 OS first (hold Fn + left Ctrl). This writes AULA's original firmware:

```sh
firmware/flash.sh restore
```

## The first F98 Pro (EXPERIMENTAL)

This is for the keyboard that calls itself `AULA-F98Pro`, with firmware 1.07.

- **Nobody has done this on a real one yet.** It was tested only in an emulator, which cannot show
  everything a real keyboard does.
- **It could leave you with a dead keyboard.** USB may not be able to save it. Do it only if you can
  accept that.
- **Put `--first` in every command**, also in `restore` and `rescue`. Without it, the script uses the
  files for the V2. Never write one version's file to the other.

"Read this before you start" and "What you need" apply here too. The steps are the same as above:

```sh
firmware/flash.sh --first prepare    # downloads AULA's software for this version (6.8 MB)
firmware/flash.sh --first plan       # shows what would be sent, sends nothing
firmware/flash.sh --first check      # asks the chip who it is, writes nothing
firmware/flash.sh --first flash      # writes F98 OS
```

Go on after `check` only if it ends with `GO ON` and keys, knob and screen still work. During `flash`,
keep your hands off every keyboard and leave the cable in until it says `DONE`.

Advice: run `firmware/flash.sh --first restore` before the first `flash`. It writes AULA's own firmware,
so it tries out the writing without our code. It is still a real flash, with the same risk of a
broken-off write, and it erases your settings.

To go back to AULA's firmware, close F98 OS (hold Fn + left Ctrl) and run:

```sh
firmware/flash.sh --first restore
```

If a flash stopped with an error, leave the cable in and run this from the other keyboard:

```sh
firmware/flash.sh --first rescue
```

### Another firmware version (VERY RISKY)

F98 OS is built on AULA's 1.01 for the V2 and 1.07 for the first F98 Pro. If yours has another version, such
as 1.25, `flash` replaces it by that one with F98 OS. **We advise against it:**

- **There is no way back.** We have no copy of your version, and it cannot be read out of your keyboard.
- **Nobody has tried it.** A keyboard sold with another version may have other parts inside. Then this can
  leave keys, knob, screen or wireless dead, or the whole keyboard, for good.
- You do not need it for the app: F98 Control does not look at the firmware version.

First ask AULA for the updater of your version and keep it. If you still want to go on (leave out `--first`
for a V2):

```sh
firmware/flash.sh --first prepare
firmware/flash.sh --first check        # writes nothing; go on only after GO ON
firmware/flash.sh --first downgrade    # advised: AULA's own firmware first, without F98 OS
firmware/flash.sh --first flash        # writes F98 OS
```

After `downgrade`, test keys, knob, screen, lights and wireless, and leave F98 OS out if something does not
work. If a flash broke off, use `rescue`.

**Please tell us how it went**, good or bad, on the
[issues page](https://github.com/Jacob7122/aula-f98-pro-v2-linux/issues). Write down the name and version
from the two commands above, the last step you did, and what works: keys, knob, screen, lights, wireless.
Add the log file as described below.

## If something goes wrong

For the first F98 Pro, add `--first` to the commands here.

- **The flash stopped with an error:** leave the cable in and run `firmware/flash.sh rescue` from the
  other keyboard. Do not run `check` in between: it could start half-written firmware.
- **"In the way":** close the program it names and start again. Nothing was sent.
- **The new screen does not open by itself:** hold Fn + left Ctrl. After two bad starts in a row it stays
  closed on purpose.
- **The keyboard stays dead and `rescue` finds nothing:** see section 5 of
  [FLASHING-PLAN.md](FLASHING-PLAN.md).

Please open an issue with the log file; the tool prints where it is. Look through it first, and take out
anything you do not want to share. Do not attach firmware files: they are AULA's.

## Building it yourself

`patch/prebuilt/f98os-auto.elf` (for the V2) holds only this project's code, built from `core/` and `patch/src/`. To
build your own, with `clang` and `lld`:

```sh
make -C firmware/patch OUT=$PWD/out
F98_ELF=$PWD/out/build/f98os-auto.elf firmware/flash.sh prepare
```

How it works, and what was tested: [patch/README.md](patch/README.md).
