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
import math
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m                                   # noqa: E402

PAGE0 = 0x60            # the routines' pages: $60-$9F
ESC = 0xA0              # the control routine's page
DATA = 0xA100           # the periods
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
NBYTES = 241            # a period's data bytes: 241 x 37 + 45 = 8962 cycles (99.85 Hz)
IDLE = 0b000110         # silence: this chunk repeated (a tone only at 24.2 kHz and up)
REPS = 45               # each vowel's periods (0.45 s)
GAP = 8                 # silence's segments between vowels (0.08 s)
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


def resampled(base, nper):
    """the 6 kHz period `base` (n samples) as a periodic signal whose period
    is nper samples (fractional): band-limited (periodic sinc) interpolation"""
    n = len(base)
    out = []
    for i in range(int(nper * 8)):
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


def steady_bits(shape, vowel):
    """the vowel's period (None: silence) as the loop plays it over and
    over: the bits of the 7th of 8 repeats (the encoder's state settled).
    Silence: the idle chunk, but for the last FREE bits before the control
    routine's own, left to the search (to balance it out)"""
    nper = period_cycles() / m.CPS
    x = resampled(m.period(vowel), nper) if vowel else [0.0] * int(nper * 8)
    pat = period_pattern()
    raw = struct.pack("<%df" % len(x), *x)
    idle = "".join(str((IDLE >> (5 - j)) & 1) for j in range(6))
    out = subprocess.run([shape, ",".join(pat), "32", "48", "0.9", "15000", "2", idle, str(FREE)],
                         input=raw, capture_output=True, check=True).stdout
    bits = [b - 48 for b in out]
    per = len(pat)
    return bits[6 * per:6 * per + NBYTES * 6]     # (the data's: the control routine's own after them)


def chunks(bits):
    return [sum(bits[i + j] << (5 - j) for j in range(6)) for i in range(0, len(bits), 6)]


def main():
    shape, asm, tl = sys.argv[1:4]
    order = ["IY", "IH", "EH", "AE", "AA", "AO", "UH", "UW", "AH", "ER"]
    periods = {v: chunks(steady_bits(shape, v)) for v in order}
    periods["--"] = chunks(steady_bits(shape, None))
    names = order + ["--"]
    addr = {}
    a = DATA
    for n in names:
        addr[n] = a
        a += NBYTES + 1
    assert a <= 0xAC00      # (BASIC and the BIOS use the top of RAM: run from BASIC, EXEC 20480)
    play = []
    for v in order:
        play += [v] * REPS + ["--"] * GAP
    L = ["; test.asm: made by tools/mktest.py (don't edit)", "                cpu     6801",
         "seqp            equ     $90", "sptmp           equ     $92", ""]
    L += [f"                org     ${CODE:04X}",
          "start:          sei",
          "                ldx     #plist-2",
          "                stx     seqp",
          f"                ldaa    #${MODE | 0x80:02X}",
          f"                ldab    #${MODE:02X}",
          f"                jmp     ${ESC:02X}00",
          "plist:"]
    for k in range(0, len(play), 8):
        L.append("                fdb     " + ",".join(f"${addr[n]:04X}" for n in play[k:k + 8]))
    L.append("                fdb     0")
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
          "done:           bra     done"]
    for n in names:
        L += [f"                org     ${addr[n]:04X}",
              "                fcb     " + ",".join(f"${PAGE0 + c:02X}" for c in periods[n][:NBYTES // 2])]
        L += ["                fcb     " + ",".join(f"${PAGE0 + c:02X}" for c in periods[n][NBYTES // 2:]) + f",${ESC:02X}"]
    open(asm, "w").write("\n".join(L) + "\n")
    # the timeline: each write's cycle (from the first routine's entry) and level
    with open(tl, "w") as f:
        t = 0
        offs = [4, 8, 12, 16, 30, 34]       # (a routine's writes, from its entry)
        for n in play:
            for c in periods[n]:
                for j in range(6):
                    f.write(f"{t + offs[j]} {(c >> (5 - j)) & 1}\n")
                t += sum(ROUT)
            w = t - sum(ROUT) + offs[5]     # (the last data write; then the control routine's)
            for c, b in CTL_BITS:
                w += c
                f.write(f"{w} {b}\n")
            t += CTL
    print(f"{len(play)} segments, period {period_cycles()} cycles ({m.CLOCK / period_cycles():.2f} Hz)")


if __name__ == "__main__":
    main()
