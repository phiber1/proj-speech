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
CTL = 45                # the control routine's cycles (the segment's last bit held that much longer)
NBYTES = 241            # a period's data bytes: 241 x 37 + 45 = 8962 cycles (99.85 Hz)
IDLE = 0b000110         # silence: this chunk repeated (a tone only at 24.2 kHz and up)
REPS = 45               # each vowel's periods (0.45 s)
GAP = 8                 # silence's segments between vowels (0.08 s)


def period_cycles():
    return NBYTES * sum(ROUT) + CTL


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
    """the vowel's period as the loop plays it over and over: the bits of
    the 7th of 8 repeats (the encoder's state settled)"""
    nper = period_cycles() / m.CPS
    x = resampled(m.period(vowel), nper)
    pat = ROUT * NBYTES
    pat[-1] += CTL
    raw = struct.pack("<%df" % len(x), *x)
    out = subprocess.run([shape, ",".join(map(str, pat)), "32", "48", "0.9"], input=raw,
                         capture_output=True, check=True).stdout
    bits = [b - 48 for b in out]
    per = NBYTES * 6
    return bits[6 * per:7 * per]


def chunks(bits):
    return [sum(bits[i + j] << (5 - j) for j in range(6)) for i in range(0, len(bits), 6)]


def main():
    shape, asm, tl = sys.argv[1:4]
    order = ["IY", "IH", "EH", "AE", "AA", "AO", "UH", "UW", "AH", "ER"]
    periods = {v: chunks(steady_bits(shape, v)) for v in order}
    periods["--"] = [IDLE] * NBYTES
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
          "                ldx     #plist",
          "                stx     seqp",
          f"                ldaa    #${MODE | 0x80:02X}",
          f"                ldab    #${MODE:02X}",
          f"                jmp     ${ESC:02X}00",
          "plist:"]
    for k in range(0, len(play), 8):
        L.append("                fdb     " + ",".join(f"${addr[n] - 1:04X}" for n in play[k:k + 8]))
    L.append("                fdb     0")
    for v in range(64):
        bits = [(v >> (5 - j)) & 1 for j in range(6)]
        st = ["staa" if b else "stab" for b in bits]
        L += [f"                org     ${PAGE0 + v:02X}00"]
        L += [f"                {s}    $BFFF" for s in st[:4]]
        L += ["                pulb", f"                stab    j{v}+1", f"                ldab    #${MODE:02X}"]
        L += [f"                {s}    $BFFF" for s in st[4:]]
        L += [f"j{v}:".ljust(16) + "jmp     $0000"]
    L += [f"                org     ${ESC:02X}00",
          "ctl:            ldx     seqp",
          "                ldd     0,x",
          "                beq     done",
          "                inx",
          "                inx",
          "                stx     seqp",
          "                std     sptmp",
          "                lds     sptmp",
          f"                ldaa    #${MODE | 0x80:02X}",
          "                pulb",
          "                stab    jc+1",
          f"                ldab    #${MODE:02X}",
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
            t += CTL
    print(f"{len(play)} segments, period {period_cycles()} cycles ({m.CLOCK / period_cycles():.2f} Hz)")


if __name__ == "__main__":
    main()
