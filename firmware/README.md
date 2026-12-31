# F98 OS

An open-source system for the small colour screen of the AULA F98 Pro V2
keyboard: clock and status, a menu for the lighting and the keyboard's
settings, 19 screen themes, and four games (Blocks,
Pong, Breakout and a 3D maze).

**It runs on a real keyboard,** added to AULA's own firmware. How to install it, and the risks:
[INSTALL.md](INSTALL.md). How that works: [patch/README.md](patch/README.md).

`port/` holds the start of a separate QMK port that would replace AULA's firmware completely. It cannot
build a flashable image until the board's wiring is known.

## Try it on a PC

Needs a C compiler, make and the SDL2 development files.

    make
    build/f98sim-240x135        # or build/f98sim-128x128

Hold the left mouse button (or press L) to open the menu, turn the wheel to
move, click to choose. The window lists the other keys.

    make test     # rules, menu, settings, drawing; with sanitizers
    make shots    # every screen in every theme, as PNG files in build/shots
    make size     # flash and RAM on a Cortex-M0

`build/f98headless-240x135 [-o DIR] [-s SCALE] SCRIPT` runs without a window;
its commands are described at the top of `sim/headless.c`.

## Controls in the simulator

| | Menu | Blocks | Pong | Breakout | 3D maze |
| --- | --- | --- | --- | --- | --- |
| Turn knob | choose | move | paddle (left one with two players) | paddle | turn left, right |
| Press knob | select | rotate | pause | launch the ball | walk |
| Hold knob | back | hard drop | pause | pause | pause |
| Arrows | choose, back, select | move, rotate, soft drop | paddle (right one with two players) | paddle, launch | turn, walk |
| Enter / Space | select | rotate back / hard drop | pause | launch the ball | walk |
| Esc | back | pause | pause | pause | pause |

In the maze, walk to the smiley. After a push you walk on by yourself through corridors
where there is nothing to decide.

On the keyboard only the knob is used, and Pong is offered against the computer only.

## Pictures and GIFs

The menu item "Picture" shows one of up to 8 stored pictures or GIFs instead of
the clock. The converter needs Python with Pillow and NumPy, and uses the
desktop app's picture code from the folder above this one:

    mkdir -p clips
    python3 slots/f98slot.py cat.gif -o clips/slot1.f98a
    build/f98sim-240x135 --slots clips

    make -C slots test

`link/` receives them over USB from `f98-control os send` (tested in simulation only).
The flash area for them still has to be set up for each board.

## Layout

| Folder | Content |
| --- | --- |
| `core/` | The system in C11: no heap, floating point or framebuffer. It draws in strips. |
| `link/` | USB link to the app: status, clock, settings, pictures. See `link/PROTOCOL.md` |
| `slots/` | Stored pictures and GIFs: format, player, storage and converter |
| `core/f98_hal.h` | Everything a hardware port has to provide |
| `core/f98_data.c` | Effects, colours and other lists (provisional) |
| `core/f98_theme.c` | The themes |
| `sim/` | Pretend keyboard, window and script runner |
| `tests/` | Tests |
| `patch/` | F98 OS inside AULA's firmware: the version that runs on the keyboard |
| `port/` | Unfinished QMK port, not flashable |
| `tools/` | Flashing tools, font generator, size report, contact sheets |

The screen size is set with `F98_W` and `F98_H`. Fonts, icons and themes are
original work; `tools/gen_fonts.py` holds the artwork.

## Licence

GPL-2.0-or-later, see `LICENSE`. Not connected with or endorsed by AULA.
