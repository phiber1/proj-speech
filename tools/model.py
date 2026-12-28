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


def period(vowel, n=60, emph=True, opening=None):
    """the steady vowel's one period at n samples (6000/n Hz), starting at
    the glottal closure; pre-emphasized against the TV's de-emphasis.
    opening: the glottal pulse's open phase in samples (default 60% of the
    period; a voice's pulse doesn't stretch with a long period: a stored
    period meant for higher pitches too keeps a short one)"""
    src = glottal(n, opening / n if opening else 0.6)
    fm = VOWELS[vowel] if isinstance(vowel, str) else vowel     # (a name, or the formants themselves)
    res = [resonator(f, b) for f, b in zip(fm, BW) if f < FS / 2]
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


def tv(levels_at, total, over=4):
    """the speaker's level (a function of the cycle) through VMC10's TV path,
    at 44.1 kHz: averaged over each 1/over of a sample, then filtered (over=4:
    VMC10's; higher: closer to the analog TV, less folded back)"""
    fs = OUT * over
    K = math.tan(math.pi * 15000 / fs)
    co = []
    for q in range(2):
        Q = 1 / (2 * math.cos(math.pi * (2 * q + 1) / 8))
        n = 1 / (1 + K / Q + K * K)
        co.append((K * K * n, 2 * K * K * n, K * K * n, 2 * (K * K - 1) * n, (1 - K / Q + K * K) * n))
    # (over > 4: then an 8th-order 18 kHz low-pass before the 44.1 kHz
    # output, so what's left of the bit stream above hearing (an analog TV
    # passes it as ultrasound) doesn't fold back into the WAV)
    K2 = math.tan(math.pi * 18000 / fs)
    aa = []
    for q in range(4 if over > 4 else 0):
        Q = 1 / (2 * math.cos(math.pi * (2 * q + 1) / 16))
        n = 1 / (1 + K2 / Q + K2 * K2)
        aa.append([K2 * K2 * n, 2 * K2 * K2 * n, K2 * K2 * n, 2 * (K2 * K2 - 1) * n, (1 - K2 / Q + K2 * K2) * n, 0.0, 0.0])
    hpa = math.exp(-2 * math.pi * 106 / fs)
    dea = 1 - math.exp(-2 * math.pi * 2122 / fs)
    z = [0.0] * 7
    out = []
    step = CLOCK / fs
    for k, s in enumerate(levels_at(step, int(total / step))):
        if k == 0:
            z[0] = s                        # (the speaker at its first level for long before: no step)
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
        for c in aa:
            y = c[0] * u + c[5]
            c[5] = c[1] * u - c[3] * y + c[6]
            c[6] = c[2] * u - c[4] * y
            u = y
        if k % over == over - 1:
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


def upsample(samples, k, taps=16):
    """the 6 kHz samples at k times the rate: windowed-sinc interpolation
    (offline: no images of the voice at 6 kHz and up, as a held DAC has)"""
    out = []
    n = len(samples)
    for i in range(n * k):
        t = i / k
        c = int(t)
        acc = 0.0
        for j in range(c - taps + 1, c + taps + 1):
            if 0 <= j < n:
                x = t - j
                w = 0.5 + 0.5 * math.cos(math.pi * x / taps)
                acc += samples[j] * (1.0 if x == 0 else math.sin(math.pi * x) / (math.pi * x)) * w
        out.append(acc)
    return out


def shape(x, order, scale=0.55):
    """an offline sigma-delta: x (-1..1, at the bit rate) to bits, the error
    fed back through (1 - z^-1)^order (the noise pushed up, out of the
    voice's band), its error clamped (stable)"""
    taps = {1: [1], 2: [2, -1], 3: [3, -3, 1]}[order]
    e = [0.0] * len(taps)
    bits = []
    for v in x:
        u = v * scale + sum(t * ei for t, ei in zip(taps, e))
        b = 1 if u >= 0 else 0
        err = u - (1.0 if b else -1.0)
        err = max(-1.5, min(1.5, err))
        e = [err] + e[:-1]
        bits.append(b)
    return bits


def edges_bits(bits, k):
    """a bit stream, k bits a sample, each at its time"""
    return [(i * CPS / k, b) for i, b in enumerate(bits)]


def held_float(x, k):
    """the reference: the voice itself (interpolated, unquantized)"""
    def gen(step, nbins):
        for b in range(nbins):
            i = min(len(x) - 1, int(b * step / (CPS / k)))
            yield x[i] * 0.55
    return gen


def biquads(x, f, kind, fs=OUT):
    """x through a 4th-order Butterworth (two biquads), low- or high-pass"""
    K = math.tan(math.pi * f / fs)
    for q in range(2):
        Q = 1 / (2 * math.cos(math.pi * (2 * q + 1) / 8))
        n = 1 / (1 + K / Q + K * K)
        if kind == "lp":
            b0, b1, b2 = K * K * n, 2 * K * K * n, K * K * n
        else:
            b0, b1, b2 = n, -2 * n, n
        a1, a2 = 2 * (K * K - 1) * n, (1 - K / Q + K * K) * n
        w1 = w2 = 0.0
        y = []
        for v in x:
            o = b0 * v + w1
            w1 = b1 * v - a1 * o + w2
            w2 = b2 * v - a2 * o
            y.append(o)
        x = y
    return x


def band_snr(ref, y, lo=150, hi=3400):
    """the output against the reference in the voice's band (both through
    the same 4th-order band filter, the output's gain matched): SNR, dB"""
    r = biquads(biquads(ref, hi, "lp"), lo, "hp")
    o = biquads(biquads(y, hi, "lp"), lo, "hp")
    g = sum(a * b for a, b in zip(r, o)) / sum(b * b for b in o)
    err = sum((a - g * b) ** 2 for a, b in zip(r, o))
    return 10 * math.log10(sum(a * a for a in r) / err)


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
    x8 = upsample(s, 8)
    ref = tv(held_float(x8, 8), total)
    wav(os.path.join(d, "ref.wav"), ref, 12000 / 0.55)
    runs = [("ideal", held(s)), ("sd4", averaged(edges_sd(s, 4)))]
    for k in (8, 12):
        xk = x8 if k == 8 else upsample(s, k)
        for order in (1, 2, 3):
            for sc in (0.55, 0.35):
                runs.append((f"ns{k}o{order}s{int(sc*100)}", averaged(edges_bits(shape(xk, order, sc), k))))
    for name, gen in runs:
        x = tv(gen, total)
        wav(os.path.join(d, name + ".wav"), x, 12000)
        print(f"{name:7s} band SNR {band_snr(ref, x):5.1f} dB")


if __name__ == "__main__":
    main()
