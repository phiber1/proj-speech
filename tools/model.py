#!/usr/bin/env python3
"""model.py: the speech engine's first model, all in Python: vowels made
offline, played the way the MC-10 could play them, and heard the way a
TV would play them back.

  python3 tools/model.py OUTDIR

The voice: a glottal pulse (Rosenberg) through three formant resonators
(a Klatt cascade) at 6 kHz, the vowels' formants from Peterson & Barney's
men's averages.  The MC-10 plays one PITCH PERIOD's samples from a table
(the steady vowel's period, cut short for a higher pitch, padded with
silence for a lower), so its inner loop is table reads.  How a sample
becomes the speaker's one bit is what this model compares:

  ideal   the 6 kHz samples themselves (what a DAC would give)
  pwm     one pulse a sample: high for a share of its 149 cycles
  sd4     a first-order sigma-delta, four bits a sample (every ~37 cycles)
  sd2     the same, two bits a sample

each through VMC10's model of the TV's sound path (the coupling, the 75 us
de-emphasis, the 15 kHz channel).  Writes OUTDIR/<method>.wav (44.1 kHz).

Public domain (Unlicense)."""
import math
import os
import struct
import sys

CLOCK = 894886.25
FS = 6000                       # the samples' rate
CPS = CLOCK / FS                # cycles a sample (~149)
OUT = 44100
LEVELS = 16                     # a sample's levels (4 bits)

# Peterson & Barney (1952), men: F1, F2, F3 (Hz)
VOWELS = {"IY": (270, 2290, 3010), "IH": (390, 1990, 2550), "EH": (530, 1840, 2480),
          "AE": (660, 1720, 2410), "AA": (730, 1090, 2440), "AO": (570, 840, 2410),
          "UH": (440, 1020, 2240), "UW": (300, 870, 2240), "AH": (640, 1190, 2390),
          "ER": (490, 1350, 1690)}
BW = (60, 90, 150)              # the formants' bandwidths (Hz)


def resonator(f, bw):
    """a Klatt resonator's coefficients (A, B, C): y = A x + B y1 + C y2"""
    c = -math.exp(-2 * math.pi * bw / FS)
    b = 2 * math.exp(-math.pi * bw / FS) * math.cos(2 * math.pi * f / FS)
    return 1 - b - c, b, c


def glottal(n, oq=0.6):
    """one period (n samples) of a Rosenberg glottal flow's derivative"""
    no = int(n * oq)
    t1 = int(no * 0.7)
    flow = [0.0] * n
    for i in range(no):
        flow[i] = 0.5 * (1 - math.cos(math.pi * i / t1)) if i < t1 else math.cos(math.pi / 2 * (i - t1) / (no - t1))
    return [flow[i] - flow[i - 1] for i in range(n)]


def period(vowel, n=60, emph=True):
    """the steady vowel's one period at n samples (6000/n Hz), starting at
    the glottal closure; pre-emphasized against the TV's de-emphasis"""
    src = glottal(n)
    res = [resonator(f, b) for f, b in zip(VOWELS[vowel], BW) if f < FS / 2]
    state = [[0.0, 0.0] for _ in res]
    out = []
    for k in range(n * 40):                 # (till it's steady: the last period kept)
        x = src[k % n]
        for (a, b, c), s in zip(res, state):
            y = a * x + b * s[0] + c * s[1]
            s[1], s[0] = s[0], y
            x = y
        out.append(x)
    p = out[-n:]
    if emph:                                # (the 75 us de-emphasis undone: +1 pole's worth)
        a = math.exp(-2 * math.pi * 2122 / FS)
        q, prev = [], p[-1]
        for v in p:
            q.append((v - a * prev) / (1 - a))
            prev = v
        p = q
    # the period starts where the excitation does: rotate to the biggest swing
    m = max(range(n), key=lambda i: abs(p[i] - p[i - 1]))
    p = p[m:] + p[:m]
    peak = max(abs(v) for v in p)
    return [v / peak for v in p]


def utterance():
    """the demo: each vowel 0.45 s, its pitch falling 130 -> 95 Hz, as
    6 kHz samples in -1..1 (each period cut or padded from a 60-sample one)"""
    order = ["IY", "IH", "EH", "AE", "AA", "AO", "UH", "UW", "AH", "ER"]
    out = []
    for v in order:
        base = period(v)
        t = 0
        while t < 0.45 * FS:
            f0 = 130 - 35 * t / (0.45 * FS)
            n = int(FS / f0)
            out += (base + [0.0] * n)[:n] if n > len(base) else base[:n]
            t += n
        out += [0.0] * int(0.08 * FS)
    return out


def quant(x):
    """a sample to its level 0..LEVELS-1"""
    return max(0, min(LEVELS - 1, int(round((x * 0.95 + 1) / 2 * (LEVELS - 1)))))


def edges_pwm(samples):
    """one pulse a sample: (cycle, level) changes"""
    ev = []
    for i, s in enumerate(samples):
        t0 = i * CPS
        hi = quant(s) / (LEVELS - 1) * CPS
        ev += [(t0, 1), (t0 + hi, 0)]
    return ev


def edges_sd(samples, k):
    """a first-order sigma-delta, k bits a sample"""
    ev, acc = [], 0
    for i, s in enumerate(samples):
        v = quant(s)
        for j in range(k):
            acc += v
            bit = acc >= LEVELS - 1
            if bit:
                acc -= LEVELS - 1
            ev.append((i * CPS + j * CPS / k, 1 if bit else 0))
    return ev


def tv(levels_at, total):
    """the speaker's level (a function of the cycle) through VMC10's TV path,
    at 44.1 kHz: averaged over each quarter sample, then filtered"""
    fs = OUT * 4
    K = math.tan(math.pi * 15000 / fs)
    co = []
    for q in range(2):
        Q = 1 / (2 * math.cos(math.pi * (2 * q + 1) / 8))
        n = 1 / (1 + K / Q + K * K)
        co.append((K * K * n, 2 * K * K * n, K * K * n, 2 * (K * K - 1) * n, (1 - K / Q + K * K) * n))
    hpa = math.exp(-2 * math.pi * 106 / fs)
    dea = 1 - math.exp(-2 * math.pi * 2122 / fs)
    z = [0.0] * 7
    out = []
    step = CLOCK / fs
    for k, s in enumerate(levels_at(step, int(total / step))):
        hp = s - z[0] + hpa * z[1]
        z[0], z[1] = s, hp
        z[2] += dea * (hp - z[2])
        u = z[2]
        for q in range(2):
            b0, b1, b2, a1, a2 = co[q]
            y = b0 * u + z[3 + 2 * q]
            z[3 + 2 * q] = b1 * u - a1 * y + z[4 + 2 * q]
            z[4 + 2 * q] = b2 * u - a2 * y
            u = y
        if k % 4 == 3:
            out.append(u)
    return out


def averaged(edges):
    """bins of `step` cycles: the speaker's mean level (+1/-1) in each"""
    def gen(step, nbins):
        i, level = 0, -1.0
        for b in range(nbins):
            t0, t1 = b * step, (b + 1) * step
            acc, t = 0.0, t0
            while i < len(edges) and edges[i][0] < t1:
                acc += level * (edges[i][0] - t)
                t = edges[i][0]
                level = 1.0 if edges[i][1] else -1.0
                i += 1
            acc += level * (t1 - t)
            yield acc / step
    return gen


def held(samples):
    """the ideal: each sample's quantized level held (a DAC)"""
    def gen(step, nbins):
        for b in range(nbins):
            i = min(len(samples) - 1, int(b * step / CPS))
            yield quant(samples[i]) / (LEVELS - 1) * 2 - 1
    return gen


def wav(path, x, gain):
    with open(path, "wb") as f:
        data = b"".join(struct.pack("<h", max(-32767, min(32767, int(v * gain)))) for v in x)
        f.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " +
                struct.pack("<IHHIIHH", 16, 1, 1, OUT, OUT * 2, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(d, exist_ok=True)
    s = utterance()
    total = len(s) * CPS
    for name, gen in (("ideal", held(s)), ("pwm", averaged(edges_pwm(s))),
                      ("sd4", averaged(edges_sd(s, 4))), ("sd2", averaged(edges_sd(s, 2)))):
        x = tv(gen, total)
        wav(os.path.join(d, name + ".wav"), x, 12000)
        print(name, f"{len(x) / OUT:.1f} s")


if __name__ == "__main__":
    main()
