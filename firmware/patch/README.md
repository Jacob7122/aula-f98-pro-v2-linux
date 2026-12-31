# F98 OS inside the official firmware

This folder adds F98 OS to your own copy of AULA's firmware for the F98 Pro V2, or for the first F98 Pro
(`make MODEL=first`, addresses in `src/stock_first.h`; written to one
real keyboard, sold with 1.25, where knob and screen did not work: 1.07 does not fit its board),
or for its firmware 1.20 (`make MODEL=first-1.20`, addresses in `src/stock_first120.h`; works on
that same keyboard). They never mix.
AULA's firmware keeps doing everything it does now: keys, lights, radio, and the
updater. F98 OS only borrows the screen and the knob when you ask it to.

**State:** three builds have run on one real F98 Pro V2: knob, lights and saved settings work there. The
present build changes only when F98 OS opens by itself, and has run only in the emulator so far.
Nothing in this folder can write to a keyboard; that is `../INSTALL.md`.

## Using it

- **It comes back by itself** when the stock menu, an upload or another page of the stock firmware
  is done with the screen; not if you closed it.
- **It opens by itself** about 1.5 seconds after the keyboard is switched on, as soon as
  AULA's start picture is done. After any other restart, for example by an updater, it
  waits 10 seconds. It waits longer while AULA's menu is open or the computer is
  sending a picture.
- **Close or open it:** hold **Fn + left Ctrl**, and nothing else, for 1.5 seconds (opening works
  from 10 seconds after the start). Once closed, it stays closed until the next start.
- **Keep it off:** hold Esc from the start for 3 seconds. It then stays off until the
  next start. Esc held for a second within the first 10 seconds also closes it.
- **On the clock,** turning the knob changes the computer's volume and says so on the
  screen. Pushing the knob opens the menu (mute is not on the knob while F98 OS is open).
- **In the menu,** turn, push to choose, hold to go back. Fn + knob gives the screen to
  AULA's own menu.
- Typing always works, also in the menu and in games. Games use only the knob, so
  Pong is offered against the computer only.

Why Fn + left Ctrl: with Fn held, AULA's firmware uses left Ctrl for nothing; it
just sends Ctrl, which does nothing on its own. The other Fn keys mostly have a job
or type a letter.

## What does not work yet

- The entries for screen brightness and Mac/Windows move in the menu but change nothing.
- Pictures and GIFs are shown by AULA's screen only.
- If the knob's push was given another key, that key is also sent while F98 OS is open.

## Saving

F98 OS keeps its own settings in two flash pages that AULA's firmware never uses (0x3C000 and 0x3D000):
numbered records with a checksum, and only the page without the newest record is ever erased. Lights and
sleep time are stored where AULA's firmware keeps them, by its own routines. Nothing is written in the
first 10 seconds, within 2 seconds of a key press, or while the computer sends something. If power fails
while AULA's page with the lights is rewritten, the keyboard may fall back to factory settings; its own Fn
light keys have the same weak moment.

## How it works

One call in the main loop (4 bytes at 0x804) leads to our code, which lies in flash
that was empty, from 0x19400. Everything else stays byte for byte the same.

| When | What our code touches |
|---|---|
| before it opens | a few bytes in the heap of AULA's firmware, which it never uses, and less of its stack than the step we stand in front of needs |
| when opening | the chip's reset flags (read and cleared, once); tests with interrupts off that the RAM above AULA's is there and is not the lower RAM again; if not, F98 OS stays off until the next start |
| while open | its own RAM and stack (16 KB of RAM are enough), at most one strip of the screen per pass (10 rows in the 3D maze), and not while a key is changing |

**The knob** is read straight from its two contacts, also in the middle of drawing. AULA's
own reader wants to see each position in four passes of the main loop in a row, which is
too slow while something draws, so quick clicks got lost.

**If F98 OS crashes or hangs**, the keyboard restarts into AULA's firmware. Two guards that
do not depend on each other keep that from turning into a loop:

1. A mark in RAM counts openings that did not end well. It is set before F98 OS opens and
   cleared when it is closed or has run for 20 seconds. After one bad end F98 OS opens by itself
   only after 10 seconds; after two in a row only by the gesture. Pulling the cable or switching
   off within 20 seconds of an opening can look like a bad end, too.
2. The chip notes that it was switched on. F98 OS opens early only if that note is there, and
   it removes the note first and checks that it is gone. After any other restart it waits
   10 seconds, so the updater always has time, even if the RAM forgets the mark.

**Before you use an updater, AULA's or ours, close F98 OS**, or replug the keyboard. In the
emulator the updater's packet gets through even while F98 OS is open, but then the
stack is in our RAM, and it is unknown whether the chip's ROM sets up its own.

## Building and testing

    make            # needs clang, ld.lld
    python3 f98patch.py stock.bin ~/.cache/f98-firmware-study/patch/build/f98os-auto.elf patched.bin
    make test       # needs cc, NumPy, Pillow; a few minutes

`f98patch.py` accepts only two official images, checked by sha256 (sum of 16-bit words 59DF for the V2, CAFE for the
first F98 Pro),
lists each changed byte range, and refuses to write a file if the vector table, start
code, USB interrupt, way to the updater, settings pages, end mark or anything else of
AULA's would change. Keep the patched file to yourself: most of it is AULA's.

Other builds: `f98os` (opens only by the gesture), `square` (only a coloured square; a knob turn removes it), `hang` and
`crash` (fail on purpose, for the tests; `-auto` as above).

## What the emulator shows, and what it cannot

Tested by `tests/test_patch.py` with the real image: the same screen, reports and
flash writes as the original until the gesture; the updater's packet reaches the jump
to the chip's ROM before the gesture, while F98 OS is open and draws, and while our code
hangs; restart into AULA's firmware after a hang, a crash and a stack overrun; no key
press and no click of the knob lost or doubled in all 19 themes, in 12 minutes each of Blocks and Pong and 8 minutes each of Breakout and the 3D maze, also
with a flash twice as slow in two themes; RAM of 12, 16,
24 and 32 KB, where missing RAM faults, repeats the lower RAM or reads 0.

Not modelled, so not proven:

- the ROM behind the updater's jump, and whether RAM survives a restart
- whether this chip's reset flags work as in the documentation of its family. If it called
  every restart a power-on *and* lost its RAM, a crashing F98 OS would restart every 1.5 seconds;
  in the emulator the updater's packet still gets through then, from 0.15 seconds on
- waiting times of the real flash: our drawing will be slower than measured here
- the watchdog's real time limit (0.25 s assumed)
- Bluetooth, 2.4 GHz, battery operation and sleep while F98 OS is open
- the real screen's reaction, the lights, and the content of the picture chip
  (the emulated stock screen shows noise in place of AULA's pictures)

The largest risk is one that no emulator can remove: if the keyboard no longer starts
with the new image, the updater cannot be reached by USB, and it has to be opened.
