#!/usr/bin/env python3
"""voice.py: the MC-10's voice, the whole phoneme inventory, and the
reference engine (phonemes to a play list) the 6803 engine is to match.

  python3 tools/voice.py SHAPE build/voice.asm build/voice.tl

Builds every stored sound (once, in build/voice.cache: the encoding takes a
while), then a test program speaking the sentences in SAY, each a phoneme
string (ARPAbet; a vowel's stress 1 or 0; "/" a word's end; "." a pause),
between a breath in and a breath out.

The inventory:
  vowels      IY IH EH AE AA AO UH UW AH ER AX: a full period, a soft one
  diphthongs  EY AY OY AW OW: their first vowel, a middle period, their last
  sonorants   M N NG L R W Y: a period each
  voiced hiss Z V DH ZH: a voiced period with a little noise in it
  hiss        S SH (80 ms loops), F (TH too), HH (40 ms loops), played whole
              but the first piece (from a random place)
  bursts      P/B, T/D, K/G (a pair shares one); CH = T + SH, JH = D + ZH
  glides      a period half way from each place's locus (lips, teeth, back
              of the mouth) to each vowel, both ways
  breaths     in (the speaker's mean rising from rest with it), out

Public domain (Unlicense)."""
import math
import os
import pickle
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m                                   # noqa: E402
import mktest as mk                                 # noqa: E402
import phrase as ph                                 # noqa: E402

VOWELS = {"IY": (270, 2290, 3010), "IH": (390, 1990, 2550), "EH": (530, 1840, 2480), "AE": (660, 1720, 2410),
          "AA": (730, 1090, 2440), "AO": (570, 840, 2410), "UH": (440, 1020, 2240), "UW": (300, 870, 2240),
          "AH": (640, 1190, 2390), "ER": (490, 1350, 1690), "AX": (500, 1500, 2500)}
DIPH = {"EY": ("EH", "IY"), "AY": ("AA", "IY"), "OY": ("AO", "IY"), "AW": ("AA", "UW"), "OW": ("AO", "UH")}
SONOR = {"M": ((250, 1000, 2200), 0.4), "N": ((250, 1700, 2600), 0.35), "NG": ((250, 2300, 2750), 0.35),
         "L": ((360, 1050, 2700), 0.6), "R": ((310, 1060, 1380), 0.6), "W": ((290, 610, 2150), 0.6),
         "Y": ((260, 2070, 3020), 0.6)}
VFRIC = {"Z": ((300, 1600, 2600), 2600, 0.45, 0.25), "V": ((300, 1100, 2300), 1500, 0.45, 0.25),
         "DH": ((270, 1400, 2500), 2200, 0.5, 0.06), "ZH": ((300, 1800, 2600), 2200, 0.45, 0.25)}
# (the voicing's formants, the noise's center, the voicing's and the noise's loudness: DH mostly voice, its
# cue the F2 sweep off the teeth into the vowel, not hiss)
HISS = {"S": 0.07, "SH": 0.07, "F": 0.04, "HH": 0.032}   # (the loops' seconds)
BURST = {"P": "P", "B": "P", "T": "T", "D": "T", "K": "K", "G": "K"}
PLACE = {"P": "LAB", "B": "LAB", "M": "LAB", "F": "LAB", "V": "LAB", "W": "LAB",
         "T": "ALV", "D": "ALV", "N": "ALV", "S": "ALV", "Z": "ALV", "TH": "ALV", "DH": "ALV",
         "SH": "ALV", "ZH": "ALV", "CH": "ALV", "JH": "ALV",
         "K": "VEL", "G": "VEL", "NG": "VEL"}
# (L, R, Y: no place: their own formants join the vowel directly; an alveolar glide's F2 is wrong for them)
GLIDE_AMP, SOFT = 0.8, 0.55     # a glide period's loudness, a soft period's
FS_N = ph.FS_N
BREATH_S = 0.06
BO_AMP = 0.5                    # the breath out's loudness against the breath in's
BO_FALL = 1.0                   # the breath out: the share of it the speaker's mean takes to fall (slow: soft)
FBURST_S = 0.015                 # a final burst's seconds (the drop to rest in it)

# the reference engine's timing (seconds) and pitch (Hz)
DUR = {"V1": 0.15, "V0": 0.09, "V0F": 0.11, "GLOT": 0.025, "D1": 0.21, "D0": 0.12, "SON": 0.06, "SONF": 0.11, "S": 0.10, "SH": 0.10, "F": 0.08,
       "TH": 0.07, "HH": 0.06, "VF": 0.07, "DH": 0.05, "TAIL": 0.5, "CLOS": 0.05, "ASP": 0.04, "REL": 0.025, "WORD": 0.0,
       "PAUSE": 0.18}       # (connected speech: no gap between words, a stop's closure is the gap)
F0_START, F0_END, F0_STRESS = 126, 108, 7
GLIDE_N = 3                     # periods a glide takes at each side of a vowel

SAYS = {"1": ["S P IY1 K / AE1 N D / S P EH1 L",
              "HH AX0 L OW1",
              "DH AX0 / EH1 M / S IY1 / T EH1 N / K AE1 N / T AO1 K"],
        "2": ["SH IY1 / S EH1 L Z / S IY1 / SH EH1 L Z",                     # SHE SELLS SEA SHELLS
              "W AH1 N / T UW1 / TH R IY1 / F AO1 R / F AY1 V",              # ONE TWO THREE FOUR FIVE
              "HH AW1 / N AW1 / B R AW1 N / K AW1",                          # HOW NOW BROWN COW
              "DH AX0 / B IH1 G / G R IY1 N / B OW1 T",                      # THE BIG GREEN BOAT
              "JH AH1 S T / CH EH1 K / Y AO1 R / M EH1 ZH ER0",              # JUST CHECK YOUR MEASURE
              "HH AX0 L OW1 / EH1 M / S IY1 / T EH1 N / Y UW1 Z ER0 Z"]}     # HELLO MC-10 USERS
SAY = SAYS[os.environ.get("VOICE_SET", "1")]    # (the test sentences: set 1, or 2 (every phoneme))


def glide_key(place, v):
    return f"G_{place}_{v}"


def locus(place, v):
    fv = VOWELS[v]
    if place == "LAB":
        return (250, 800, 2200)
    if place == "ALV":
        return (250, 1700, 2600)
    f2 = max(fv[1], 1300)               # (the back of the mouth: F2 and F3 pinched together near the vowel's F2)
    return (270, f2, f2 + 250)


def inventory():
    """{key: (kind, spec)}: every stored sound"""
    inv = {}
    for v, fm in VOWELS.items():
        inv[v] = ("period", (fm, 1.0))
        inv[v + "_s"] = ("period", (fm, SOFT))
        for pl in ("LAB", "ALV", "VEL"):
            inv[glide_key(pl, v)] = ("period", (ph.lerp(locus(pl, v), fm, 0.5), GLIDE_AMP))
    for d, (a, b) in DIPH.items():
        inv[d + "_m"] = ("period", (ph.lerp(VOWELS[a], VOWELS[b], 0.5), 1.0))
    for s, (fm, amp) in SONOR.items():
        inv[s] = ("period", (fm, amp))
    for s, spec in VFRIC.items():
        inv[s] = ("vfric", spec)
    for s, secs in HISS.items():
        inv[s] = ("loop", secs)
    for b in ("P", "T", "K"):
        inv["B_" + b] = ("burst", b)
    inv["BI"] = ("breath", "in")
    inv["BO"] = ("breath", "out")
    inv["--"] = ("silence", None)
    return inv


def hiss(name, secs):
    """a hiss loop's noise (no fades: it's played in pieces)"""
    n = int(secs * FS_N)
    if name == "S":
        x, amp = ph.filtered_noise(n, 31, [("hp", 4000, 0.7), ("hp", 4000, 0.7), ("lp", 8500, 0.7)]), 0.55
    elif name == "SH":
        x, amp = ph.filtered_noise(n, 32, [("hp", 2200, 0.7), ("bp", 3000, 1.0), ("lp", 6500, 0.7)]), 0.5
    elif name == "F":
        x, amp = ph.filtered_noise(n, 33, [("hp", 1200, 0.7), ("lp", 7000, 0.7)]), 0.22
    else:
        x, amp = ph.breath_noise(secs), 1.0
        return [v * 0.25 / ph.BREATH_AMP for v in x][:n]
    return [v * amp for v in x]


def burst(name, secs=0.012):
    n = int(secs * FS_N)
    band, tau, amp = {"P": (900, 0.003, 0.5), "T": (4000, 0.0025, 0.5), "K": (2100, 0.004, 0.55)}[name]
    x = ph.filtered_noise(n, 40 + ord(name), [("bp", band, 1.2)])
    return [v * math.exp(-i / (tau * FS_N)) * amp for i, v in enumerate(x)]


def vfric_maker(fm, fc, av=0.45, an=0.25):
    """a voiced hiss's period: the voicing (soft) and noise (under 3 kHz: the
    period is made at 6 kHz) shaped round fc, the same every period"""
    def make(n):
        v = m.period(fm, n, opening=mk.OPENING)
        rnd = random.Random(int(fc))
        x = [rnd.uniform(-1, 1) for _ in range(n * 4)]
        a, b, c = m.resonator(min(fc, 2700), 600)
        y1 = y2 = 0.0
        out = []
        for s in x:
            y = a * s + b * y1 + c * y2
            y2, y1 = y1, y
            out.append(y)
        nz = out[-n:]
        pk = max(abs(s) for s in nz)
        return [av * vv + an * s / pk for vv, s in zip(v, nz)]
    return make


def build(shape, cache):
    """every stored sound's data chunks (and the bases, noises for the ideal)"""
    data = pickle.load(open(cache, "rb")) if os.path.exists(cache) else {}
    rb = sum(mk.ROUT)
    inv = inventory()
    for k, (kind, spec) in inv.items():
        if k in data:
            continue
        if kind == "period":
            fm, amp = spec
            bits = mk.steady_bits(shape, fm, amp, key=k)[0]
            data[k] = {"chunks": mk.chunks(bits), "base": mk.BASES[k]}
        elif kind == "vfric":
            bits = mk.steady_bits(shape, vfric_maker(*spec), 1.0, key=k)[0]
            data[k] = {"chunks": mk.chunks(bits), "base": mk.BASES[k]}
        elif kind == "loop":
            nb = int(spec * m.CLOCK / rb)
            x = hiss(k, (nb * rb + mk.CTL) / m.CLOCK)
            data[k] = {"chunks": mk.chunks(ph.loop_bits(shape, x, nb)), "noise": (FS_N, x)}
        elif kind == "burst":
            x = burst(spec)
            nb = int(len(x) / FS_N * m.CLOCK / rb)
            data[k] = {"chunks": mk.chunks(mk.segment_bits(shape, x, nb, fs=FS_N)), "noise": (FS_N, x)}
        elif kind == "fburst":           # (the burst, the speaker's mean falling to rest under it)
            x = burst(spec, FBURST_S)
            nb = int(len(x) / FS_N * m.CLOCK / rb)
            n = len(x)
            mean = [0.5 + 0.5 * math.cos(math.pi * min(1.0, i / (0.8 * n))) for i in range(n)]
            bits = mk.segment_bits(shape, [(e - 1) + mk.SCALE * v for v, e in zip(x, mean)], nb, exact=True,
                                   final=True, fs=FS_N)
            data[k] = {"chunks": mk.chunks(bits), "noise": (FS_N, x)}
        elif kind == "breath":
            nb = int(BREATH_S * m.CLOCK / rb)
            bx = ph.breath_noise(nb * rb / m.CLOCK)
            n, edge = len(bx), int(0.035 * FS_N)
            if spec == "in":
                mean = [0.5 - 0.5 * math.cos(math.pi * min(1.0, i / edge)) for i in range(n)]
                loud = [r * min(1.0, (n - 1 - i) / (0.4 * n)) for i, r in enumerate(mean)]
            else:
                fall = int(BO_FALL * n)
                mean = [0.5 - 0.5 * math.cos(math.pi * min(1.0, (n - 1 - i) / fall)) for i in range(n)]
                loud = [f * min(1.0, i / (0.2 * n)) for i, f in enumerate(mean)]
            if spec == "out":
                loud = [a * BO_AMP for a in loud]
            target = [(e - 1) + mk.SCALE * v * a for v, e, a in zip(bx, mean, loud)]
            bits = mk.segment_bits(shape, target, nb, exact=True, final=spec == "out", fs=FS_N)
            data[k] = {"chunks": mk.chunks(bits), "noise": (FS_N, [v * a for v, a in zip(bx, loud)])}
        else:
            data[k] = {"chunks": mk.chunks(mk.steady_bits(shape, None)[0])}
        pickle.dump(data, open(cache, "wb"))
        print(f"  {k}: {len(data[k]['chunks'])} bytes", file=sys.stderr)
    return data


# ---------------------------------------------------------------- the engine
def parse(text):
    """phoneme tokens: (phoneme, stress or None); '/' a word's end, '.' a pause"""
    out = []
    for t in text.split():
        if t in "/.":
            out.append((t, None))
        elif t[-1] in "012":
            out.append((t[:-1], int(t[-1])))
        else:
            out.append((t, None))
    return out


def kind_of(p):
    if p in VOWELS:
        return "V"
    if p in DIPH:
        return "D"
    if p in SONOR:
        return "SON"
    if p in VFRIC:
        return "VF"
    if p in ("S", "SH", "F", "TH", "HH"):
        return "HISS"
    if p in BURST:
        return "STOP"
    if p in ("CH", "JH"):
        return "AFF"
    return p                            # ('/', '.')


def voiced(k):
    return k in ("V", "D", "SON", "VF")


def engine(text, rnd):
    """a sentence's play list [(segment, bytes skipped)]"""
    toks = parse(text)
    rb = sum(mk.ROUT)
    n_vow = sum(1 for p, s in toks if kind_of(p) in ("V", "D")) or 1
    out, vi = [], 0

    def skip_for(f0):
        return mk.NBYTES - min(mk.NBYTES, round((m.CLOCK / f0 - mk.CTL) / rb))

    def periods(secs, f0):
        n, t = [], 0.0
        while t < secs:
            sk = skip_for(f0)
            n.append(sk)
            t += ((mk.NBYTES - sk) * rb + mk.CTL) / m.CLOCK
        return n

    def hiss_pieces(name, secs, first_random=True):
        loop = name if name != "TH" else "F"
        L = len(DATA[loop]["chunks"])
        left, first = int(secs * m.CLOCK / rb), first_random
        while left > 10:
            take = rnd.randrange(L // 3, L) if first else L
            first = False
            take = min(left, take)
            out.append((loop, L - take))
            left -= take + mk.CTL // rb

    def silence(secs):
        out.extend(ph.silence(secs))

    def place_of(i):
        return PLACE.get(toks[i][0]) if 0 <= i < len(toks) else None

    for i, (p, st) in enumerate(toks):
        k = kind_of(p)
        f0 = F0_START + (F0_END - F0_START) * vi / n_vow
        if k in ("V", "D"):
            vi += 1
            f0 += F0_STRESS if st == 1 else 0
            word_end = i + 1 >= len(toks) or toks[i + 1][0] in "/."
            secs = DUR["V0F"] if k == "V" and st != 1 and word_end else DUR[("V" if k == "V" else "D") + ("1" if st == 1 else "0")]
            ps = periods(secs, f0)
            v0, v1 = (p, p) if k == "V" else DIPH[p]
            prev, nxt = place_of(i - 1), place_of(i + 1)
            pk = kind_of(toks[i - 1][0]) if i > 0 else "."
            nk = kind_of(toks[i + 1][0]) if i + 1 < len(toks) else "."
            onset = pk in ("/", ".") or i == 0 or (pk == "HISS" and not prev)
            final = all(t[0] in "/." for t in toks[i + 1:])
            seq = []
            for j, sk in enumerate(ps):
                u = j / len(ps)
                v = v0 if k == "V" or u < 0.4 else (p + "_m" if u < 0.6 else v1)
                if j < GLIDE_N and prev:
                    seg = glide_key(prev, v0)
                elif j >= len(ps) - GLIDE_N and nxt:
                    seg = glide_key(nxt, v1)
                elif j < 2 and onset:
                    seg = v0 + "_s"
                elif final and j >= len(ps) - 3:
                    seg = v1 + "_s"
                else:
                    seg = v
                seq.append((seg, sk))
            out.extend(seq)
        elif k == "SON":
            final = i == len(toks) - 1 or toks[i + 1][0] in "/."
            for sk in periods(DUR["SONF" if final else "SON"], f0):
                out.append((p, sk))
        elif k == "VF":
            for sk in periods(DUR.get(p, DUR["VF"]), f0):
                out.append((p, sk))
        elif k == "HISS":
            hiss_pieces(p, DUR.get(p, 0.09))
        elif k in ("STOP", "AFF"):
            b = BURST[p] if k == "STOP" else ("T" if p == "CH" else "D")
            silence(DUR["CLOS"])
            out.append(("B_" + BURST[b], 0))
            if k == "AFF":
                if p == "CH":
                    hiss_pieces("SH", 0.07)
                else:
                    for sk in periods(DUR["VF"], f0):
                        out.append(("ZH", sk))
            elif p in ("P", "T", "K") and i + 1 < len(toks) and voiced(kind_of(toks[i + 1][0])):
                hiss_pieces("HH", DUR["ASP"])
            elif p in ("P", "T", "K") and i + 1 < len(toks) and toks[i + 1][0] == "." and \
                    not all(t[0] in "/." for t in toks[i + 1:]):
                hiss_pieces("HH", DUR["REL"])       # (before a pause: released with a short breath; at the
                                                    # ... very end the breath out releases it: both = "-ed")
        elif p == "/":
            if DUR["WORD"]:
                silence(DUR["WORD"])
            nk = kind_of(toks[i + 1][0]) if i + 1 < len(toks) else "."
            if nk in ("V", "D"):                    # (a word starting with a vowel: a little glottal break)
                silence(DUR["GLOT"])
        elif p == ".":
            silence(DUR["PAUSE"])
    return out


DATA = {}
END_HERE = [False]              # (the engine: this sentence ends the utterance: a final stop carries the drop)


def main():
    shape, asm, tl = sys.argv[1:4]
    cache = os.path.join(os.path.dirname(asm), "voice.cache")
    DATA.update(build(shape, cache))
    rnd = random.Random(5)
    play = [("BI", 0)]
    for j, text in enumerate(SAY):
        END_HERE[0] = j + 1 == len(SAY)
        play += engine(text, rnd)
        if j + 1 < len(SAY):
            play += ph.silence(0.5)
        else:
            if kind_of(parse(text)[-1][0]) in ("STOP", "AFF"):
                play += ph.silence(DUR["TAIL"])     # (straight after a stop the breath is its release: "-ed";
                                                    # ... half a second on, a breath after speaking)
            play.append(("BO", 0))
    periods = {k: d["chunks"] for k, d in DATA.items()}
    used = sum(len(v) + 1 for v in periods.values())
    data = [(0x1000, 0x2000), (0x4200, 0x6000)] + [r for r in mk.DATA if r[0] >= 0x6000]
    # (the code and play list at $0400-$0FFF: $5000-$5FFF free; $1000-$1FFF lent to the voice till it moves
    # to flash, then the text-to-speech program's)
    room = sum(b - a for a, b in data)
    print(f"voice: {len(periods)} sounds, {used} bytes (room {room}); play list {len(play)} entries")
    mk.program(periods, play, asm, tl, final="BO", code=0x0400, data=data)
    ph.BASES.clear()
    ph.NOISE.clear()
    for k, d in DATA.items():
        if "base" in d:
            ph.BASES[k] = d["base"]
        if "noise" in d:
            ph.NOISE[k] = d["noise"]
    ph.ideal(periods, play, tl.replace(".tl", "_ideal24.f32"))


if __name__ == "__main__":
    main()
