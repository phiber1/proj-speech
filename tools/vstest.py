#!/usr/bin/env python3
"""vstest.py: the playback test's timeline (tools/mktest.py) through the
model's TV path, against what VMC10 played (headless audio: raw s16le,
44.1 kHz): the best alignment (to the sample, then to a cycle), and how far
apart they are.  Writes the
emulator's audio and the model's analog rendering as WAVs.

  python3 tools/vstest.py build/test.tl build/vm.raw OUTDIR

Public domain (Unlicense)."""
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m                                   # noqa: E402


def main():
    tl, raw, d = sys.argv[1:4]
    ev = [(int(a), int(b)) for a, b in (ln.split() for ln in open(tl))]
    total = ev[-1][0] + int(0.1 * m.CLOCK)     # (and the TV's tail after the last bit: 100 ms)
    mod = m.tv(m.averaged(ev), total, 4)
    b = open(raw, "rb").read()
    vm = [v / 12000 for v in struct.unpack("<%dh" % (len(b) // 2), b)]
    # (the emulator's audio starts some time before the loop: find the lag)
    seg = mod[2000:2000 + 20000]
    best = None
    for lag in range(0, min(len(vm) - len(seg) - 2000, 44100)):
        w = vm[lag + 2000:lag + 2000 + len(seg)]
        c = sum(a * b for a, b in zip(seg[::8], w[::8]))
        if best is None or c > best[0]:
            best = (c, lag)
    lag = best[1]
    # (and the rest of a sample: the model's bits later by 0-40 cycles, a sample before;
    # a sample is 20 cycles, and half of one apart costs speech about 15 dB)
    if lag > 0:
        n = min(len(mod), 2 * 44100, len(vm) - lag + 1)

        def misfit(off):
            mo = m.tv(m.averaged([(t + off, v) for t, v in ev]), total + off, 4)[:n]
            w = vm[lag - 1:lag - 1 + n]
            g = sum(x * y for x, y in zip(mo, w)) / sum(y * y for y in w)
            return sum((x - g * y) ** 2 for x, y in zip(mo, w))
        off = min(range(0, 41, 2), key=misfit)
        off = min((o for o in (off - 1, off, off + 1) if o >= 0), key=misfit)
        lag -= 1
        mod = m.tv(m.averaged([(t + off, v) for t, v in ev]), total + off, 4)
    a = mod[:len(vm) - lag]
    v = vm[lag:lag + len(a)]
    g = sum(x * y for x, y in zip(a, v)) / sum(y * y for y in v)
    err = sum((x - g * y) ** 2 for x, y in zip(a, v))
    sig = sum(x * x for x in a)
    print(f"lag {lag} samples ({lag / 44100:.3f} s) and {off if best[1] > 0 else 0} cycles, gain {g:.3f}: model vs VMC10 differ by "
          f"{10 * math.log10(err / sig):.1f} dB")
    m.wav(os.path.join(d, "vmc10.wav"), vm[lag:], 12000)
    analog = m.tv(m.averaged(ev), total, 20)
    m.wav(os.path.join(d, "model_analog.wav"), analog, 12000)
    ip24 = tl.replace(".tl", "_ideal24.f32")   # (or at 24 kHz: a phrase's, with its hiss)
    if os.path.exists(ip24):
        b = open(ip24, "rb").read()
        x = list(struct.unpack("<%df" % (len(b) // 4), b))
        up = m.upsample(x, 4)                   # (96 kHz)

        def held96(step, nbins):
            for k in range(nbins):
                yield up[min(len(up) - 1, int(k * step / (m.CLOCK / 96000)))] * 0.55
        m.wav(os.path.join(d, "ideal.wav"), m.tv(held96, len(x) * m.CLOCK / 24000, 20), 12000 / 0.55 * 0.9)
    ip = tl.replace(".tl", "_ideal.f32")       # (the voice with no bits: mktest's, if there)
    if os.path.exists(ip) and not os.path.exists(ip24):
        b = open(ip, "rb").read()
        x = list(struct.unpack("<%df" % (len(b) // 4), b))
        up = m.upsample(x, 18)
        m.wav(os.path.join(d, "ideal.wav"), m.tv(m.held_float(up, 18), len(x) * m.CPS, 20), 12000 / 0.55 * 0.9)


if __name__ == "__main__":
    main()
