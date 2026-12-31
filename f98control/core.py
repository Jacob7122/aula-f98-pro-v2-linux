"""Keyboard data model: keys, effects, bindings, macros, profiles, and the encoders that turn them into
bytes. Pure functions only, no device access. The bytes are explained in docs/PROTOCOL.md."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

RGB = tuple[int, int, int]
Binding = bytes  # 4 bytes
MARK = b"\xaa\x55"
FN = 96


def _int(value, low, high, what):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}, not {value!r}")
    return value


def _flag(value, what):
    if type(value) is not bool:
        raise ValueError(f"{what} must be on or off, not {value!r}")
    return value


def check_rgb(rgb) -> RGB:
    if not isinstance(rgb, (tuple, list)) or len(rgb) != 3:
        raise ValueError(f"A colour needs red, green and blue, not {rgb!r}")
    return tuple(_int(c, 0, 255, "A colour value") for c in rgb)


def parse_rgb(text: str) -> RGB:
    """'#ff8800' or 'ff8800'"""
    digits = str(text).strip().removeprefix("#")
    if len(digits) != 6 or set(digits.lower()) - set("0123456789abcdef"):
        raise ValueError(f"A colour looks like ff8800, not {text!r}")
    return tuple(bytes.fromhex(digits))


# ---------------------------------------------------------------- keys
@dataclass(frozen=True)
class Key:
    index: int; id: str; label: str; usage: int | None; x: int; y: int; w: int; h: int


KEYS: list[Key] = [Key(*row) for row in (
    (1, "esc", "Esc", 0x29, 0, 0, 31, 31),
    (2, "f1", "F1", 0x3A, 47, 0, 31, 31),
    (3, "f2", "F2", 0x3B, 86, 0, 31, 31),
    (4, "f3", "F3", 0x3C, 124, 0, 31, 31),
    (5, "f4", "F4", 0x3D, 162, 0, 31, 31),
    (6, "f5", "F5", 0x3E, 204, 0, 31, 31),
    (7, "f6", "F6", 0x3F, 243, 0, 31, 31),
    (8, "f7", "F7", 0x40, 280, 0, 31, 31),
    (9, "f8", "F8", 0x41, 318, 0, 31, 31),
    (10, "f9", "F9", 0x42, 361, 0, 31, 31),
    (11, "f10", "F10", 0x43, 399, 0, 31, 31),
    (12, "f11", "F11", 0x44, 437, 0, 31, 31),
    (13, "f12", "F12", 0x45, 473, 0, 31, 31),
    (119, "delete", "Del", 0x4C, 518, 0, 31, 31),
    (19, "grave", "`", 0x35, 0, 49, 31, 31),
    (20, "1", "1", 0x1E, 38, 49, 31, 31),
    (21, "2", "2", 0x1F, 75, 49, 31, 31),
    (22, "3", "3", 0x20, 112, 49, 31, 31),
    (23, "4", "4", 0x21, 149, 49, 31, 31),
    (24, "5", "5", 0x22, 186, 49, 31, 31),
    (25, "6", "6", 0x23, 224, 49, 31, 31),
    (26, "7", "7", 0x24, 262, 49, 31, 31),
    (27, "8", "8", 0x25, 299, 49, 31, 31),
    (28, "9", "9", 0x26, 336, 49, 31, 31),
    (29, "0", "0", 0x27, 372, 49, 31, 31),
    (30, "minus", "-", 0x2D, 408, 49, 31, 31),
    (31, "equal", "=", 0x2E, 446, 49, 31, 31),
    (103, "backspace", "Backspace", 0x2A, 482, 49, 68, 31),
    (32, "numlock", "Num", 0x53, 571, 49, 31, 31),
    (33, "num_divide", "/", 0x54, 607, 49, 31, 31),
    (34, "num_multiply", "*", 0x55, 644, 49, 31, 31),
    (122, "num_minus", "-", 0x56, 679, 49, 31, 31),
    (37, "tab", "Tab", 0x2B, 0, 86, 50, 31),
    (38, "q", "Q", 0x14, 60, 86, 31, 31),
    (39, "w", "W", 0x1A, 97, 86, 31, 31),
    (40, "e", "E", 0x08, 133, 86, 31, 31),
    (41, "r", "R", 0x15, 169, 86, 31, 31),
    (42, "t", "T", 0x17, 205, 86, 31, 31),
    (43, "y", "Y", 0x1C, 242, 86, 31, 31),
    (44, "u", "U", 0x18, 278, 86, 31, 31),
    (45, "i", "I", 0x0C, 315, 86, 31, 31),
    (46, "o", "O", 0x12, 353, 86, 31, 31),
    (47, "p", "P", 0x13, 389, 86, 31, 31),
    (48, "lbracket", "[", 0x2F, 426, 86, 31, 31),
    (49, "rbracket", "]", 0x30, 462, 86, 31, 31),
    (67, "backslash", "\\", 0x31, 501, 86, 48, 31),
    (50, "num_7", "7", 0x5F, 571, 86, 31, 31),
    (51, "num_8", "8", 0x60, 607, 86, 31, 31),
    (52, "num_9", "9", 0x61, 644, 86, 31, 31),
    (123, "num_plus", "+", 0x57, 679, 86, 31, 65),
    (55, "caps", "Caps", 0x39, 0, 122, 65, 31),
    (56, "a", "A", 0x04, 69, 122, 31, 31),
    (57, "s", "S", 0x16, 107, 122, 31, 31),
    (58, "d", "D", 0x07, 143, 122, 31, 31),
    (59, "f", "F", 0x09, 179, 122, 31, 31),
    (60, "g", "G", 0x0A, 215, 122, 31, 31),
    (61, "h", "H", 0x0B, 251, 122, 31, 31),
    (62, "j", "J", 0x0D, 287, 122, 31, 31),
    (63, "k", "K", 0x0E, 324, 122, 31, 31),
    (64, "l", "L", 0x0F, 361, 122, 31, 31),
    (65, "semicolon", ";", 0x33, 398, 122, 31, 31),
    (66, "quote", "'", 0x34, 435, 122, 31, 31),
    (85, "enter", "Enter", 0x28, 474, 122, 76, 31),
    (68, "num_4", "4", 0x5C, 571, 122, 31, 31),
    (69, "num_5", "5", 0x5D, 607, 122, 31, 31),
    (70, "num_6", "6", 0x5E, 644, 122, 31, 31),
    (73, "lshift", "Shift", 0xE1, 0, 160, 80, 31),
    (74, "z", "Z", 0x1D, 88, 160, 31, 31),
    (75, "x", "X", 0x1B, 124, 160, 31, 31),
    (76, "c", "C", 0x06, 160, 160, 31, 31),
    (77, "v", "V", 0x19, 196, 160, 31, 31),
    (78, "b", "B", 0x05, 232, 160, 31, 31),
    (79, "n", "N", 0x11, 268, 160, 31, 31),
    (80, "m", "M", 0x10, 305, 160, 31, 31),
    (81, "comma", ",", 0x36, 342, 160, 31, 31),
    (82, "period", ".", 0x37, 379, 160, 31, 31),
    (83, "slash", "/", 0x38, 417, 160, 31, 31),
    (84, "rshift", "Shift", 0xE5, 456, 160, 57, 31),
    (101, "up", "Up", 0x52, 525, 166, 31, 31),
    (86, "num_1", "1", 0x59, 571, 160, 31, 31),
    (87, "num_2", "2", 0x5A, 607, 160, 31, 31),
    (88, "num_3", "3", 0x5B, 644, 160, 31, 31),
    (106, "num_enter", "Enter", 0x58, 679, 160, 31, 66),
    (91, "lctrl", "Ctrl", 0xE0, 0, 196, 42, 31),
    (92, "lwin", "Win", 0xE3, 49, 196, 42, 31),
    (93, "lalt", "Alt", 0xE2, 94, 196, 42, 31),
    (94, "space", "Space", 0x2C, 143, 196, 223, 31),
    (95, "ralt", "Alt", 0xE6, 370, 196, 31, 31),
    (96, "fn", "Fn", None, 407, 196, 31, 31),
    (98, "rctrl", "Ctrl", 0xE4, 444, 196, 31, 31),
    (99, "left", "Left", 0x50, 488, 205, 31, 31),
    (100, "down", "Down", 0x51, 525, 205, 31, 31),
    (102, "right", "Right", 0x4F, 562, 205, 31, 31),
    (104, "num_0", "0", 0x62, 607, 196, 31, 31),
    (105, "num_period", ".", 0x63, 644, 196, 31, 31),
)]
KEY: dict[int, Key] = {k.index: k for k in KEYS}
KEY_ID: dict[str, Key] = {k.id: k for k in KEYS}

# ---------------------------------------------------------------- lighting
# Read from the V2 firmware (docs/STOCK-PROTOCOL.md 4): only these three effects use the direction.
# The position in the tuple is the value sent.
LEFT_RIGHT, UP_DOWN, ROWS = ("Right", "Left"), ("Down", "Up"), ("Right first", "Left first")


@dataclass(frozen=True)
class Effect:
    id: int; name: str; speed: bool; color: bool; directions: tuple[str, ...] = ()


EFFECTS: list[Effect] = [
    Effect(0, "Off", False, False), Effect(1, "Static", False, True), Effect(2, "Single on", True, True),
    Effect(3, "Single off", True, True), Effect(4, "Glittering", True, True), Effect(5, "Falling", True, True),
    Effect(6, "Colourful", True, False), Effect(7, "Breath", True, True), Effect(8, "Spectrum", True, False),
    Effect(9, "Outward", True, True), Effect(10, "Scrolling", True, True, UP_DOWN),
    Effect(11, "Rolling", True, True, LEFT_RIGHT), Effect(12, "Rotating", True, True),
    Effect(13, "Explode", True, True), Effect(14, "Launch", True, True), Effect(15, "Ripples", True, True),
    Effect(16, "Flowing", True, True), Effect(17, "Pulsating", True, True),
    Effect(18, "Tilt", True, True), Effect(19, "Shuttle", True, True, ROWS)]
CUSTOM_MODE = 0x80  # the per-key picture. Hexadecimal: PROTOCOL.md 2.3 writes it as plain "80"


@dataclass
class Lighting:
    effect: int = 1; rgb: RGB = (255, 255, 255); rainbow: bool = False
    brightness: int = 5; speed: int = 3; direction: int = 0

    def check(self) -> Lighting:
        _int(self.effect, 0, 19, "The effect")
        self.rgb = check_rgb(self.rgb)
        _flag(self.rainbow, "Rainbow")
        _int(self.brightness, 0, 5, "Brightness")
        _int(self.speed, 0, 5, "Speed")
        _int(self.direction, 0, 1, "The direction")
        return self


def encode_lighting(lighting: Lighting) -> bytes:
    l = lighting.check()
    p = bytearray(64)
    if l.effect:
        p[:12] = bytes((l.effect, *l.rgb, 0, 0, 0, 0, l.rainbow, l.brightness, l.speed, l.direction))
    p[14:16] = MARK
    return bytes(p)


def encode_custom_mode(brightness: int = 5) -> bytes:
    p = bytearray(64)
    p[0], p[9], p[14:16] = CUSTOM_MODE, _int(brightness, 0, 5, "Brightness"), MARK
    return bytes(p)


def _color_table(colors, size, order="RGB"):
    if sorted(order) != ["B", "G", "R"]:
        raise ValueError(f"Unknown colour order {order!r}")
    for index in colors:
        if index not in KEY:
            raise ValueError(f"There is no key with index {index!r}")
    p = bytearray(size)
    for index in KEY:  # keys without a colour are sent as black, so nothing depends on what was there before
        rgb = check_rgb(colors.get(index, (0, 0, 0)))
        p[4 * index:4 * index + 4] = bytes((index, *(rgb["RGB".index(c)] for c in order)))
    return p


def encode_colors(colors: dict[int, RGB], order: str = "RGB") -> bytes:
    """The stored per-key picture."""
    p = _color_table(colors, 576, order)
    p[-2:] = MARK
    return bytes(p)


def encode_live(colors: dict[int, RGB]) -> bytes:
    """One streamed frame. It has no end marker."""
    return bytes(_color_table(colors, 512))


# ---------------------------------------------------------------- key bindings
DEFAULT, DISABLED = bytes(4), b"\x05\x03\0\0"
MODS = [(1, "Ctrl"), (2, "Shift"), (4, "Alt"), (8, "Win"),
        (16, "Right Ctrl"), (32, "Right Shift"), (64, "Right Alt"), (128, "Right Win")]
HID: dict[int, str] = {  # USB keyboard usage -> name
    **{4 + i: chr(65 + i) for i in range(26)}, **{0x1E + i: "1234567890"[i] for i in range(10)},
    0x28: "Enter", 0x29: "Esc", 0x2A: "Backspace", 0x2B: "Tab", 0x2C: "Space", 0x2D: "-", 0x2E: "=", 0x2F: "[",
    0x30: "]", 0x31: "\\", 0x33: ";", 0x34: "'", 0x35: "`", 0x36: ",", 0x37: ".", 0x38: "/", 0x39: "Caps Lock",
    **{0x3A + i: f"F{i + 1}" for i in range(12)}, 0x46: "Print Screen", 0x47: "Scroll Lock", 0x48: "Pause",
    0x49: "Insert", 0x4A: "Home", 0x4B: "Page Up", 0x4C: "Delete", 0x4D: "End", 0x4E: "Page Down", 0x4F: "Right",
    0x50: "Left", 0x51: "Down", 0x52: "Up", 0x53: "Num Lock", 0x54: "Num /", 0x55: "Num *", 0x56: "Num -",
    0x57: "Num +", 0x58: "Num Enter", **{0x59 + i: f"Num {i + 1}" for i in range(9)}, 0x62: "Num 0",
    0x63: "Num .", 0x64: "ISO \\", 0x65: "Menu", **{0x68 + i: f"F{i + 13}" for i in range(12)},
    **{0xE0 + i: name if i > 3 else "Left " + name for i, (_, name) in enumerate(MODS)}}
MACRO_MODES = {0: "Once", 1: "A number of times", 2: "Toggle", 3: "While held", 4: "Click"}
MAX_MACROS = 100
MACRO_BYTES = 48 * 64         # the keyboard's buffer. One packet more would damage the stored Fn layer
MACRO_ROOM = (MACRO_BYTES - 400 - 2) // 8       # steps and macros together


def combo(mods: int, usage: int = 0) -> Binding:
    """A key, with modifiers (bits from MODS) if any. Usage 0 is the modifiers alone."""
    _int(mods, 0, 255, "The modifiers")
    if usage or not mods:
        _int(usage, 4, 0xDF, "The key code")
    return bytes((2, mods, usage, 0))


def macro_binding(number: int, mode: int, count: int = 1) -> Binding:
    """`number` counts from 0 and is the position in the macro list."""
    return bytes((6, _int(number, 0, MAX_MACROS - 1, "The macro number"), _int(mode, 0, 4, "The macro mode"),
                  _int(count, 1, 255, "The repeat count")))


def _keys(*usages):
    return {HID[u]: combo(0, u) for u in usages}


def _hex(**codes):
    return {name.replace("_", " "): bytes.fromhex(code) for name, code in codes.items()}


_C, _S, _A, _W = 1, 2, 4, 8
MOUSE = _hex(Left_click="01010100", Right_click="01010200", Middle_click="01010400",
             Wheel_up="01030100", Wheel_down="0103ff00")
# Earlier versions sent these for the same actions, but the V2 types three keys on 07. Saved ones are converted.
OLD_MOUSE = dict(zip(map(bytes.fromhex, ("07010000", "07020000", "07040000", "07000100", "0700ff00")), MOUSE.values()))
CATEGORIES: dict[str, dict[str, Binding]] = {
    "Letters": _keys(*range(4, 0x1E)),
    "Numbers": _keys(*range(0x1E, 0x28)),
    "Symbols": _keys(0x35, 0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x33, 0x34, 0x36, 0x37, 0x38, 0x64),
    "Function keys": _keys(*range(0x3A, 0x46), *range(0x68, 0x74)),
    "Navigation": _keys(0x29, 0x2B, 0x28, 0x2C, 0x2A, 0x49, 0x4C, 0x4A, 0x4D, 0x4B, 0x4E, 0x52, 0x51, 0x50, 0x4F,
                        0x46, 0x48, 0x65),
    "Numpad": _keys(0x62, *range(0x59, 0x62), 0x63, 0x54, 0x55, 0x56, 0x57, 0x58),
    "Modifiers": {HID[0xE0 + i]: combo(bit) for i, (bit, _) in enumerate(MODS)},
    "Media": {"Play / pause": b"\x03\xcd\0\0",
              **_hex(Stop="03b70000", Previous_track="03b60000", Next_track="03b50000",
                     Volume_up="03e90000", Volume_down="03ea0000", Mute="03e20000")},
    "Mouse": MOUSE,
    "System": _keys(0x39, 0x53, 0x47),  # as plain keys: the "special" codes for these may be mouse buttons
    "Shortcuts": {name: combo(mods, usage) for name, mods, usage in (
        ("Copy", _C, 0x06), ("Cut", _C, 0x1B), ("Paste", _C, 0x19), ("Undo", _C, 0x1D), ("Redo", _C, 0x1C),
        ("Select all", _C, 0x04), ("Save", _C, 0x16), ("Find", _C, 0x09), ("New tab", _C, 0x17),
        ("Close tab", _C, 0x1A), ("Close window", _A, 0x3D), ("Switch window", _A, 0x2B),
        ("Lock screen", _W, 0x0F), ("Show desktop", _W, 0x07), ("File manager", _W, 0x08), ("Run", _W, 0x15),
        ("Area screenshot", _W | _S, 0x16), ("Task manager", _C | _S, 0x29))},
    "Macros": {f"Macro {n + 1}": macro_binding(n, 0) for n in range(MAX_MACROS)},  # show only as many as exist
    "Disable": {"Disabled": DISABLED}}
_NAMES = {code: name for title, group in CATEGORIES.items() if title != "Macros" for name, code in group.items()}
_FIXED = {DEFAULT, DISABLED, *CATEGORIES["Media"].values(), *MOUSE.values()}


def check_binding(binding) -> Binding:
    """Only actions with known bytes are accepted."""
    b = bytes(binding) if isinstance(binding, (bytes, bytearray)) else b""
    if len(b) == 4 and (b in _FIXED or b[0] == 2 and b == combo(b[1], b[2])
                        or b[0] == 6 and b == macro_binding(*b[1:])):
        return b
    raise ValueError(f"Unknown key action {b.hex(' ') or repr(binding)}")


def describe(binding: Binding, macros=()) -> str:
    b = bytes(binding)
    if b == DEFAULT:
        return "Default"
    if b in _NAMES:
        return _NAMES[b]
    if len(b) == 4 and b[0] == 2:
        return " + ".join([name for bit, name in MODS if b[1] & bit]
                          + ([HID.get(b[2], f"key {b[2]:#04x}")] if b[2] else []))
    if len(b) == 4 and b[0] == 6:
        name = macros[b[1]].name if b[1] < len(macros) else f"{b[1] + 1} (missing)"
        how = {0: "", 1: f", {b[3]} times"}.get(b[2], f", {MACRO_MODES.get(b[2], '?').lower()}")
        return f"Macro: {name}{how}"
    return "Unknown " + b.hex(" ")


def own_action(key: Key) -> Binding:
    """What the key does by itself, spelled out. The Fn key has no such code and stays zero."""
    if key.usage is None:
        return DEFAULT
    return combo(1 << key.usage - 0xE0) if key.usage >= 0xE0 else combo(0, key.usage)


def encode_layer(bindings: dict[int, Binding], explicit=False) -> bytes:
    """A whole layer. Keys that are not named, or are DEFAULT, get zeros, or their own action if `explicit`.
    Explicit is for the base layer, so that typing does not depend on what the keyboard makes of zeros."""
    p = bytearray(576)
    if explicit:
        for key in KEYS:
            p[4 * key.index:4 * key.index + 4] = own_action(key)
    for index, binding in bindings.items():
        if index not in KEY:
            raise ValueError(f"There is no key with index {index!r}")
        code = check_binding(binding)
        if index == FN and code != DEFAULT:
            raise ValueError("The Fn key cannot be changed.")
        if code != DEFAULT:
            p[4 * index:4 * index + 4] = code
    p[-2:] = MARK
    return bytes(p)


# ---------------------------------------------------------------- macros
BUTTONS = {1: "Left button", 2: "Right button", 4: "Middle button"}
MIN_DELAY, MAX_DELAY = 10, 65535


@dataclass
class Event:
    kind: str       # "key" or "mouse"
    code: int       # keyboard usage (E0..E7 are the modifiers), or a button from BUTTONS
    press: bool
    delay: int = MIN_DELAY  # ms to wait after the event; anything under 10 is sent as 10

    def check(self) -> Event:
        if self.kind == "key":
            _int(self.code, 4, 0xE7, "The key code")
        elif self.kind != "mouse":
            raise ValueError(f"Unknown macro event {self.kind!r}")
        elif type(self.code) is not int or self.code not in BUTTONS:
            raise ValueError(f"Unknown mouse button {self.code!r}")
        _flag(self.press, "Press")
        _int(self.delay, 0, MAX_DELAY, "A macro delay")
        return self

    def label(self) -> str:
        names = HID if self.kind == "key" else BUTTONS
        return f"{names.get(self.code, f'key {self.code:#04x}')} {'down' if self.press else 'up'}"


@dataclass
class Macro:
    name: str
    events: list[Event] = field(default_factory=list)

    def check(self) -> Macro:
        check_name(self.name)
        for event in self.events:
            event.check()
        return self

    def to_dict(self) -> dict:
        return {"name": self.name, "events": [[e.kind, e.code, e.press, e.delay] for e in self.events]}

    @staticmethod
    def from_dict(d: dict) -> Macro:
        try:
            return Macro(d["name"], [Event(*e) for e in d["events"]]).check()
        except (KeyError, TypeError) as e:
            raise ValueError(f"Not a valid macro ({e})") from e


def encode_macros(macros: list[Macro]) -> bytes:
    if len(macros) > MAX_MACROS:
        raise ValueError(f"The keyboard holds {MAX_MACROS} macros at most.")
    used = len(macros) + sum(len(m.events) for m in macros)
    if used > MACRO_ROOM:
        raise ValueError(f"The macros are too long: {used} steps and macros together, and the keyboard holds {MACRO_ROOM}.")
    pointers, body = bytearray(400), bytearray()
    for n, macro in enumerate(macros):
        macro.check()
        if not macro.events:
            pointers[4 * n:4 * n + 4] = b"\xff\xff\xff\xff"
            continue
        pointers[4 * n:4 * n + 2] = (400 + len(body)).to_bytes(2, "little")
        body += (2 * len(macro.events)).to_bytes(2, "little") + bytes(6)
        for e in macro.events:
            action = (0xB0 if e.press else 0x30) if e.kind == "key" else (0x90 if e.press else 0x10)
            body += bytes((0, 0, e.code, action)) + max(e.delay, MIN_DELAY).to_bytes(2, "little") + b"\0\x50"
    data = pointers + body
    data += bytes(-(len(data) + 2) % 64 + 2)
    if len(data) > MACRO_BYTES:
        raise ValueError("The macros do not fit in the keyboard.")
    data[-2:] = MARK
    return bytes(data)


# These keep their built-in Fn function whatever is stored for them.
FN_FIXED = {k.index for k in KEYS if k.usage in (0x29, 0x3E, 0x3F, 0x2A, 0x31, 0x38, 0xE5, 0xE3, 0xE6, 0xE4)}


# ---------------------------------------------------------------- settings and clock
SLEEP: dict[int, str] = {0: "Never", 1: "1 minute", 2: "5 minutes", 3: "30 minutes"}
RESPONSE: dict[int, str] = {1: "2-3 ms", 2: "5-6 ms", 3: "8-9 ms", 4: "13-14 ms", 5: "17-18 ms"}
# Read from the V2 firmware (docs/STOCK-PROTOCOL.md 2).
SETTINGS_BYTES = {"alt_tab_lock": 2, "alt_f4_lock": 3, "win_lock": 4, "fn_toggle": 5, "sleep": 6, "response": 8}


@dataclass
class Settings:
    win_lock: bool = False; alt_f4_lock: bool = False; alt_tab_lock: bool = False; fn_toggle: bool = False
    sleep: int = 2; response: int = 2

    def check(self) -> Settings:
        for name in ("win_lock", "alt_f4_lock", "alt_tab_lock", "fn_toggle"):
            _flag(getattr(self, name), name)
        _int(self.sleep, 0, 3, "The sleep setting")
        _int(self.response, 1, 5, "The key response")
        return self


def encode_settings(settings: Settings) -> bytes:
    settings.check()
    p = bytearray(64)
    p[1], p[62:] = 1, MARK
    for name, position in SETTINGS_BYTES.items():
        p[position] = getattr(settings, name)
    return bytes(p)


def encode_clock(when: datetime) -> bytes:
    _int(when.year, 2000, 2099, "The year")
    return (bytes((0, 1, 0x5A, when.year - 2000, when.month, when.day, when.hour, when.minute, when.second, 0,
                   when.isoweekday() % 7)) + bytes(51) + MARK)


# ---------------------------------------------------------------- screen
SCREEN_W, SCREEN_H = 240, 135
FRAME_BYTES = SCREEN_W * SCREEN_H * 2
PAGE = 4096
MIN_DELAY_UNITS = 16          # the keyboard plays anything shorter as 50 ms
MAX_FRAMES, MAX_PAGES = 141, 2231  # more overwrites the keyboard's own graphics for good


def encode_screen(frames: list[bytes], delays: list[int]) -> bytes:
    """Frames are little-endian RGB565, delays are in units of device.SCREEN_DELAY_MS."""
    count = _int(len(frames), 1, MAX_FRAMES, "The number of frames")
    if len(delays) != count:
        raise ValueError(f"{count} frames need {count} delays, not {len(delays)}")
    for frame in frames:
        if len(frame) != FRAME_BYTES:
            raise ValueError(f"A frame must have {FRAME_BYTES} bytes, not {len(frame)}")
    header = bytes((count, *(max(MIN_DELAY_UNITS, _int(int(d), 1, 255, "A frame delay")) for d in delays))).ljust(256, b"\0")
    data = b"".join((header, *frames))
    data += bytes(-len(data) % PAGE)
    check_screen(data)
    return data


def screen_pages(count: int) -> int:
    return -(-(256 + count * FRAME_BYTES) // PAGE)


def check_screen(data: bytes) -> int:
    """-> number of pages. Raises ValueError unless the buffer is safe to send."""
    pages, rest = divmod(len(data), PAGE)
    if rest or not 1 <= pages <= MAX_PAGES or not 1 <= data[0] <= MAX_FRAMES:
        raise ValueError(f"A screen upload can have {MAX_FRAMES} frames and {MAX_PAGES} pages at most.")
    if pages != screen_pages(data[0]) or 0 in data[1:1 + data[0]]:
        raise ValueError("The screen data does not match its header.")
    return pages


def decode_screen(data: bytes) -> tuple[list[bytes], list[int]]:
    check_screen(data)
    return ([data[256 + i * FRAME_BYTES:256 + (i + 1) * FRAME_BYTES] for i in range(data[0])],
            list(data[1:1 + data[0]]))


# ---------------------------------------------------------------- profiles
def check_name(name) -> str:
    if not isinstance(name, str) or not name.strip() or len(name) > 60 or not name.isprintable():
        raise ValueError("A name needs 1 to 60 printable characters.")
    return name


PROFILE_FORMAT, PROFILE_VERSION = "f98-control-profile", 2


@dataclass
class Profile:
    """Everything the app manages. The keyboard itself has no profiles."""
    name: str = "Default"
    lighting: Lighting = field(default_factory=Lighting)
    per_key: dict[int, RGB] = field(default_factory=dict)
    per_key_on: bool = False
    base: dict[int, Binding] = field(default_factory=dict)
    fn: dict[int, Binding] = field(default_factory=dict)
    macros: list[Macro] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)

    def check(self) -> Profile:
        """Raises ValueError if any part could not be sent. See also `missing_macros`."""
        check_name(self.name)
        _flag(self.per_key_on, "Per-key colours")
        encode_lighting(self.lighting), encode_colors(self.per_key), encode_settings(self.settings)
        encode_layer(self.base), encode_layer(self.fn), encode_macros(self.macros)
        return self

    def missing_macros(self) -> list[int]:
        """Indices of keys that play a macro this profile does not have, or an empty one."""
        return sorted({i for layer in (self.base, self.fn) for i, b in layer.items()
                       if b[0] == 6 and not (b[1] < len(self.macros) and self.macros[b[1]].events)})

    def to_dict(self) -> dict:
        return {"format": PROFILE_FORMAT, "version": PROFILE_VERSION, "name": self.name,
                "lighting": {**asdict(self.lighting), "rgb": bytes(self.lighting.rgb).hex()},
                "per_key": {str(i): bytes(c).hex() for i, c in sorted(self.per_key.items())},
                "per_key_on": self.per_key_on,
                "base": {str(i): bytes(b).hex() for i, b in sorted(self.base.items())},
                "fn": {str(i): bytes(b).hex() for i, b in sorted(self.fn.items())},
                "macros": [m.to_dict() for m in self.macros], "settings": asdict(self.settings)}

    @staticmethod
    def from_dict(d: dict) -> Profile:
        if not isinstance(d, dict) or d.get("format") != PROFILE_FORMAT:
            raise ValueError("This is not an F98 Control profile.")
        if d.get("version") not in (1, PROFILE_VERSION):
            raise ValueError("This profile was made by a different version of F98 Control.")
        try:
            lighting = Lighting(**{**d["lighting"], "rgb": parse_rgb(d["lighting"]["rgb"])})
            layer = lambda name: {int(i): OLD_MOUSE.get(b := bytes.fromhex(x), b) for i, x in d[name].items()}
            settings = dict(d["settings"])
            if type(r := settings.get("response")) is int:      # version 1 was one step off, and 0 acts like 2
                settings["response"] = 2 if r == 0 else r + 1 if d["version"] == 1 and r < 5 else r
            return Profile(d["name"], lighting, {int(i): parse_rgb(c) for i, c in d["per_key"].items()},
                           d["per_key_on"], layer("base"), layer("fn"), [Macro.from_dict(m) for m in d["macros"]],
                           Settings(**settings)).check()
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"The profile is damaged ({e}).") from e
