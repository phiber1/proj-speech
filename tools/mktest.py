#!/usr/bin/env python3
"""mktest.py: the first playback test for the MC-10: the model's ten vowels
from stored pitch periods (one each, at ~100 Hz), each repeated for
0.45 s, silence between, played by the page-dispatch loop.

  python3 tools/mktest.py SHAPE build/test.asm build/test.tl

Writes the program (6803 assembly: the 64 page routines, the control
routine, the periods, the play list) and a timeline (every speaker write's
cycle and level, as the loop makes them: tools/vstest.py renders it).

The loop: a data byte is a page number; the routine for its 6 bits starts
at that page ($6000-$9FFF), writes them 4 cycles apart (A = speaker on,
B = off), fetching the next byte half way (PULB: the stack pointer walks
the data), and jumps there.  Byte $A0 ends a segment: the control routine
($A000) takes the next segment's address from the play list.

Public domain (Unlicense)."""
import cmath
import math
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m                                   # noqa: E402

PAGE0 = 0x60            # the routines' pages: $60-$9F
ESC = 0xA0              # the control routine's page
ESC_END = 0xA1          # the end routine's: a final segment's last byte (the speaker off, back to BASIC)
DATA = [(0x4200, 0x5000), (0x5600, 0x6000), (0xA200, 0xAF00)] + \
       [(0xA000 + 72, 0xA100), (0xA100 + 16, 0xA200)] + \
       [(0x6000 + 256 * v + 27, 0x6100 + 256 * v) for v in range(64)]   # the sounds: these regions (the text screen;
                        # the control and end routines' pages' rests
                        # before, the code, the routines between; BASIC and the BIOS above)
CODE = 0x5000           # the setup, the play list
MODE = 0x00             # the VDG's mode bits (text)
ROUT = [4, 4, 4, 14, 4, 7]  # a routine's bits: cycles from each write to the next
# the control routine: its own bits (written while it works: no long
# pause), each (cycles from the write before it, bit); then the next
# segment's first routine's first write, 7 cycles after its last
# (74 cycles more than a byte's: two idle chunks' time, so that silence
# repeats every 37 cycles throughout; its bits those (of the 256 the code
# allows) whose difference from two idle chunks the TV passes least: the
# buzz at the period's rate that's left, -41 dB under the vowels)
CTL_BITS = [(11, 0), (7, 1), (7, 1), (8, 0), (12, 0), (7, 1), (4, 1), (12, 1), (6, 0)]
CTL = sum(c for c, _ in CTL_BITS)     # (cycles it adds to a period: 74, the last data bit to the next segment's first, less a byte's 7)
NBYTES = 228            # a period's data bytes: 228 x 37 + 74 = 8510 cycles (105.16 Hz: the lowest pitch;
                        # higher ones start later in it, skipping some of the quiet before the pulse);
                        # with its escape, 229: it fits in a routine page's rest (27 bytes the routine's)
IDLE = 0b000110         # silence: this chunk repeated (a tone only at 24.2 kHz and up)
REPS = 45               # each vowel's periods (0.45 s)
GAP = 8                 # silence's segments between vowels (0.08 s)
PRE_MIN = 14            # a vowel's period: the fewest samples its start must lead the glottal pulse
                        # (room to skip: 135 Hz starts 51 bytes, 12.7 samples, in)
PRE_MAX = 40            # ... and the most
OPENING = 33            # the glottal pulse's open phase (samples: 60% of a 110 Hz period)
F_HI, F_LO = 135, 108    # each vowel's pitch, falling from F_HI to F_LO (Hz)
SEARCH = 32             # the encoder's paths kept (M)
DE = 2122               # the encoder's weighting: its de-emphasis corner (0: none, flat)
SHELF = 0               # the encoder's extra weight on error above 3.4 kHz (linear)
SCALE = 0.9             # the voice's level for the encoder (its peak against the bit's full swing)
POLISH = os.environ.get("POLISH", "build/polish")   # the periodic polish ('' : none)
SKIPS = 5               # the polish: the start points it serves at once (0 .. the most skipped)
PMASK = 0               # its perceptual weighting: the envelope's floor, dB under its peak (0: off)
PSHELF = 0              # its extra weight above 3.4 kHz
VARIANTS = 3            # a vowel's periods stored (consecutive encodings, played in turn)
SEAM = 60               # a vowel's period: bits each side of its loop point chosen again (seamless)
FREE = 0              # silence: the last bits before the control routine the search may choose


def period_cycles():
    return NBYTES * sum(ROUT) + CTL


def period_pattern():
    """a period's bits' timing for the encoder: the data's, the last one's
    hold then the control routine's bits (fixed: cycles:bit)"""
    pat = [str(c) for c in ROUT * NBYTES]
    pat[-1] = str(CTL_BITS[0][0])
    pat += [f"{CTL_BITS[i + 1][0] if i + 1 < len(CTL_BITS) else 7}:{b}" for i, (_, b) in enumerate(CTL_BITS)]
    return pat


def resampled(base, nper, nreps=8):
    """the 6 kHz period `base` (n samples) as a periodic signal whose period
    is nper samples (fractional): band-limited (periodic sinc) interpolation"""
    n = len(base)
    out = []
    for i in range(int(nper * nreps)):
        ph = (i % nper) / nper * n
        acc = 0.0
        for j in range(n):
            x = ph - j
            # the periodic sinc (Dirichlet kernel), n even
            s = math.sin(math.pi * x)
            d = n * math.tan(math.pi * x / n)
            acc += base[j] * (1.0 if abs(s) < 1e-12 and abs(d) < 1e-12 else (s / d if abs(d) > 1e-12 else 1.0))
        out.append(acc)
    return out


BASES = {}                      # (each vowel's period as stored: for the ideal rendering)


def steady_bits(shape, vowel, amp=1.0, key=None):
    """the vowel's period (None: silence) as the loop plays it over and
    over: VARIANTS of them, the bits of consecutive repeats once the
    encoder's state has settled (played in turn: the encoder's error
    repeats only every VARIANTS periods, heard as hiss, not as a buzz on
    the vowel), joined end to start (seamless).  Silence: the idle chunk,
    but for the last FREE bits before the control routine's own, left to
    the search (to balance it out); one variant"""
    nper = period_cycles() / m.CPS
    reps = max(8, 3 * VARIANTS + 5)
    base = placed(shape, vowel, amp) if vowel else None
    if vowel:
        BASES[key or vowel] = base
    x = resampled(base, nper, reps) if vowel else [0.0] * int(nper * reps)
    pat = period_pattern()
    raw = struct.pack("<%df" % len(x), *x)
    idle = "".join(str((IDLE >> (5 - j)) & 1) for j in range(6))
    out = subprocess.run([shape, ",".join(pat), str(SEARCH), "48", str(SCALE), "15000", "2", idle, str(FREE), str(DE), str(SHELF)],
                         input=raw, capture_output=True, check=True, env=dict(os.environ, SHAPE_FS=str(m.FS))).stdout
    bits = [b - 48 for b in out]
    per, nd = len(pat), NBYTES * 6
    k = VARIANTS if vowel and not POLISH else 1
    data = sum((bits[r * per:r * per + nd] for r in range(4, 4 + k)), [])
    if vowel and POLISH:
        data = polished(base, data)
    elif vowel:
        x3 = x[:int(nper * 3 * k) + 1]
        data = seamless(shape, pat * k, x3, data)
    return [data[i * nd:(i + 1) * nd] for i in range(k)]


def polished(base, data):
    """the period's bits polished knowing it repeats (tools/polish.c, as
    MCPHREAK's sine loops were), for every pitch it's played at: the loops
    that start 0 .. the most bytes in (SKIPS of them), each against the
    vowel's period cut the same way; each harmonic's error up to 20 kHz,
    weighed as heard, made least over all of them by single flips and
    neighbor swaps; the control routine's bits fixed"""
    pat = period_pattern()
    P = period_cycles()
    nb = len(base)
    X = []                              # (the period's harmonics: one period = P cycles)
    for k in range(1, nb // 2):
        X.append(sum(v * complex(math.cos(2 * math.pi * k * i / nb), -math.sin(2 * math.pi * k * i / nb))
                     for i, v in enumerate(base)) / nb * SCALE)
    lines = [str(len(pat))]
    d = 0
    for e in pat:
        if ":" in e:
            c, bit = e.split(":")
            lines.append(f"{c} 1 {bit}")
        else:
            lines.append(f"{e} 0 {data[d]}")
            d += 1
    most = NBYTES - round((m.CLOCK / F_HI - CTL) / sum(ROUT))
    skips = sorted({round(most * j / (SKIPS - 1)) for j in range(SKIPS)})
    lines.append(str(len(skips)))
    for sk in skips:
        tau = sk * sum(ROUT)
        Pl = P - tau
        M = int(20000 * Pl / m.CLOCK)
        lines.append(f"{sk * 6} {Pl} {M}")
        for mm in range(1, M + 1):
            Om = 2 * math.pi * mm / Pl
            y = 0j
            for k, Xk in enumerate(X, 1):
                for kk, Z in ((k, Xk), (-k, Xk.conjugate())):
                    om = 2 * math.pi * kk / P
                    if abs(om - Om) < 1e-12:
                        y += Z * cmath.exp(1j * om * tau) * Pl
                    else:
                        y += Z * cmath.exp(1j * om * tau) * (cmath.exp(1j * (om - Om) * Pl) - 1) / (1j * (om - Om))
            y /= Pl
            lines.append(f"{y.real:.9g} {y.imag:.9g}")
    r = subprocess.run([POLISH, "20000", str(PSHELF), str(PMASK)], input="\n".join(lines) + "\n", capture_output=True,
                       text=True, check=True)
    sys.stderr.write(r.stderr)
    bits = [int(ch) for ch in r.stdout.strip()]
    return [b for b, e in zip(bits, pat) if ":" not in e]

def placed(shape, vowel, amp=1.0):
    """the vowel's period started where the control routine's own bits do
    least harm: of the starts up to PRE_MAX samples before the glottal
    pulse, the one the encoder gets closest with (its fixed bits on the
    pulse, the loudest and fastest part, would leave an error there every
    period: a buzz on the open vowels)"""
    nper = period_cycles() / m.CPS
    raw = vowel(round(nper)) if callable(vowel) else m.period(vowel, round(nper), opening=OPENING)
    base = [v * amp for v in raw]       # (vowel: a name, formants, or a maker of the period's samples)
    pat = ",".join(period_pattern())
    best = None
    for pre in range(PRE_MIN, PRE_MAX + 1, 2):
        b = base[-pre:] + base[:-pre] if pre else base
        x = resampled(b, nper, 8)
        r = subprocess.run([shape, pat, str(SEARCH), "48", str(SCALE), "15000", "2", "-", "0", str(DE), str(SHELF)],
                           input=struct.pack("<%df" % len(x), *x), capture_output=True, check=True,
                           env=dict(os.environ, SHAPE_REPORT="1", SHAPE_FS=str(m.FS)))
        snr = float(r.stderr.decode().split("error ")[1].split(" dB")[0])
        if best is None or snr > best[0]:
            best = (snr, b)
    return best[1]


def seamless(shape, pat, x3, data, window=None, passes=3):
    """the period's bits made to join themselves: three periods looped, all
    their bits fixed (the data's, the control routine's) but for `window`
    each side of the middle seam (the second period's last data bits, the
    third's first), which the search chooses knowing what's on both sides;
    the period's ends replaced by them; again, till they settle"""
    window = window or SEAM
    raw = struct.pack("<%df" % len(x3), *x3)
    nd = len(data)
    isdata = [":" not in e for e in pat]
    for _ in range(passes):
        full, where = [], []                # (where: each data bit's period and place)
        for rep in range(3):
            d = 0
            for e, dat in zip(pat, isdata):
                if not dat:
                    full.append(e)
                    where.append(None)
                    continue
                free = (rep == 1 and d >= nd - window) or (rep == 2 and d < window)
                full.append(e if free else f"{e}:{data[d]}")
                where.append((rep, d))
                d += 1
        out = subprocess.run([shape, ",".join(full), str(SEARCH), "48", str(SCALE), "15000", "2", "-", "0", str(DE), str(SHELF)], input=raw,
                             capture_output=True, check=True, env=dict(os.environ, SHAPE_FS=str(m.FS))).stdout
        got = {w: v - 48 for w, v in zip(where, out) if w}
        data = ([got[(2, d)] for d in range(window)] + data[window:nd - window] +
                [got[(1, d)] for d in range(nd - window, nd)])
    return data

def segment_bits(shape, x6, nbytes, exact=False, final=False, fs=None):
    """a segment played once (not looped: a noise, say): x6, the target at
    6 kHz from its start, as nbytes of data, the control routine's bits
    after them (fixed).  exact: x6 at the speaker's own scale (-1 off, +1
    on), not SCALE's (a ramp from rest), held at its last value past its end"""
    pat = [str(c) for c in ROUT * nbytes]
    if final:                           # (the end routine after it: the speaker off for good)
        pat[-1] = "7"
        pat += ["600:0"]
    else:
        pat[-1] = str(CTL_BITS[0][0])
        pat += [f"{CTL_BITS[i + 1][0] if i + 1 < len(CTL_BITS) else 7}:{b}" for i, (_, b) in enumerate(CTL_BITS)]
    fs = fs or m.FS
    need = int((nbytes * sum(ROUT) + CTL + 600) / m.CLOCK * fs) + 2
    x = (list(x6) + [x6[-1] if exact else 0.0] * need)[:need]
    out = subprocess.run([shape, ",".join(pat), str(SEARCH), "48", "1" if exact else str(SCALE), "15000", "2", "-", "0", str(DE), str(SHELF)],
                         input=struct.pack("<%df" % len(x), *x), capture_output=True, check=True,
                         env=dict(os.environ, SHAPE_FS=str(fs))).stdout
    return [b - 48 for b in out][:nbytes * 6]


def chunks(bits):
    return [sum(bits[i + j] << (5 - j) for j in range(6)) for i in range(0, len(bits), 6)]


def ideal(play, path):
    """what the play list would sound like with no bits (the vowels' stored
    periods, cut the same way, at 6 kHz): for comparing the playback with
    the voice itself"""
    P, rb = period_cycles(), sum(ROUT)
    harm = {}
    for v, base in BASES.items():
        nb = len(base)
        harm[v] = [sum(x * cmath.exp(-2j * math.pi * k * i / nb) for i, x in enumerate(base)) / nb
                   for k in range(1, nb // 2)]
    spans, t = [], 0
    for n, sk in play:
        ln = (NBYTES - sk) * rb + CTL
        spans.append((t, t + ln, n[:-1] if n != "--" else None, sk * rb))
        t += ln
    out, j = [], 0
    for i in range(int(t / m.CPS)):
        tc = i * m.CPS
        while spans[j][1] <= tc:
            j += 1
        t0, _, v, tau = spans[j]
        if v is None:
            out.append(0.0)
            continue
        tt = tc - t0 + tau
        out.append(sum(2 * (Z * cmath.exp(2j * math.pi * k * tt / P)).real for k, Z in enumerate(harm[v], 1)))
    open(path, "wb").write(struct.pack("<%df" % len(out), *out))


def main():
    shape, asm, tl = sys.argv[1:4]
    order = ["IY", "IH", "EH", "AE", "AA", "AO", "UH", "UW", "AH", "ER"]
    periods = {}
    for v in order:
        for i, b in enumerate(steady_bits(shape, v)):
            periods[f"{v}{i}"] = chunks(b)
    periods["--"] = chunks(steady_bits(shape, None)[0])
    play = []                           # (each: the segment, and the bytes skipped at its start)
    for v in order:
        nv = sum(1 for n in periods if n[:-1] == v)
        t, i = 0, 0
        while t < 0.45 * m.CLOCK:
            f0 = F_HI - (F_HI - F_LO) * t / (0.45 * m.CLOCK)
            nb = round((m.CLOCK / f0 - CTL) / sum(ROUT))
            play.append((f"{v}{i % nv}", NBYTES - nb))
            t += nb * sum(ROUT) + CTL
            i += 1
        play += [("--", 0)] * GAP
    program(periods, play, asm, tl)
    ideal(play, tl.replace(".tl", "_ideal.f32"))
    print(f"{len(play)} segments, stored period {period_cycles()} cycles ({m.CLOCK / period_cycles():.2f} Hz), "
          f"pitch {F_HI}-{F_LO} Hz by skipping")


def program(periods, play, asm, tl, final=None, code=None, data=None):
    """the program (asm) and its timeline (tl): periods, {name: data chunks},
    each a segment of the regions (the escape after it); play, [(name,
    bytes skipped at its start)] in order.  final: the name (or names) of a
    segment that ends the play list itself (its escape the end routine's: no control
    routine's bits after the last sound, which would tick from rest)"""
    finals = {final} if isinstance(final, str) else set(final or ())
    names = list(periods)
    addr = {}
    regions = [list(r) for r in (data or DATA)]
    for n in sorted(names, key=lambda n: -len(periods[n])):   # (each segment whole in one of the
        ln = len(periods[n]) + 1                              # ... regions: the biggest first)
        r = min((r for r in regions if r[1] - r[0] >= ln), key=lambda r: r[1] - r[0])
        addr[n] = r[0]
        r[0] += ln
    L = ["; test.asm: made by tools/mktest.py (don't edit)", "                cpu     6801",
         "seqp            equ     $90", "sptmp           equ     $92", ""]
    L += [f"                org     ${code or CODE:04X}",
          "start:          tpa",           # (BASIC's state kept: its interrupt mask, its
          "                psha",          # ... stack, the direct page bytes we borrow)
          "                sts     savesp",
          "                sei",
          "                ldd     seqp",
          "                std     savedp",
          "                ldd     sptmp",
          "                std     savedp+2",
          "                ldx     #plist",  # (straight into the first segment: no control
          "                stx     seqp",    # ... routine's bits before it, from rest)
          f"                lds     #${addr[play[0][0]] + play[0][1] - 1:04X}",
          f"                ldaa    #${MODE | 0x80:02X}",
          "                pulb",
          "                stab    js+1",
          f"                ldab    #${MODE:02X}",
          "js:             jmp     $0000",
          "plist:"]
    for k in range(0, len(play), 8):
        L.append("                fdb     " + ",".join(f"${addr[n] + sk:04X}" for n, sk in play[k:k + 8]))
    L.append("                fdb     0")
    L += ["savesp:         rmb     2", "savedp:         rmb     4"]
    for v in range(64):
        bits = [(v >> (5 - j)) & 1 for j in range(6)]
        st = ["staa" if b else "stab" for b in bits]
        L += [f"                org     ${PAGE0 + v:02X}00"]
        L += [f"                {s}    $BFFF" for s in st[:4]]
        L += ["                pulb", f"                stab    j{v}+1", f"                ldab    #${MODE:02X}"]
        L += [f"                {s}    $BFFF" for s in st[4:]]
        L += [f"j{v}:".ljust(16) + "jmp     $0000"]
    # (its bits: CTL_BITS, in order; TXS: S = X - 1, as PULB wants; the
    # one after PULB must be a 1: B holds the data byte then)
    st = ["staa" if b else "stab" for _, b in CTL_BITS]
    assert CTL_BITS[7][1] == 1
    L += [f"                org     ${ESC:02X}00",
          "ctl:            ldx     seqp",
          f"                {st[0]}    $BFFF",
          "                inx",
          f"                {st[1]}    $BFFF",
          "                inx",
          f"                {st[2]}    $BFFF",
          "                stx     seqp",
          f"                {st[3]}    $BFFF",
          "                ldx     0,x",
          "                beq     done",
          f"                {st[4]}    $BFFF",
          "                txs",
          f"                {st[5]}    $BFFF",
          f"                {st[6]}    $BFFF",
          "                pulb",
          "                stab    jc+1",
          f"                {st[7]}    $BFFF",
          f"                ldab    #${MODE:02X}",
          f"                {st[8]}    $BFFF",
          "jc:             jmp     $0000",
          "done:           stab    $BFFF",   # (the speaker off: at rest, as before)
          "rest:           lds     savesp",  # (and back to BASIC as it was)
          "                ldd     savedp",
          "                std     seqp",
          "                ldd     savedp+2",
          "                std     sptmp",
          "                pula",
          "                tap",
          "                rts",
          f"                org     ${ESC_END:02X}00",
          "fin:            stab    $BFFF",   # (B: the mode, the speaker off, 7 cycles after the last bit)
          "                jmp     rest"]
    for n in names:
        L += [f"                org     ${addr[n]:04X}",
              ]
        data = [f"${PAGE0 + c:02X}" for c in periods[n]] + [f"${ESC_END if n in finals else ESC:02X}"]
        L += ["                fcb     " + ",".join(data[i:i + 32]) for i in range(0, len(data), 32)]
    open(asm, "w").write("\n".join(L) + "\n")
    timeline(periods, play, tl, finals)


def timeline(periods, play, tl, final=None):
    """the play list's every speaker write: its cycle (from the first
    routine's entry) and level, one a line (the model renders it)"""
    finals = {final} if isinstance(final, str) else set(final or ())
    with open(tl, "w") as f:
        t = 0
        offs = [4, 8, 12, 16, 30, 34]       # (a routine's writes, from its entry)
        for n, sk in play:
            for c in periods[n][sk:]:
                for j in range(6):
                    f.write(f"{t + offs[j]} {(c >> (5 - j)) & 1}\n")
                t += sum(ROUT)
            w = t - sum(ROUT) + offs[5]     # (the last data write; then the control routine's)
            if n in finals:
                f.write(f"{w + 7} 0\n")    # (or the end routine's: the speaker off)
                break
            for c, b in CTL_BITS:
                w += c
                f.write(f"{w} {b}\n")
            t += CTL

if __name__ == "__main__":
    main()
