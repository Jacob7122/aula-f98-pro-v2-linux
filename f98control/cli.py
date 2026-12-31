"""Command line. `f98control` without arguments starts the interface instead."""
from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from contextlib import contextmanager
from datetime import datetime

from . import __version__, core, device
from .device import DeviceError
from .store import Store

SLEEP = {"never": 0, "1": 1, "5": 2, "30": 3}
LOCKS = {"win": "win_lock", "alt-f4": "alt_f4_lock", "alt-tab": "alt_tab_lock"}
STORED = {"macros": "all macros", "base": "the key assignments", "settings": "sleep, locks and key response"}


def _effect(text):
    for e in core.EFFECTS:
        if text.lower() in (str(e.id), e.name.lower(), e.name.lower().replace(" ", "-")):
            return e
    raise argparse.ArgumentTypeError("choose from " + ", ".join(e.name.lower().replace(" ", "-") for e in core.EFFECTS))


def _rgb(text):
    try:
        return core.parse_rgb(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e


def _key_color(text):
    key, _, color = text.rpartition("=")
    if key.lower() not in core.KEY_ID:
        raise argparse.ArgumentTypeError(f"no key {key!r}. Keys: " + " ".join(core.KEY_ID))
    return core.KEY_ID[key.lower()].index, _rgb(color)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="f98control", description="Settings for the AULA F98 Pro V2 keyboard. "
                                "Without a command, the window opens.")
    p.add_argument("--version", action="version", version=f"F98 Control {__version__}")
    p.add_argument("--dry-run", action="store_true", help="print the bytes and leave the keyboard alone")
    p.add_argument("--full", action="store_true", help="with --dry-run or --trace, print screen pages whole")
    p.add_argument("--trace", action="store_true", help="print everything sent to and received from the keyboard")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask before replacing what is on the keyboard")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    c = sub.add_parser("status", help="look for the keyboard and show what was sent last")
    c.add_argument("--ping", action="store_true", help="also check that it answers")
    c = sub.add_parser("light", help="choose a lighting effect")
    c.add_argument("effect", type=_effect, help="name or number, 0 to 19")
    c.add_argument("--color", type=_rgb, default=(255, 255, 255), metavar="RRGGBB")
    c.add_argument("--rainbow", action="store_true")
    c.add_argument("--brightness", type=int, default=5, choices=range(6))
    c.add_argument("--speed", type=int, default=3, choices=range(6))
    c.add_argument("--direction", type=int, default=0, choices=(0, 1))
    c = sub.add_parser("color", help="colour single keys; the others go dark")
    c.add_argument("keys", nargs="*", type=_key_color, metavar="KEY=RRGGBB")
    c.add_argument("--all", type=_rgb, metavar="RRGGBB", help="colour for the keys not named")
    c.add_argument("--keep", action="store_true", help="start from the colours sent last")
    c.add_argument("--brightness", type=int, default=5, choices=range(6))
    sub.add_parser("clock", help="set the keyboard's clock to this computer's time")
    c = sub.add_parser("screen", help="put a picture, GIF or video on the keyboard's screen")
    c.add_argument("file")
    c.add_argument("--fit", default="fit", choices=("fit", "fill", "stretch"))
    c.add_argument("--rotate", type=int, default=0, choices=(0, 90, 180, 270))
    c.add_argument("--speed", type=float, default=1.0)
    c.add_argument("--max-frames", type=int, metavar="N")
    c = sub.add_parser("sleep", help="minutes without use before the keyboard sleeps")
    c.add_argument("minutes", choices=SLEEP)
    c = sub.add_parser("lock", help="block a key combination")
    c.add_argument("what", choices=LOCKS)
    c.add_argument("state", choices=("on", "off"))
    _os_parser(sub)
    c = sub.add_parser("profile", help="profiles saved on this computer").add_subparsers(dest="action", required=True)
    c.add_parser("list", help="show the saved profiles")
    c.add_parser("apply", help="send a profile to the keyboard").add_argument("name")
    e = c.add_parser("export", help="write a profile to a file")
    e.add_argument("name"), e.add_argument("file")
    c.add_parser("import", help="add a profile from a file").add_argument("file")
    return p


def _os_parser(sub):
    c = sub.add_parser("os", help="for a keyboard that runs F98 OS, the open firmware, instead of the stock one",
                       description="For a keyboard that runs F98 OS. The other commands are for the stock firmware."
                       ).add_subparsers(dest="action", required=True)
    c.add_parser("status", help="show version, time, settings and pictures")
    c.add_parser("time", help="set the keyboard's clock to this computer's time")
    s = c.add_parser("set", help="change a setting")
    s.add_argument("name", help="as shown by os status")
    s.add_argument("value", type=int, help="number, from 0")
    s = c.add_parser("send", help="put a picture, GIF, video or .f98a file into a slot")
    s.add_argument("file")
    s.add_argument("--slot", type=int, required=True, metavar="1-8")
    s.add_argument("--show", action="store_true", help="then show it instead of the clock")
    s.add_argument("--fit", default="fit", choices=("fit", "fill", "stretch"))
    s.add_argument("--rotate", type=int, default=0, choices=(0, 90, 180, 270))
    s.add_argument("--speed", type=float, default=1.0)
    s.add_argument("--max-frames", type=int, default=300, metavar="N", help="default 300")
    c.add_parser("erase", help="empty a slot").add_argument("slot", type=int, metavar="1-8")


def _tracer(full):
    def show(what, data):
        cut = "" if full or len(data) <= 65 else f" ... ({len(data)} bytes, --full shows all)"
        print(f"{what:5}  {(data if not cut else data[:33]).hex(' ') or 'nothing'}{cut}")
    return show


@contextmanager
def _keyboard(args):
    if args.dry_run:
        kb, show = device.FakeKeyboard(), _tracer(args.full)
        kb.link.trace = lambda what, data: show(what, data) if what in ("send", "page") else None
    else:
        kb = device.connect()
        kb.link.trace = _tracer(args.full) if args.trace else None
    try:
        with _no_interrupt():
            yield kb
    finally:
        kb.close()


@contextmanager
def _no_interrupt():
    """Stopping halfway would leave the keyboard waiting for the rest, frozen in the case of a picture."""
    def say(*_):
        try:
            print("\nThis cannot be stopped halfway. Please wait.", file=sys.stderr)
        except (OSError, ValueError, RuntimeError):  # the terminal is gone, or was being written to
            pass
    old = {s: signal.signal(s, say) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT,
                                              signal.SIGTSTP)}
    try:
        yield
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)


def _confirm(args, store, *parts):
    """The first time something is replaced for good, ask."""
    new = [text for part, text in STORED.items() if part in parts and part not in store.last_sent()]
    if args.dry_run or args.yes or not new:
        return
    print(f"This replaces {' and '.join(new)} on the keyboard. What is there now cannot be read or saved first.")
    if not sys.stdin.isatty():
        raise ValueError("Nothing was sent. Add --yes to go ahead.")
    if input("Go ahead? [y/N] ").strip().lower() not in ("y", "yes"):
        raise ValueError("Nothing was sent.")


def _send(args, store, profile, parts, send):
    with _keyboard(args) as kb, _noted(args, store, profile, parts):
        send(kb)
    if not args.dry_run:
        store.record_sent(profile, *parts)
        print("Sent.")


@contextmanager
def _noted(args, store, profile, parts):
    """After a failure nobody knows what the keyboard holds, so the old record must not stay."""
    try:
        yield
    except (DeviceError, OSError):
        if parts and not args.dry_run:
            store.record_unsure(profile, *parts)
        raise


def _status(args, store):
    if device.fake_wanted():
        print("Simulated keyboard (F98_FAKE is set)")
    elif paths := device.find():
        ok = all(os.access(p, os.R_OK | os.W_OK) for p in paths[:2] if p)
        print(f"{paths.product} at {paths.config} (settings)" + (f" and {paths.screen} (screen)" if paths.screen else "")
              + ("" if ok else "\nNo permission to use it. Install the udev rule, then replug the keyboard."))
    else:
        print(device.why_missing())
        if not args.ping:
            return 1
    if args.ping:
        with _keyboard(args) as kb:
            kb.ping()
        print("It answers.")
    sent = store.last_sent()
    print("Last sent from this computer (the keyboard cannot report its settings):" if sent else "Nothing sent yet.")
    for part, entry in sent.items():
        print(f"  {part.replace('_', ' '):11} {time.strftime('%Y-%m-%d %H:%M', time.localtime(entry.get('at', 0)))}"
              + ("  may not have arrived, send it again" if "unsure" in entry else ""))
    return 0


def _screen(args):
    from .media import Edit, ScreenSpec, encode_rgb565, load, render
    spec = ScreenSpec(core.SCREEN_W, core.SCREEN_H, core.MAX_FRAMES, device.SCREEN_DELAY_MS, 255, False, core.MIN_DELAY_UNITS)
    picture = render(load(args.file, spec), Edit(fit=args.fit, rotate=args.rotate, speed=args.speed,
                                                 max_frames=args.max_frames), spec)
    frames = [encode_rgb565(frame, spec.big_endian) for frame in picture.frames]
    if not args.dry_run:
        print(f"{len(frames)} frame{'s' * (len(frames) > 1)}, about {device.upload_seconds(len(frames)):.0f} s. "
              "Do not unplug the keyboard.")

    def progress(done, total):
        if sys.stderr.isatty() and not (args.trace or args.dry_run):
            print(f"\r{100 * done // total} %", end="\n" if done == total else "", file=sys.stderr, flush=True)
    with _keyboard(args) as kb:
        kb.upload_screen(frames, picture.delays, progress)
    if not args.dry_run:
        print("Sent.")


def _profile(args, store):
    if args.action == "list":
        print("\n".join(store.profiles()) or "No profiles saved.")
    elif args.action == "export":
        store.export_profile(store.load_profile(args.name), args.file)
    elif args.action == "import":
        print(f"Added as {store.import_profile(args.file).name!r}.")
    else:
        profile, parts = store.load_profile(args.name), ["macros", "base", "settings", "lighting"]
        found = None if device.fake_wanted() else device.find()
        if device.FN_LAYER_PROVEN and (not found or found.product == device.PRODUCT):
            parts.append("fn")
        elif any(b != core.DEFAULT for b in profile.fn.values()):
            print("Left out the Fn shortcuts. " + device.FN_BLOCKED, file=sys.stderr)
        _confirm(args, store, *parts)
        left = [*(p for p in parts if p != "lighting"), "lighting", "per_key", "per_key_on"]
        with _keyboard(args) as kb, _noted(args, store, profile, left):
            def done(part):
                names = (part, "per_key", "per_key_on") if part == "lighting" else (part,)
                left[:] = [x for x in left if x not in names]
                if not args.dry_run:
                    store.record_sent(profile, *names)
            kb.apply_profile(profile, parts, done)
        if not args.dry_run:
            print("Sent.")


def _os(args):
    from . import f98os
    link = f98os.DryLink() if args.dry_run or device.fake_wanted() else f98os.HidrawLink()
    show = _tracer(args.full)
    if args.dry_run:
        link.trace = lambda what, data: show(what, data) if what == "send" else None
    elif args.trace:
        link.trace = show
    with f98os.Keyboard(link) as kb:
        if args.action == "status":
            _os_status(kb)
        elif args.action == "time":
            kb.set_time(datetime.now())
        elif args.action == "set":
            kb.set_setting(args.name, args.value)
        elif args.action == "erase":
            kb.erase(args.slot)
        else:
            _os_send(args, kb, f98os)
    if not args.dry_run and args.action != "status":
        print("Done.")


def _os_status(kb):
    who, now = kb.identity, kb.status()
    print(f"F98 OS {who.version}, screen {who.width}x{who.height}")
    print(f"  time        {now.time or 'not set'}")
    battery = "unknown" if now.battery is None else f"{now.battery} %"
    print(f"  battery     {battery}{', charging' if now.charging else ''}")
    print(f"  connection  {now.connection}")
    print("Settings (value, highest value):")
    for name, (value, count) in kb.settings().items():
        print(f"  {name:11} {value:3} {max(0, count - 1):3}")
    if not who.slots:
        print("No memory for pictures.")
        return
    sizes = kb.slots()
    print(f"Pictures: {sum(sizes) / 1024:.0f} of {kb.capacity() / 1024:.0f} KB used")
    for slot, size in enumerate(sizes, 1):
        print(f"  slot {slot}      {f'{size / 1024:.0f} KB' if size else 'empty'}")


def _os_send(args, kb, f98os):
    if args.max_frames < 1:
        raise ValueError("--max-frames must be positive")
    kb.check_slot(args.slot)  # before the long part

    def show(word):
        def progress(done, total):
            if sys.stderr.isatty() and not (args.trace or args.dry_run):
                print(f"\r{word} {100 * done // total} %", end="\n" if done == total else "", file=sys.stderr, flush=True)
        return progress
    clip = f98os.make_clip(args.file, kb.identity.width, kb.identity.height, args.max_frames, show("converting"),
                           fit=args.fit, rotate=args.rotate, speed=args.speed)
    if not args.dry_run:
        print(f"{len(clip) / 1024:.0f} KB")
    kb.upload(args.slot, clip, show("sending"))
    if args.show:
        kb.set_setting("slot", args.slot)


def run(args, store) -> int:
    if args.command == "os":
        _os(args)
        return 0
    last = store.last_profile()
    if args.command == "status":
        return _status(args, store)
    if args.command == "light":
        last.lighting = core.Lighting(args.effect.id, args.color, args.rainbow, args.brightness, args.speed,
                                      args.direction)
        last.per_key_on = False
        _send(args, store, last, ("lighting", "per_key_on"), lambda kb: kb.set_lighting(last.lighting))
    elif args.command == "color":
        colors = {i: args.all for i in core.KEY} if args.all else dict(last.per_key) if args.keep else {}
        last.per_key, last.per_key_on = {**colors, **dict(args.keys)}, True
        if not last.per_key:
            raise ValueError("Name at least one key, such as w=ff0000, or use --all.")
        _send(args, store, last, ("per_key", "per_key_on"), lambda kb: kb.set_colors(last.per_key, args.brightness))
    elif args.command == "clock":
        with _keyboard(args) as kb:
            kb.set_clock(datetime.now())
        if not args.dry_run:
            print("Clock set.")
    elif args.command == "screen":
        _screen(args)
    elif args.command in ("sleep", "lock"):
        if args.command == "sleep":
            last.settings.sleep = SLEEP[args.minutes]
        else:
            setattr(last.settings, LOCKS[args.what], args.state == "on")
        _confirm(args, store, "settings")
        _send(args, store, last, ("settings",), lambda kb: kb.set_settings(last.settings))
        s = last.settings
        locks = [name for name, field in LOCKS.items() if getattr(s, field)]
        print(f"These settings always go together: sleep {core.SLEEP[s.sleep].lower()}, "
              f"locks {', '.join(locks) or 'none'}, Fn {'toggles' if s.fn_toggle else 'is held'}, "
              f"key response {core.RESPONSE[s.response]}.")
    else:
        _profile(args, store)
    return 0


def main(argv=None) -> int:
    args, store = parser().parse_args(argv), Store()
    try:
        code = run(args, store)
    except (DeviceError, ValueError, OSError) as e:
        print(f"f98control: {e}", file=sys.stderr)
        code = 1
    except KeyboardInterrupt:
        code = 130
    except Exception as e:
        if type(e).__name__ != "MediaError":  # f98control.media is only imported when needed
            raise
        print(f"f98control: {e}", file=sys.stderr)
        code = 1
    for problem in store.problems:
        print(f"f98control: {problem}", file=sys.stderr)
    return code
