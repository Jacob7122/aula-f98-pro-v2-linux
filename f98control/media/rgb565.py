from __future__ import annotations

import numpy as np

_BAYER = np.array([[0]])
for _ in range(3):
    _BAYER = np.block([[4 * _BAYER, 4 * _BAYER + 2], [4 * _BAYER + 3, 4 * _BAYER + 1]])
# Rounding offsets spread over 0..254, so pure black and pure white never get speckled.
_THRESHOLD = ((_BAYER * 2 + 1) * 255 // 128).astype(np.uint16)


def _expand(value: np.ndarray, bits: int) -> np.ndarray:
    return (value << (8 - bits) | value >> (2 * bits - 8)).astype(np.uint8)


def encode_rgb565(frame: np.ndarray, big_endian: bool) -> bytes:
    """Pack one HxWx3 uint8 frame, or a stack of them, row by row from the top left."""
    wide = np.asarray(frame, np.uint8).astype(np.uint16)
    r, g, b = (wide[..., 0] * 31 + 127) // 255, (wide[..., 1] * 63 + 127) // 255, (wide[..., 2] * 31 + 127) // 255
    return (r << 11 | g << 5 | b).astype(">u2" if big_endian else "<u2").tobytes()


def decode_rgb565(data: bytes, width: int, height: int, big_endian: bool) -> np.ndarray:
    """The HxWx3 picture the screen shows for this data. Encoding it again gives the same bytes."""
    v = np.frombuffer(data, ">u2" if big_endian else "<u2").astype(np.uint16).reshape(height, width)
    return np.stack([_expand(v >> 11, 5), _expand(v >> 5 & 63, 6), _expand(v & 31, 5)], axis=-1)


def dither_rgb565(frame: np.ndarray) -> np.ndarray:
    """Ordered dithering: the pattern stays put between frames, so animations do not shimmer."""
    h, w = frame.shape[:2]
    t = np.tile(_THRESHOLD, (h // 8 + 1, w // 8 + 1))[:h, :w]
    wide = frame.astype(np.uint16)
    return np.stack([_expand((wide[..., c] * ((1 << bits) - 1) + t) // 255, bits)
                     for c, bits in enumerate((5, 6, 5))], axis=-1)
