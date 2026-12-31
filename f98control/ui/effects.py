"""Moving pictures of the keyboard's effects. They are drawn from the effect names: the keyboard does not
say how its own look exactly, so they give an idea and nothing more."""
import colorsys, math, random

from .. import core

W = max(k.x + k.w for k in core.KEYS)
H = max(k.y + k.h for k in core.KEYS)
MID = {k.index: (k.x + k.w / 2, k.y + k.h / 2) for k in core.KEYS}
ORDER = [k.index for k in sorted(core.KEYS, key=lambda k: (round(k.y / 37), k.x))]
TAU = 2 * math.pi
CX, CY = W / 2, H / 2

ABOUT = {0: "All key lights are off.", 1: "Every key stays lit.", 2: "Keys light up when you press them.",
         3: "Everything is lit; keys go dark when you press them.", 4: "Keys sparkle at random.",
         5: "Light falls like snow.", 6: "The colours drift over all keys together.", 7: "The light swells and fades.",
         8: "The whole keyboard moves through the colours.", 9: "Rings spread from the middle.",
         10: "A band of light moves up or down.", 11: "A band of light moves sideways.", 12: "The light turns around the middle.",
         13: "A burst starts at each key you press.", 14: "Light shoots along the row of the key you press.",
         15: "Rings spread from each key you press.", 16: "A stream of light runs through the rows.",
         17: "Bars rise and fall from the bottom.", 18: "Slanted bands cross the keys.", 19: "Lights cross the rows in opposite directions."}


def hue(h, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1, .9, 1)
    return r * v, g * v, b * v


def _typed(t, every=.42, life=1.6):
    """Pretend key presses: [(key index, age in seconds)], the same for the same t."""
    n, out = int(t / every), []
    for i in range(max(0, n - int(life / every)), n + 1):
        out.append((ORDER[random.Random(i * 7919).randrange(len(ORDER))], t - i * every))
    return out


def level(e, k, t, way, presses):
    """-> (brightness 0..1, place in the rainbow) of one key."""
    x, y = MID[k]
    along = x / W
    if e == 1:
        return 1, along
    if e == 2:
        return max((1 - a / .9 for p, a in presses if p == k and a < .9), default=0), along
    if e == 3:
        return min((a / .9 for p, a in presses if p == k and a < .9), default=1), along
    if e == 4:
        v = math.sin(TAU * (t * .45 + (k * .6180339) % 1))
        return max(0, v) ** 3, k * .37 % 1
    if e == 5:
        fall = (t * .55 + (int(x / 37) * .6180339) % 1 - y / H * .7) % 1
        return max(0, 1 - fall * 3.2), int(x / 37) * .13
    if e == 6:
        return 1, along * .6 + y / H * .25 - t * .16
    if e == 7:
        return .5 - .5 * math.cos(TAU * t * .32), along + (t * .32 // 1) * .17
    if e == 8:
        return 1, t * .12
    if e == 9:
        d = math.hypot(x - CX, y - CY) / W
        return .15 + .85 * max(0, math.cos(TAU * (d * 2.2 - t * .6))) ** 2, d * 1.6 - t * .2
    if e == 11:
        return .12 + .88 * max(0, math.cos(TAU * (along - way * t * .4))) ** 2, along - way * t * .2
    if e == 10:
        return .12 + .88 * max(0, math.cos(TAU * (y / H * .8 - way * t * .5))) ** 2, y / H - way * t * .25
    if e == 12:
        a = math.atan2((y - CY) * 2.4, x - CX) / TAU
        return .12 + .88 * max(0, math.cos(TAU * (a - way * t * .35))) ** 2, a - way * t * .2
    if e in (13, 15):
        best, tone = 0, 0
        for p, age in presses:
            px, py = MID[p]
            d, r = math.hypot(x - px, y - py), age * (300 if e == 13 else 210)
            v = (1 - abs(d - r) / 34 if e == 15 else 1 - max(0, d - r) / 26 if d <= r + 26 else 0) * (1 - age / 1.25)
            if v > best:
                best, tone = v, p * .137
        return best, tone
    if e == 14:
        best, tone = 0, 0
        for p, age in presses:
            px, py = MID[p]
            v = (1 - abs(abs(x - px) - age * 420) / 46) * (1 - age / 1.5) if abs(y - py) < 20 else 0
            if v > best:
                best, tone = v, p * .137
        return best, tone
    if e == 16:
        row = round(y / 37)
        at = (along if row % 2 == 0 else 1 - along) + row
        return .1 + .9 * max(0, 1 - ((way * t * .9 - at) % 3) * 1.1), at / 6 - t * .1
    if e == 17:
        top = .55 + .42 * math.sin(TAU * (t * .5 + int(x / 37) * .173)) * math.cos(TAU * (t * .21 + int(x / 37) * .31))
        return (1 if 1 - y / H < top else .06), along
    if e == 18:
        at = (x + y * 1.2) / W
        return .12 + .88 * max(0, math.cos(TAU * (at * 1.6 - way * t * .5))) ** 2, at - way * t * .2
    if e == 19:
        at = (t * .55 * way * (1 if round(y / 37) % 2 == 0 else -1)) % 1
        return max(0, 1 - abs(along - at) * 5), along
    return 0, 0


def picture(light, t):
    """{key index: rgb} of a core.Lighting at a time in seconds."""
    e = light.effect
    if not e or e not in ABOUT:
        return {}
    t *= .35 + light.speed * .27
    way = -1 if light.direction else 1
    presses = _typed(t) if e in (2, 3, 13, 14, 15) else ()
    colourful, top = light.rainbow or e in (6, 8), light.brightness / 5
    out = {}
    for k in ORDER:
        v, h = level(e, k, t, way, presses)
        v = max(0, min(1, v)) * top
        c = hue(h, v * 255) if colourful else (light.rgb[0] * v, light.rgb[1] * v, light.rgb[2] * v)
        out[k] = (int(c[0]), int(c[1]), int(c[2]))
    return out


MOVING = set(range(2, 20))
