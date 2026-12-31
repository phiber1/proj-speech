#!/usr/bin/env python3
"""bridges.py: the ends of a line and its pauses, for any voice in the banked
player (shared by al2card.py and sc01card.py).

  glide(shape, ms, up)   a bridge between the speaker at rest (all 0s) and the
                         idle pattern (the pauses' level): its chunks.  The
                         encoder follows a raised-cosine change of the average
                         level over `ms`, every bit chosen with its error pushed
                         above the TV's band; idle chunks fixed beyond it, so it
                         lands exactly on the idle pattern.  10 ms: a soft low
                         hush (-54.6 dB(A) against the speech), where the AL2's
                         breaths, which hid the jump, were heard as "SHK" (-20).
                         Longer glides hiss: at this bit rate any level but the
                         idle pattern's leaves some noise in the band.
  pause(cycles, n)       a pause as few long idle entries (n bytes of the idle
                         chunk; the last started part way in): [(skip)], and the
                         cycles they play.  Each entry ends in the control
                         routine, whose writes leave a tick; a chain of short
                         idle entries ticked ~105 times a second.

Public domain (Unlicense)."""
import math
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import banked                                       # noqa: E402
import model as m                                   # noqa: E402
import mktest as mk                                 # noqa: E402

GLIDE_MS = 10.0
LONG_IDLE = 2000


def glide(shape, ms=GLIDE_MS, up=True):
    rb = sum(mk.ROUT)
    n = int(ms / 1000 * m.CLOCK / rb)
    pre, post = 300, 60                     # (chunks to settle before; idle chunks fixed at the idle end)
    rest, idl = -1.0, banked.idle_level()
    lo, hi = (rest, idl) if up else (idl, rest)
    idle_bits = [(mk.IDLE >> (5 - j)) & 1 for j in range(6)]
    pat = []
    nchunks = pre + n + post
    for k in range(nchunks):
        fixed = k >= pre + n if up else k < pre
        for j, c in enumerate(mk.ROUT):
            pat.append(f"{c}:{idle_bits[j]}" if fixed else str(c))
    total = nchunks * rb
    ns = int(total / m.CLOCK * m.FS) + 8
    x = []
    for i in range(ns):
        c = i * m.CLOCK / m.FS / rb         # (in chunks)
        if c < pre:
            v = lo
        elif c < pre + n:
            v = lo + (hi - lo) * (0.5 - 0.5 * math.cos(math.pi * (c - pre) / n))
        else:
            v = hi
        x.append(v / mk.SCALE)              # (the speaker's level, in the encoder's input units)
    gm, glp, gnbq, gde = os.environ.get("SC01_GLIDE", f"{mk.SEARCH} 15000 2 2122").split()
    out = subprocess.run([shape, ",".join(pat), gm, "48", str(mk.SCALE), glp, gnbq, "-", "0", gde, "0"],
                         input=struct.pack("<%df" % len(x), *x), capture_output=True, check=True,
                         env=dict(os.environ, SHAPE_FS=str(m.FS))).stdout
    bits = [b - 48 for b in out]
    ch = [sum(bits[6 * k + j] << (5 - j) for j in range(6)) for k in range(nchunks)]
    return ch[pre:pre + n] if up else ch[pre:pre + n + post // 2]


def pause(cycles, n=LONG_IDLE):
    """a pause of `cycles` as long idle entries: ([skips], the cycles they play)"""
    rb = sum(mk.ROUT)
    full = n * rb + mk.CTL
    skips, done = [], 0.0
    while cycles - done >= full:
        skips.append(0)
        done += full
    k = round((cycles - done - mk.CTL) / rb)
    if k >= 1:
        skips.append(n - k)
        done += k * rb + mk.CTL
    return skips, done
