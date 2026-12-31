# F98 Control user guide

For installing and the safety notes, see the [README](../README.md). The screenshots come from the built-in simulator.

- [How it works](#how-it-works)
- Pages: [Lighting](#lighting), [Keys](#keys), [Macros](#macros), [Screen](#screen), [Live](#live), [Games](#games), [Profiles](#profiles), [Settings](#settings)
- [Command line](#command-line)
- [Troubleshooting](#troubleshooting)

## How it works

Changes to lighting, keys, macros and keyboard settings wait at the bottom of the window until you press **Apply**. **Revert** goes back to what was sent last. Some things act without Apply: live effects, games, the clock, and sending a picture.

The keyboard cannot report its settings. The app remembers what it sent, so changes made with the keyboard's own Fn keys or on another computer do not show up here.

A note saying "Not confirmed on this keyboard yet" marks something nobody has checked on this model. The [status table](../README.md#what-works) has the full list.

| Shortcut | Action |
| --- | --- |
| Ctrl+S | Apply |
| Ctrl+Z, Ctrl+Shift+Z | Undo, redo |
| Ctrl+1 to Ctrl+8 | Go to a page |
| Ctrl+Q | Quit |

If you quit while something is being sent, the app finishes that first and then closes by itself.

Closing the window leaves the app in the system tray, if your desktop has one. You can change that in Settings.

## Lighting

![Lighting page, effects](../assets/screenshots/lighting-effects.png)

**Effects** are built into the keyboard and run without the computer. Pick one, then set colour, brightness and speed. Only Scrolling, Rolling and Shuttle have a direction.

**Per-key colours** is a painter:

- The tools are select, brush, fill, row, gradient, pick up a colour, and erase. The right mouse button always erases.
- **Ready-made…** has finished layouts, and can take the colours from a picture.
- **Spread** lays a palette over the selected keys, or over all of them.
- **Show on the keyboard while I paint** is a preview. Nothing is stored until you press Apply.

## Keys

![Keys page](../assets/screenshots/keys.png)

Click a key, then click what it should do: another key, a media key, a shortcut, a combination or a macro. The search box looks through all actions. **Disable** turns a key off, and **Restore** gives it back its own action.

- Mouse buttons and the wheel are in the list, but they are not confirmed on this keyboard yet.
- **With Fn held** changes the shortcuts you get with Fn. Ten of them are fixed by the keyboard (Esc, F5, F6, Backspace, `\`, `/`, right Shift, left Win, right Alt, right Ctrl). "Restore defaults" brings the built-in ones back.
- The Fn key itself can never be changed.

## Macros

![Macros page](../assets/screenshots/macros.png)

1. Press **Record** and type. Mouse buttons count while the pointer is inside the box.
2. Fix the steps in the table if you need to. **Waits…** changes many waits at once.
3. Under **Put on a key**, choose a key and press **Assign**, then **Apply**.

Playing once is confirmed. The other ways to play (a number of times, toggle, while held, click) are not confirmed yet.

The keyboard has room for 100 macros, and for 333 macros and steps together. The shortest wait is 10 ms.

## Screen

![Screen page](../assets/screenshots/screen.png)

Drop a picture, GIF or video on the page, or pick one of the **Built-in…** animations; the list says how long each takes to send. The preview shows the picture as it is sent, at 240 x 135 pixels. Videos need `ffmpeg`.

The tabs crop and turn the picture, change its colours and speed, and add text. Drag the handles under the preview to cut a clip.

**Send to the keyboard…** replaces the picture that is there now:

| Frames | Time |
| --- | --- |
| 1 | about 2 seconds |
| 40 | about 1 and a half minutes |
| 141, the most possible | about 5 and a half minutes |

**An upload cannot be stopped. Do not unplug the keyboard, and do not turn off or suspend the computer, until it is done.** Short animations work; how fast they play on the keyboard is not confirmed yet.

**Set the clock** gives the keyboard your computer's time. **Keep it right by itself** repeats that when the keyboard connects and every 30 minutes.

## Live

![Live page](../assets/screenshots/live.png)

The computer draws these effects and sends them to the keys while the app runs. Nothing is stored in the keyboard. Choose one and press **Start**.

- **To look at:** Aurora, Fire, Plasma, Rain, Starfield, Lava lamp, Comet, Gradient sweep, Picture.
- **To read:** System monitor, Clock, Timer.
- **Music** reacts to what the computer plays. It listens to the sound output, never to a microphone, and needs `parec` and `pactl`. It has not been confirmed with real sound yet.

## Games

![Games page](../assets/screenshots/games.png)

Click the drawn keyboard or press **Play**, and play on the key lights. The game only gets your keys while the app's window is in front. When you switch away it pauses, and the lights go back to what they showed before.

**Blocks** lies on its side. Pieces come in at the right and fall to the left. Fill a slanting column of five keys, such as F1 1 Q A Z, to clear it. The next piece shows on the number pad.

| Key | Blocks |
| --- | --- |
| Up, Down | Change the lane |
| Left | Fall faster |
| Right or X | Turn |
| Right Ctrl or Z | Turn back |
| Space | Drop |
| Enter | Start, pause, carry on, play again |
| Esc or P | Pause |

**Pong** is for one player against the computer, or two on one keyboard. The first to 5 points wins.

| Key | One player | Two players |
| --- | --- | --- |
| Up, Down | Your paddle | Right paddle |
| W, S or `` ` ``, Tab | Your paddle | Left paddle |
| Enter | Start, pause, carry on, play again | the same |
| Esc or P | Pause | Pause |

## Profiles

![Profiles page](../assets/screenshots/profiles.png)

A profile is a complete setup kept on your computer: lighting, key colours, keys, macros and keyboard settings. It does not hold the picture on the screen.

**Put on the keyboard** sends all of it. **Open for editing** loads it without sending. Profiles can also be exported to a file, imported, and chosen from the tray menu.

## Settings

![Settings page](../assets/screenshots/settings.png)

- **Keyboard:** sleep time, key response, how the Fn key works, and blocking the Windows key, Alt+F4 or Alt+Tab. None of these are confirmed on this keyboard yet. They are sent with Apply.
- **This app:** start at login, stay in the tray, moving previews.
- **Send everything…** is for when the keyboard was reset or changed elsewhere.
- **Back to defaults…** resets lighting, keys and keyboard settings in the app. Your macros stay, and nothing is sent until you press Apply.
- **Diagnostics…** makes a text for a bug report. **Permission…** shows how to install the permission rule.

## Command line

Any command makes the app run in the terminal instead of opening the window. After installing, the program is `f98-control`. From a copy of the source, use `python3 -m f98control`.

Put `--dry-run` first to see the bytes without touching the keyboard:

```sh
f98-control --dry-run light scrolling --rainbow --speed 4
```

More examples, which work with `--dry-run` too:

```sh
f98-control light static --color ff8800 --brightness 3
f98-control light off
f98-control color w=ff0000 a=ff0000 s=ff0000 d=ff0000 --all 202020
f98-control clock
f98-control screen picture.png --fit fill
f98-control screen clip.gif --max-frames 40
f98-control sleep 30
f98-control lock win on
f98-control profile apply Work
```

These only look or work with files:

```sh
f98-control status --ping
f98-control profile list
f98-control profile export Work work.json
f98-control profile import work.json
```

- `status --ping` asks the keyboard for an answer and changes nothing.
- `sleep` takes `never`, `1`, `5` or `30` minutes. `lock` takes `win`, `alt-f4` or `alt-tab`. Both also send the other keyboard settings the app sent last, or its defaults.
- The first time a command replaces keys, macros or keyboard settings, it asks. In a script, add `--yes` before the command.
- `f98-control light --help` lists the options of one command.

## Troubleshooting

The bottom left corner shows the connection, and a banner explains any problem.

| What you see | What to do |
| --- | --- |
| **Looking for the keyboard…** | Wait a moment. This is normal just after starting. |
| **No keyboard found** | Use the USB cable and set the keyboard to wired mode. The 2.4 GHz receiver and Bluetooth do not work with this app. |
| **Found a keyboard that calls itself…** | It is another model or version, such as the first F98 Pro or the V3. They share the USB ID but are not supported yet. Please open an issue with the name it shows. |
| **…waiting in its update mode** | A firmware update broke off. See [firmware/INSTALL.md](../firmware/INSTALL.md#if-something-goes-wrong). |
| **This app may not open it yet** | Press **Allow access…** and follow the two steps, or see [the permission rule](../README.md#the-permission-rule). Unplug the keyboard and plug it in again afterwards. |
| **Another program is using the keyboard** | Close the other program. The app connects by itself. |
| **The keyboard was unplugged** | Plug it in again. Your unsent changes are kept. |
| **The keyboard does not answer** | Wait a few seconds. If it stays, unplug the keyboard and plug it in again. |
| **Simulated keyboard** | The app was started with `F98_FAKE=1`. Start it without that to use the real one. |

Other problems:

- **"The picture was not sent completely"** or **"still waiting for an unfinished picture":** unplug the keyboard, plug it back in once, then send the picture again.
- **The app and the keyboard disagree:** use Settings > **Send everything…**.
- **Keys do the wrong thing:** Keys > **Restore defaults…**, then Apply.
- **A second start opens no new window:** only one copy runs, and it shows the window that is already there.
- **Music does nothing:** install the PulseAudio tools (`libpulse` or `pulseaudio-utils`) and check that something is playing.
- **Still stuck:** open an issue and paste the text from Settings > **Diagnostics…**.
