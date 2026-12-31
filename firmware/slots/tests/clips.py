# SPDX-License-Identifier: GPL-2.0-or-later
"""Test clips drawn in code: N x H x W x 3 arrays of uint8, the same on every run."""
import numpy as np
from PIL import Image, ImageDraw


def _smooth(rng, w, h, cells):
    """Smooth random field from 0 to 1."""
    im = Image.fromarray(rng.random((cells + 1, cells * 2 + 1)).astype(np.float32))
    return np.asarray(im.resize((w, h), Image.Resampling.BICUBIC))


def landscape(w, h, seed=1):
    """A picture with the statistics of a photo: soft light, texture at all scales, grain."""
    rng = np.random.default_rng(seed)
    v = sum(_smooth(rng, w, h, 2 ** o) * 0.6 ** o for o in range(1, 7)) / 1.45
    tint = np.stack([_smooth(rng, w, h, 3) for _ in range(3)], -1)
    ridge = (np.mgrid[0:h, 0:w][0] / h > 0.35 + 0.4 * _smooth(rng, w, h, 4))[..., None]
    a = np.where(ridge, v[..., None] * (0.35 + 0.6 * tint), 0.45 + 0.35 * tint + 0.12 * v[..., None])
    return np.clip(a * 255 + rng.normal(0, 2.0, (h, w, 3)), 0, 255).astype(np.uint8)


def photo(w, h, n=1):
    return np.repeat(landscape(w, h)[None], n, 0)


def pan(w, h, n=20):
    big = Image.fromarray(landscape(w * 2, h * 2))
    out = []
    for i in range(n):
        x, y = w * 0.4 * i / n, h * 0.4 * i / n
        out.append(np.asarray(big.resize((w, h), Image.Resampling.BICUBIC, box=(x, y, x + 1.5 * w, y + 1.5 * h))))
    return np.stack(out)


def video(w, h, n=20):
    """Fixed camera: a ball crosses the picture, and every pixel has camera noise."""
    rng, base, out = np.random.default_rng(2), landscape(w, h, 3), []
    for i in range(n):
        im = Image.fromarray(base)
        x, r = w * i / n, h * 0.2
        ImageDraw.Draw(im).ellipse([x - r, h / 2 - r, x + r, h / 2 + r], fill=(220, 120, 40))
        out.append(np.clip(np.asarray(im) + rng.normal(0, 1.5, (h, w, 3)), 0, 255).astype(np.uint8))
    return np.stack(out)


def cartoon(w, h, n=24):
    out = []
    for i in range(n):
        im = Image.new("RGB", (w * 4, h * 4), (110, 200, 245))
        d, t, s = ImageDraw.Draw(im), i / n * 2 * np.pi, h * 4 / 100
        d.rectangle([0, 72 * s, w * 4, h * 4], fill=(90, 180, 80))
        d.ellipse([10 * s, 8 * s, 30 * s, 28 * s], fill=(255, 225, 90))
        x, y = w * 2 + 40 * s * np.sin(t), 52 * s - 14 * s * abs(np.sin(2 * t))
        d.ellipse([x - 20 * s, y - 20 * s, x + 20 * s, y + 20 * s], fill=(240, 90, 90), outline=(40, 20, 30), width=int(2 * s))
        for e in (-7, 7):
            d.ellipse([x + (e - 4) * s, y - 9 * s, x + (e + 4) * s, y + 1 * s], fill=(255, 255, 255))
            d.ellipse([x + (e - 1.5) * s, y - 6 * s, x + (e + 1.5) * s, y - 2 * s], fill=(20, 20, 20))
        out.append(np.asarray(im.resize((w, h), Image.Resampling.LANCZOS)))
    return np.stack(out)


def pixel_art(w, h, n=24, zoom=3):  # at least 60 rows
    rng = np.random.default_rng(4)
    pal = np.array([[24, 20, 37], [58, 68, 102], [139, 155, 180], [38, 92, 66], [62, 137, 72], [99, 199, 77],
                    [184, 111, 80], [228, 166, 114], [247, 118, 34], [254, 231, 97], [255, 255, 255], [162, 38, 51]])
    sw, sh = -(-w // zoom), -(-h // zoom)
    ground = rng.choice([3, 4, 4, 5], (sh, n * 2))
    stars = rng.random((sh, sw)) > 0.985
    sprite = rng.integers(6, 12, (10, 4))
    sprite = np.concatenate([sprite, sprite[:, ::-1]], 1)
    out = []
    for i in range(n):
        a = np.where(stars, 10, 0)
        a[sh // 2:] = 1
        a[sh * 3 // 4:] = ground[sh * 3 // 4:, (np.arange(sw) + 2 * i) % (2 * n)]
        y = sh * 3 // 4 - 10 - [0, 2, 3, 2][i // 2 % 4]
        a[y:y + 10, sw // 3:sw // 3 + 8] = sprite
        out.append(pal[np.repeat(np.repeat(a, zoom, 0), zoom, 1)[:h, :w]].astype(np.uint8))
    return np.stack(out)


def gif(w, h, n=20):
    """The panned picture as an ordinary GIF stores it: 64 colours, dithered."""
    frames = [Image.fromarray(f) for f in pan(w, h, n)]
    pal = frames[0].quantize(64)
    return np.stack([np.asarray(f.quantize(palette=pal).convert("RGB")) for f in frames])


def noise(w, h, n=6):
    return np.random.default_rng(5).integers(0, 256, (n, h, w, 3), dtype=np.uint8)


ALL = {f.__name__: f for f in (photo, pan, video, cartoon, pixel_art, gif, noise)}
