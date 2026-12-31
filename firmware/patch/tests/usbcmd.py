# SPDX-License-Identifier: GPL-2.0-or-later
"""Stored USB commands as F98 Control sends them, on the emulated keyboard."""
def _get(b):
    b.lib.usb_request(bytes([0xA1, 1, 0, 3, 3, 0, 64, 0]), None)
def _wait(b, ms=300):
    for _ in range(int(ms / 2)):
        b.run(2)
def cmd(b, op, n=0, ms=60):
    b.feature([4, op, 0, 0, 0, 0, 0, 0, n & 255, n >> 8]); b.run(ms)
    _get(b); b.run(10)
    import ctypes as C
    return bytes((C.c_uint8 * 64).in_dll(b.lib, "rq_reply"))
def store(b, op, data, f0=True, ms=60):
    cmd(b, 0x18)
    r = cmd(b, op, len(data) // 64, ms)
    assert r[3] == 1, r.hex()
    for i in range(0, len(data), 64):
        b.feature(data[i:i + 64]); b.run(20)
        _get(b); b.run(10)
    r = cmd(b, 2)
    if f0:
        cmd(b, 0xF0)
    return r
def light(effect, rgb=(0, 0, 0), rainbow=0, bright=5, speed=3, way=0):
    p = bytearray(64)
    if effect:
        p[:12] = bytes((effect, *rgb, 0, 0, 0, 0, rainbow, bright, speed, way))
    p[14:16] = b"\xaa\x55"
    return bytes(p)
def options(b, sleep=2):
    """The settings packet with everything but sleep as stored now"""
    p = bytearray(b.peek(0x9000, 64)); p[1] = 1; p[6] = sleep; p[62:] = b"\xaa\x55"
    return bytes(p)
def state(b):
    g = lambda a, n=1: b.peek(a, n).hex()
    return dict(mode=g(0x20000154), eff=g(0x20000156), step=g(0x20000155), palette=g(0x2000016a), bright=g(0x20000165, 2), speed=g(0x20000167, 2),
                way=g(0x20000169), rec=g(0x20001438, 11), sleep=g(0x200000F6), timer=g(0x2000010C, 4))
