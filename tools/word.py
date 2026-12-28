#!/usr/bin/env python3
"""word.py: the first word, "HELLO" (HH EH L OW), for the MC-10: a codebook
of stored sounds (voiced periods at the formants and loudness each pitch
period needs, the breath of the HH as one noise segment, silence) and a
play list, played by the page-dispatch loop (tools/mktest.py's).

  python3 tools/word.py SHAPE build/word.asm build/word.tl

Writes the program, its timeline, and the ideal (the same codebook, the
same cuts, no bits: build/word_ideal.f32) for tools/vstest.py.

Public domain (Unlicense)."""
import cmath
import math
import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m                                   # noqa: E402
import mktest as mk                                 # noqa: E402

# the word: each part (formants at its start, at its end; loudness; seconds)
EH = (530, 1840, 2480)
L_ = (360, 1050, 2700)
OW0, OW1 = (540, 1050, 2350), (420, 880, 2300)
# (and the steps a glide is stored in: its periods share them)
VOICED = [(EH, EH, 1.0, 0.12, 1),       # EH
          (EH, L_, 1.0, 0.05, 3),       # into the L
          (L_, L_, 0.6, 0.06, 1),       # L
          (L_, OW0, 0.8, 0.05, 3),      # out of it
          (OW0, OW1, 1.0, 0.22, 4)]     # OW, gliding
F_START, F_END = 132, 108                # the pitch, falling through the word (Hz)
ONSET = [0.45, 0.75]                    # the first periods' loudness (the rest as their part's)
FADE = [0.75, 0.5, 0.3]                 # the last periods'
HH_S = 0.07                             # the breath's seconds
HH_BW = (200, 250, 300)                 # its formants' bandwidths (the EH's, wider)
HH_AMP = 0.3                            # its peak, against the vowel's
GRID = 0.035                            # formants this near (a fraction) share a stored period
SIL = 2                                 # silence's segments before and after
HH_FADE = 0.02                          # the breath's fade in (the speaker's mean rises with it)
END_BRIDGE = 0.008                      # the bridge to rest at the end: the last 8 ms, the voice and the mean falling together
END_N = 2                               # the last periods, played as one segment (the bridge to rest in it)

BASES, NOISE = {}, {}


def lerp(a, b, u):
    return tuple(x + (y - x) * u for x, y in zip(a, b))


def key_of(fm, amp):
    """a codebook entry's name: the formants on a log grid, the loudness"""
    return "V" + "_".join(str(round(math.log(f) / math.log(1 + GRID))) for f in fm) + f"_{round(amp * 20)}"


def formants_of(key):
    p = key[1:].split("_")
    return tuple(round((1 + GRID) ** int(x)) for x in p[:3]), int(p[3]) / 20


def voiced_plan():
    """each pitch period of the voiced part: its codebook entry and the bytes
    skipped for its pitch"""
    total = sum(v[3] for v in VOICED)
    rb = sum(mk.ROUT)
    out, t = [], 0.0
    while t < total:
        f0 = F_START + (F_END - F_START) * t / total
        nb = round((m.CLOCK / f0 - mk.CTL) / rb)
        acc = 0.0
        for a, b, amp, d, st in VOICED:
            if t < acc + d:
                u = (t - acc) / d
                fm = lerp(a, b, (math.floor(u * st) + 0.5) / st if st > 1 else 0.0)
                break
            acc += d
        out.append([fm, amp, mk.NBYTES - nb])
        t += (nb * rb + mk.CTL) / m.CLOCK
    for i, g in enumerate(ONSET):
        out[i][1] *= g
    for i, g in enumerate(FADE):
        out[-len(FADE) + i][1] *= g
    return [(key_of(fm, amp), sk) for fm, amp, sk in out]


def breath():
    """the HH: noise through the EH's formants (wider), faded in and into
    the vowel, pre-emphasized against the TV's de-emphasis as the periods"""
    rnd = random.Random(1)
    n = int(HH_S * m.FS)
    x = [rnd.uniform(-1, 1) for _ in range(n)]
    for f, bw in zip(EH, HH_BW):
        a, b, c = m.resonator(f, bw)
        y1 = y2 = 0.0
        for i in range(n):
            y = a * x[i] + b * y1 + c * y2
            y2, y1 = y1, y
            x[i] = y
    ae = math.exp(-2 * math.pi * 2122 / m.FS)
    prev, y = 0.0, []
    for v in x:
        y.append((v - ae * prev) / (1 - ae))
        prev = v
    peak = max(abs(v) for v in y)
    fade_in, fade_out = int(0.02 * m.FS), int(0.01 * m.FS)
    for i in range(n):
        g = min(1.0, i / fade_in, (n - 1 - i) / fade_out)
        y[i] = y[i] / peak * HH_AMP * g
    return y


def harmonics(base):
    nb = len(base)
    return [sum(x * cmath.exp(-2j * math.pi * q * i / nb) for i, x in enumerate(base)) / nb for q in range(1, nb // 2)]


def voice_samples(entries, nbytes):
    """the voice of these periods (codebook entries, cut for their pitch) at
    6 kHz, as one stretch nbytes long (the control routine's time between
    them now data)"""
    P, rb = mk.period_cycles(), sum(mk.ROUT)
    spans, t = [], 0
    for k, sk in entries:
        ln = (mk.NBYTES - sk) * rb + mk.CTL
        spans.append((t, t + ln, harmonics(BASES[k]), sk * rb))
        t += ln
    out, j = [], 0
    for i in range(int((nbytes * rb + mk.CTL) / m.CPS)):
        tc = i * m.CPS
        while j < len(spans) - 1 and spans[j][1] <= tc:
            j += 1
        t0, t1, hm, tau = spans[j]
        tt = tc - t0 + tau
        out.append(sum(2 * (Z * cmath.exp(2j * math.pi * q * tt / P)).real for q, Z in enumerate(hm, 1)) if tc < t1 else 0.0)
    return out


def ideal(periods, play, path):
    P, rb = mk.period_cycles(), sum(mk.ROUT)
    harm = {}
    for k, base in BASES.items():
        nb = len(base)
        harm[k] = [sum(x * cmath.exp(-2j * math.pi * q * i / nb) for i, x in enumerate(base)) / nb
                   for q in range(1, nb // 2)]
    spans, t = [], 0
    for n, sk in play:
        ln = (len(periods[n]) - sk) * rb + mk.CTL
        spans.append((t, t + ln, n, sk * rb))
        t += ln
    out, j = [], 0
    for i in range(int(t / m.CPS)):
        tc = i * m.CPS
        while spans[j][1] <= tc:
            j += 1
        t0, _, n, tau = spans[j]
        tt = tc - t0 + tau
        if n in harm:
            out.append(sum(2 * (Z * cmath.exp(2j * math.pi * q * tt / P)).real for q, Z in enumerate(harm[n], 1)))
        elif n in NOISE:
            k = int(tt / m.CPS)
            out.append(NOISE[n][k] if k < len(NOISE[n]) else 0.0)
        else:
            out.append(0.0)
    open(path, "wb").write(struct.pack("<%df" % len(out), *out))


def main():
    shape, asm, tl = sys.argv[1:4]
    plan = voiced_plan()
    periods = {}
    hh = breath()
    nbh = int(len(hh) * m.CPS / sum(mk.ROUT))
    NOISE["HH"] = hh
    for k in dict.fromkeys(k for k, _ in plan):
        fm, amp = formants_of(k)
        bits = mk.steady_bits(shape, fm, amp, key=k)[0]
        BASES[k] = mk.BASES[k]
        periods[k] = mk.chunks(bits)
    periods["--"] = mk.chunks(mk.steady_bits(shape, None)[0])
    # the speaker from rest (off, -1) to the middle and back as MCPHREAK's
    # bridges did: its mean and the sound's loudness move TOGETHER (the
    # target rest + e x (1 + sound), e the envelope), so the mean never
    # moves bare (a bare ramp's own 1-bit noise is a "shick", a "zip"):
    # in with the breath's fade in, out with the last periods' fade
    def env(i, n, rise):
        return 0.5 - 0.5 * math.cos(math.pi * min(1.0, i / rise))

    rise = int(HH_FADE * m.FS)
    e_in = [env(i, len(hh), rise) for i in range(len(hh))]
    periods["HH"] = mk.chunks(mk.segment_bits(shape, [(e - 1) + mk.SCALE * v for v, e in zip(hh, e_in)], nbh, exact=True))
    tail = plan[-END_N:]
    nbe = sum(mk.NBYTES - sk for _, sk in tail) + (len(tail) - 1) * mk.CTL // sum(mk.ROUT)
    voice = voice_samples(tail, nbe)
    n, br = len(voice), int(END_BRIDGE * m.FS)
    e_out = [0.5 + 0.5 * math.cos(math.pi * min(1.0, max(0.0, (i - (n - br)) / br))) for i in range(n)]
    v_out = [v * e for v, e in zip(voice, e_out)]
    NOISE["END"] = v_out
    periods["END"] = mk.chunks(mk.segment_bits(shape, [(e - 1) + mk.SCALE * v for v, e in zip(v_out, e_out)], nbe, exact=True,
                                               final=True))
    play = [("HH", 0)] + plan[:-END_N] + [("END", 0)]
    mk.program(periods, play, asm, tl, final="END")
    ideal(periods, play, tl.replace(".tl", "_ideal.f32"))
    used = sum(len(v) + 1 for v in periods.values())
    print(f"HELLO: {len(plan)} voiced periods from {len(periods) - 3} stored, the breath {nbh} bytes; "
          f"{used} bytes of sound, the play list {2 * len(play)} bytes")


if __name__ == "__main__":
    main()
