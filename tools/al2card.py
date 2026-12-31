#!/usr/bin/env python3
"""al2card.py: the SP0256-AL2's voice for the MC-10, in flash: the card
files that install it (banks 7-15) and a test player speaking sentences
from it (the CTS256A-AL2's allophones for them).

  python3 tools/al2card.py SHAPE BUILDDIR CARDDIR

CARDDIR gets:
  INSTALL.BAS          the installer (BASIC: KILL MEM, WRITE MEM, a check)
  VOICE7..VOICE15.BIN  the banks' images (each loads at $5000, 8K)
  VERIFY.BIN           the installer's checks (a bank against $5000-$6FFF; each
                       VOICE file against its expected checksum)
  SAYAL2.BIN           the test player: RUNM"SAYAL2" (EXEC $0400)
  SPEAK.BIN            type a line, hear it: RUNM"SPEAK" (src/say.asm)

BUILDDIR gets the player's source, its timeline and the model's rendering
(al2_real_tv.wav).  The voice is tools/al2.py's (its level: "limit"),
encoded around the banked control routine (tools/banked.py); noises
longer than CAP are stored as seamless loops of CAP (played whole, the
first piece from part way in).  Cached in BUILDDIR/al2card.cache.

Public domain (Unlicense)."""
import cmath
import math
import multiprocessing
import os
import pickle
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import al2                                          # noqa: E402  (sets the 10 kHz voice)
import banked                                       # noqa: E402
import bridges                                      # noqa: E402
import model as m                                   # noqa: E402
import mktest as mk                                 # noqa: E402

banked.use()
PERIOD = 218 * 37 + 111         # the voice's period in cycles (109.44 Hz): 218 chunks and the old control
mk.NBYTES = (PERIOD - mk.CTL) // sum(mk.ROUT)     # routine's 111 cycles; the grid's 148: 217 chunks
assert mk.NBYTES * sum(mk.ROUT) + mk.CTL == PERIOD, "al2card: the control routine doesn't fit the period"
CAP = 0.06                      # a noise longer than this: a loop of it
ROOT = al2.ROOT
SHAPE = None


def loop_bits(x, nb):
    """a noise loop's bits, seamless: the loop's pattern (data, the control
    routine's bits) round and round, the 4th time's bits"""
    one = [str(c) for c in mk.ROUT * nb]
    one[-1] = str(mk.CTL_BITS[0][0])
    one += [f"{mk.CTL_BITS[i + 1][0] if i + 1 < len(mk.CTL_BITS) else 7}:{b}" for i, (_, b) in enumerate(mk.CTL_BITS)]
    per = (nb * sum(mk.ROUT) + mk.CTL) / m.CLOCK * m.FS
    xx = [x[int(i % per) % len(x)] for i in range(int(per * 6))]
    out = subprocess.run([SHAPE, ",".join(one * 5), str(mk.SEARCH), "48", str(mk.SCALE)],
                         input=struct.pack("<%df" % len(xx), *xx), capture_output=True, check=True,
                         env=dict(os.environ, SHAPE_FS=str(m.FS))).stdout
    return [b - 48 for b in out][3 * len(one):3 * len(one) + nb * 6]


EQ_BANDS = [(250 * i, 250 * (i + 1)) for i in range(1, 20)]     # (a noise's spectrum compared in these)
EQ_ROUNDS = int(os.environ.get("AL2_EQ_ROUNDS", "2"))   # (tilt rounds after the level is chosen)
EQ_MAX = float(os.environ.get("AL2_EQ_MAX", "15"))       # (the most a band is lifted or cut, dB)
EQ_LEVEL_LOSS = float(os.environ.get("AL2_EQ_LOSS", "1.5"))   # (a sound may play this much softer than asked for in full
                                                              #  before it counts against it, dB)
EQ_DROPS = (0, 3, 6, 9, 12)     # (the levels tried under the full one, dB)


def band_power(x, fs):
    """x's mean square in each EQ band (Hann-windowed frames: any rate)"""
    N = 1
    while N < fs * 0.025:
        N *= 2
    P, nf = [0.0] * len(EQ_BANDS), 0
    win = [0.5 - 0.5 * math.cos(2 * math.pi * i / (N - 1)) for i in range(N)]
    ww = sum(w * w for w in win)
    for s in range(0, max(1, len(x) - N + 1), N // 2):
        seg = (list(x[s:s + N]) + [0.0] * N)[:N]
        mu = sum(seg) / N
        X = al2.fft([complex((v - mu) * w) for v, w in zip(seg, win)])
        for j, (lo, hi) in enumerate(EQ_BANDS):
            P[j] += sum(abs(X[q]) ** 2 for q in range(int(lo * N / fs), int(hi * N / fs))) * 2 / (N * ww)
        nf += 1
    return [p / nf for p in P]


def noise_chunks(kind, x):
    rb = sum(mk.ROUT)
    if kind == "loop":
        return mk.chunks(loop_bits(x, int(CAP * m.CLOCK / rb)))
    return mk.chunks(mk.segment_bits(SHAPE, x, int(len(x) / m.FS * m.CLOCK / rb), fs=m.FS))


def noise_played(ch, kind):
    """the noise's chunks as played (looped three times: a loop), through the model's TV path"""
    tl = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"neq_{os.getpid()}.tl")
    mk.timeline({"N": ch}, [("N", 0)] * (3 if kind == "loop" else 1), tl)
    ev = [(int(a), int(b)) for a, b in (ln.split() for ln in open(tl))]
    y = m.tv(m.averaged(ev), ev[-1][0], 4)
    return y[int(0.003 * m.OUT):]


def noise_eq(kind, x):
    """AL2_EQ: a noise re-aimed by measuring it as played (the model's TV
    path) against what the TV should put out (x through the de-emphasis,
    at SCALE), band by band.  The bit stream can't follow a loud noise's
    every detail, and the least error then is a softer top: the hiss lost
    (SS, ZZ's: 6-13 dB at 4-5 kHz), where for a noise only its spectrum is
    heard.  So first its level: asked for lower (EQ_DROPS), it stops
    straining and keeps its top at little cost in loudness (ZZ's: 9 dB
    lower plays 1.8 dB softer, its top 8 dB nearer); then its tilt, round
    by round.  Scored on the shape (rms dB over the bands within 30 dB of
    its loudest), and on loudness lost past EQ_LEVEL_LOSS (against the
    noise asked for in full); the best kept"""
    xs = x * 3 if kind == "loop" else x
    want = [p * mk.SCALE ** 2 / (1 + ((lo + hi) / 2 / al2.DE_HZ) ** 2) for p, (lo, hi) in zip(band_power(xs, m.FS), EQ_BANDS)]
    top = max(want)
    live = [w > top * 1e-3 for w in want]
    full = None

    def trial(drop, corr):
        nonlocal full
        g = 10 ** (-drop / 20)
        pts = [(0, corr[0])] + [((lo + hi) / 2, c) for (lo, hi), c in zip(EQ_BANDS, corr)] + [(5000, corr[-1])]
        tgt = al2.eq_noise(x, pts, loop=(kind == "loop"), deemph=False) if any(corr) else x
        ch = noise_chunks(kind, [v * g for v in tgt])
        got = band_power(noise_played(ch, kind), m.OUT)
        loud = 10 * math.log10(sum(got))
        if full is None:
            full = loud
        err = [10 * math.log10((a + 1e-15) / (w + 1e-15)) for a, w in zip(got, want)]
        lvl = sum(e * w for e, w, lv in zip(err, want, live) if lv) / sum(w for w, lv in zip(want, live) if lv)
        shape = math.sqrt(sum((e - lvl) ** 2 for e, lv in zip(err, live) if lv) / sum(live))
        score = shape + max(0.0, full - loud - EQ_LEVEL_LOSS)
        return score, ch, [e - lvl for e in err], {"drop": drop, "corr": [round(c, 1) for c in corr],
                                                   "shape": round(shape, 2), "loss": round(full - loud, 2)}
    zero = [0.0] * len(EQ_BANDS)
    best = min((trial(d, zero) for d in EQ_DROPS), key=lambda t: t[0])
    cur = best
    for r in range(EQ_ROUNDS):
        corr = [max(-EQ_MAX, min(EQ_MAX, c - 0.8 * e)) if lv else c
                for c, e, lv in zip(cur[3]["corr"], cur[2], live)]
        cur = trial(cur[3]["drop"], corr)
        if cur[0] < best[0]:
            best = cur
    return best[0], best[1], best[3]


P_BANDS = [(300, 800), (800, 2000), (2000, 3000), (3000, 3500), (3500, 4000), (4000, 4500), (4500, 5000)]
P_DROPS = (0, 2, 4, 6, 9, 12)   # (a period's levels tried under the full one, dB)
EQ_PERIODS = os.environ.get("AL2_EQ_PERIODS", "0") == "1"   # (period_eq: off; by ear (Mark, 2026-12-30) the
                                                            #  brightness isn't worth its loudness)


def period_bands(x, ch):
    """a period's chunks looped through the model's TV path: each band's
    power, and its target's (x at SCALE, through the TV's de-emphasis)"""
    f0 = m.CLOCK / mk.period_cycles()
    tl = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"peq_{os.getpid()}.tl")
    mk.timeline({"P": ch}, [("P", 0)] * 24, tl)
    ev = [(int(a), int(b)) for a, b in (ln.split() for ln in open(tl))]
    y = m.tv(m.averaged(ev), ev[-1][0], 4)
    N = int(m.OUT / f0 * 12)
    seg = y[len(y) // 3: len(y) // 3 + N]
    w = [0.5 - 0.5 * math.cos(2 * math.pi * i / (N - 1)) for i in range(N)]
    sw = sum(w)
    n = len(x)
    got, want = [], []
    for lo, hi in P_BANDS:
        ks = [q for q in range(1, n // 2 + 1) if lo <= q * f0 < hi]
        got.append(sum(abs(sum(v * wi * cmath.exp(-2j * math.pi * q * f0 * i / m.OUT) for i, (v, wi) in enumerate(zip(seg, w))) * 2 / sw) ** 2
                       for q in ks))
        want.append(sum((abs(sum(b * cmath.exp(-2j * math.pi * q * i / n) for i, b in enumerate(x)) * 2 / n) * mk.SCALE
                         / abs(complex(1, q * f0 / al2.DE_HZ))) ** 2 for q in ks))
    return got, want


def period_eq(k, x):
    """AL2_EQ: a period asking for more than the speaker's full swing (the
    loud vowels, at SPEAK 2.0's level) is encoded at a few levels under it
    (P_DROPS): straining, the bit stream gives up the top of the band first
    (5-15 dB at 2-5 kHz); asked for less, it keeps it.  Scored as
    noise_eq() (shape, and loudness lost past EQ_LEVEL_LOSS); the best kept.
    A period within full swing is encoded once, as asked"""
    if max(abs(v) for v in x) * mk.SCALE <= 1.0:
        bits = mk.steady_bits(SHAPE, lambda n: x[:n], 1.0, key=k)[0]
        return mk.chunks(bits), mk.BASES[k], {"drop": 0}
    best, full = None, None
    for drop in P_DROPS:
        g = 10 ** (-drop / 20)
        xg = [v * g for v in x]
        bits = mk.steady_bits(SHAPE, lambda n: xg[:n], 1.0, key=k)[0]
        ch, base = mk.chunks(bits), mk.BASES[k]
        got, want = period_bands([v / g for v in base], ch)     # (against the full target: the base unscaled)
        loud = 10 * math.log10(sum(got))
        full = loud if full is None else full
        err = [10 * math.log10((a + 1e-15) / (b + 1e-15)) for a, b in zip(got, want)]
        top = max(want)
        live = [b > top * 1e-3 for b in want]
        lvl = sum(e * b for e, b, lv in zip(err, want, live) if lv) / sum(b for b, lv in zip(want, live) if lv)
        shape = math.sqrt(sum((e - lvl) ** 2 for e, lv in zip(err, live) if lv) / sum(live))
        score = shape + max(0.0, full - loud - EQ_LEVEL_LOSS)
        if best is None or score < best[0]:
            best = (score, ch, base, {"drop": drop, "shape": round(shape, 2), "loss": round(full - loud, 2)})
    return best[1], best[2], best[3]


def encode(item):
    k, (kind, x) = item
    if kind == "period":
        if al2.EQ and EQ_PERIODS:
            ch, base, info = period_eq(k, x)
            return k, {"chunks": ch, "base": base, "eq": info}
        bits = mk.steady_bits(SHAPE, lambda n: x[:n], 1.0, key=k)[0]
        return k, {"chunks": mk.chunks(bits), "base": mk.BASES[k]}
    d = {"noise": (m.FS, x)}
    if kind == "loop":
        d["loop"] = True
    if al2.EQ:
        score, ch, info = noise_eq(kind, x)
        d.update(chunks=ch, eq=info, eq_score=score)
    else:
        d["chunks"] = noise_chunks(kind, x)
    return k, d


def build(cache):
    data = pickle.load(open(cache, "rb")) if os.path.exists(cache) else {}
    targets, plays = al2.sounds()
    todo = []
    for k, (kind, x) in targets.items():
        if kind == "noise" and len(x) > CAP * m.FS:
            targets[k] = ("loop", x)
        if k not in data:
            todo.append((k, targets[k]))
    if todo:
        with multiprocessing.get_context("fork").Pool(int(os.environ.get("AL2_JOBS", "8"))) as pool:
            for k, d in pool.imap_unordered(encode, todo):
                data[k] = d
                pickle.dump(data, open(cache, "wb"))
                print(f"  {k}: {len(d['chunks'])} bytes ({len(data)}/{len(targets)})", file=sys.stderr)
    if "--" not in data:
        data["--"] = {"chunks": mk.chunks(mk.steady_bits(SHAPE, None)[0])}
    for name in ("BI", "BO"):
        if name not in data:
            data[name] = al2.breath(SHAPE, name == "BO")
    pickle.dump(data, open(cache, "wb"))
    return data, plays


def play_of(labels, plays, data):
    rb = sum(mk.ROUT)
    out = []
    for lab in labels:
        for key, n in plays[al2.LABELS.index(lab)]:
            if key is None:
                out += al2.ph.silence(n)
            elif data[key].get("loop"):         # (a loop: whole, the first piece from part way in)
                L = len(data[key]["chunks"])
                total = int(len(data[key]["noise"][1]) / m.FS * m.CLOCK / rb)
                k, r = divmod(total, L)
                if r > 10:
                    out.append((key, L - r))
                out += [(key, 0)] * k
            else:
                out += [(key, 0)] * n
    return out


RAM_BASE = 0x5600                  # (SPEAK's and SAYAL2's RAM sounds: $5600-$5FFF, free in both)


def ram_layout(data):
    """the sounds the players keep in RAM, not flash (SPEAK 1.1: no reinstall):
    the long idle (pauses: bridges.pause) and the glides into and out of the
    idle pattern (bridges.glide, in place of the breaths in flash): {name:
    chunks}, {name: (bank, address)} (the bank byte is ignored below $C000)"""
    for name, up in (("GI", True), ("GO", False)):
        if name not in data:
            data[name] = {"chunks": bridges.glide(SHAPE, bridges.GLIDE_MS, up)}
    ram = {"--L": [mk.IDLE] * bridges.LONG_IDLE, "GI": data["GI"]["chunks"], "GO": data["GO"]["chunks"]}
    where, a = {}, RAM_BASE
    for n in ("--L", "GI", "GO"):
        where[n] = (banked.BANKS[0], a)
        a += len(ram[n]) + 1
    assert a <= 0x6000, f"al2card: the RAM sounds end at ${a:04X}"
    return ram, where


def ram_asm(ram, where):
    """the RAM sounds as assembly (each its chunks as page numbers, then its
    escape: the glide out ends the line, in the end routine)"""
    L = ["; ramsounds.inc: made by tools/al2card.py (don't edit): the long idle and the glides, in RAM"]
    for n in ("--L", "GI", "GO"):
        b = [mk.PAGE0 + c for c in ram[n]] + [mk.ESC_END if n == "GO" else mk.ESC]
        L.append(f"                org     ${where[n][1]:04X}       ; {n}")
        for i in range(0, len(b), 16):
            L.append("                fcb     " + ",".join(f"${v:02X}" for v in b[i:i + 16]))
    return L


def merge_pauses(ents, data):
    """a play list's runs of short idle entries as long idle entries, as long
    in all (bridges.pause): fewer control-routine ticks in a pause"""
    rb = sum(mk.ROUT)
    out, run = [], 0.0
    for k, sk in ents + [(None, 0)]:
        if k == "--":
            run += (len(data["--"]["chunks"]) - sk) * rb + mk.CTL
            continue
        if run:
            out += [("--L", s2) for s2 in bridges.pause(run)[0]]
            run = 0.0
        if k is not None:
            out.append((k, sk))
    return out


def records(plays, data, where, ram=None):
    """each allophone's play list as records: [(bank, address, count)] for
    each of the 64 (counts up to 15), and the most entries one has; ram (its
    where): pauses as the long idle in RAM"""
    out, most = [], 0
    if ram:
        where = {**where, **ram}
    for lab in al2.LABELS:
        recs = []
        ents = play_of([lab], plays, data)
        if ram:
            ents = merge_pauses(ents, data)
        most = max(most, len(ents))
        for e in ents:
            if recs and recs[-1][0] == e and recs[-1][1] < 15:
                recs[-1][1] += 1
            else:
                recs.append([e, 1])
        out.append([(where[k][0], where[k][1] + sk, cnt) for (k, sk), cnt in recs])
    return out, most


def recipes(path, plays, data, where, ram=None):
    """the records (records()) for src/say.asm: v_recs, 65 addresses (the
    64 allophones' records, then their end); a record [bank << 4 | count]
    [address], count entries of [bank][address]; v_bi and v_bo the breaths'
    entries (in, before speaking; out, the last)"""
    L = ["; recipes.inc: made by tools/al2card.py (don't edit): the allophones' play lists as records"]
    for n, src in (("BI", "GI"), ("BO", "GO")):
        b, a = (ram or where)[src if ram else n]
        L.append(f"v_{n.lower()}:           fcb     {b},${a >> 8:02X},${a & 255:02X}")
    L.append("v_recs:")
    L += [f"                fdb     v_r{i:02d}" for i in range(64)] + ["                fdb     v_rend"]
    recs, most = records(plays, data, where, ram)
    for i, lab in enumerate(al2.LABELS):
        row = [f"${b << 4 | cnt:02X},${a >> 8:02X},${a & 255:02X}" for b, a, cnt in recs[i]]
        L.append(f"v_r{i:02d}:           fcb     " + ",".join(row) + f"   ; {lab}")
    L += ["v_rend:", f"V_MOST          equ     {most}          ; (the most entries an allophone has)"]
    open(path, "w").write("\n".join(L) + "\n")


def decb(path, load, data, exec_=None):
    """a DECB binary (what LOADM reads): one segment, then the end record"""
    out = bytearray()
    for i in range(0, len(data), 0xFF00):
        part = data[i:i + 0xFF00]
        out += bytes([0, len(part) >> 8, len(part) & 255, (load + i) >> 8, (load + i) & 255]) + part
    e = load if exec_ is None else exec_
    out += bytes([0xFF, 0, 0, e >> 8, e & 255])
    open(path, "wb").write(out)


INSTALL = '''10 CLS:PRINT "SP0256-AL2 VOICE INSTALLER"
20 PRINT:PRINT "WRITES THE VOICE INTO THE"
30 PRINT "MCX32-SD'S FLASH, BANKS 7-15."
40 PRINT "(BANKS 0-6 ARE NEVER TOUCHED.)"
50 PRINT:PRINT "CHECKING BANKS 7-15..."
60 DIM S(15):LOADM "VERIFY":N=0:O=0:O$="":U=0:KK=0
70 FOR B=7 TO 15
80 F$="VOICE"+MID$(STR$(B),2):LOADM F$
85 POKE 32752,B:EXEC 32896:IF PEEK(32758)<>0 THEN 600
90 POKE 32752,B:EXEC 32768:S(B)=2
100 IF PEEK(32753)=0 THEN S(B)=0:N=N+1
110 IF S(B)=2 AND PEEK(32754)=1 THEN S(B)=1
115 IF S(B)=2 THEN POKE 32752,B:EXEC 33024:K=PEEK(32759):IF K>0 THEN S(B)=3:U=U+1:KK=K
120 IF S(B)=2 THEN O=O+1:O$=O$+STR$(B)
130 NEXT
140 IF N=9 THEN PRINT "THE VOICE IS ALREADY INSTALLED.":GOTO 400
145 IF U>0 AND KK=1 THEN PRINT:PRINT "AN EARLIER VERSION OF THE VOICE":PRINT "IS INSTALLED. INSTALLING":PRINT "REPLACES IT WITH THIS ONE."
146 IF U>0 AND KK=2 THEN PRINT:PRINT "THE {OTHER} VOICE IS":PRINT "INSTALLED. INSTALLING REPLACES":PRINT "IT WITH THIS ONE."
150 PRINT:PRINT "PRESS Y TO INSTALL, ANY OTHER"
160 PRINT "KEY TO CANCEL."
170 GOSUB 500:IF A$<>"Y" THEN 520
180 IF O=0 THEN 260
190 PRINT:PRINT "WARNING! BANK(S)";O$
200 PRINT "HOLD OTHER DATA. INSTALLING"
210 PRINT "ERASES IT FOR GOOD."
220 PRINT "ERASE IT? (Y/N)"
230 GOSUB 500:IF A$<>"Y" THEN 520
260 PRINT
270 FOR B=7 TO 15
280 PRINT "BANK";B;
290 IF S(B)=0 THEN PRINT " OK (ALREADY THERE)":GOTO 360
300 F$="VOICE"+MID$(STR$(B),2):LOADM F$
305 POKE 32752,B:EXEC 32896:IF PEEK(32758)<>0 THEN 610
310 KILL MEM @B
320 WRITE MEM @B,20480,0,8192
330 POKE 32752,B:EXEC 32768
340 IF PEEK(32753)<>0 THEN PRINT " FAILED!":END
350 PRINT " OK"
360 NEXT
370 PRINT:PRINT "THE VOICE IS INSTALLED."
400 PRINT "TO HEAR IT: RUNM";CHR$(34);"SAYAL2";CHR$(34)
410 PRINT "TO TYPE AND HEAR: RUNM";CHR$(34);"SPEAK";CHR$(34)
420 END
500 A$=INKEY$:IF A$<>"" THEN 500
510 A$=INKEY$:IF A$="" THEN 510
515 RETURN
520 PRINT "CANCELLED. NOTHING WAS CHANGED.":END
600 PRINT:PRINT F$;".BIN IS DAMAGED.":PRINT "COPY IT TO THE CARD AGAIN."
605 PRINT "NOTHING WAS CHANGED.":END
610 PRINT:PRINT F$;".BIN READ BADLY. STOPPED."
615 PRINT "RUN INSTALL AGAIN.":END
'''


def fletcher(data):
    """Fletcher-16 sums of a bank's image (16-bit each, as VERIFY.BIN's CHECK adds them)"""
    s1 = s2 = 0
    for b in data:
        s1 = (s1 + b) & 0xFFFF
        s2 = (s2 + s1) & 0xFFFF
    return s1, s2


# the voices INSTALL knows in flash, by each bank's Fletcher-16 sums (fletcher()): kind 1, an earlier
# version of this voice (updated without the warning for another program's data); kind 2, the other
# voice (the AL2's and the Votrax's share banks 7-15: replaced, said so).  VOTRAX_1_0: tools/sc01mccard.py's
# card (make votrax; again if that voice changes).  1.0 and 1.1 had the same AL2 voice.
AL2_1X = {7: (0x147A, 0xDFEF), 8: (0x6240, 0xBA60), 9: (0x27DB, 0x3BC3), 10: (0xE52F, 0x6910), 11: (0xD8A2, 0xD689),
          12: (0x00D7, 0xF0DA), 13: (0xDCC9, 0xF364), 14: (0xE88C, 0x112F), 15: (0xA368, 0x7B5D)}
AL2_2_0 = {7: (0xBA33, 0x946C), 8: (0xBD8F, 0x13D2), 9: (0x2458, 0x8445), 10: (0xF045, 0xD735), 11: (0xF48B, 0xB405),
           12: (0x0369, 0x6E1B), 13: (0xDB81, 0x2675), 14: (0xF1B2, 0xE5CE), 15: (0xD0AD, 0x6BBD)}
VOTRAX_1_0 = {7: (0x5211, 0xC2FC), 8: (0x1169, 0x91CF), 9: (0xE506, 0x278B), 10: (0x273A, 0x0A3C), 11: (0x1D43, 0x7574),
              12: (0x4F6C, 0x57B2), 13: (0x642F, 0xFEAC), 14: (0x57F2, 0x43D5), 15: (0x8E4B, 0x84E2)}
OLD_VOICES = [("SP0256-AL2 1.0/1.1", 1, AL2_1X), ("Votrax SC-01 1.0", 2, VOTRAX_1_0)]


def verify_asm(path, sums, first=7, olds=None):
    banks = list(range(first, first + len(sums)))
    """VERIFY.BIN ($8000): bank PEEK(32752) against $5000-$6FFF: at 32753
    0 the same, 1 not; at 32754 1 if the bank is empty (all $FF), 0 if not.
    CHECK ($8080, EXEC 32896): the VOICE file loaded at $5000-$6FFF for bank
    PEEK(32752) against its expected sums (built in): at 32758 0 sound, 1
    damaged (a bad copy on the card would otherwise be written and verified
    against itself).  OLD ($8100, EXEC 33024): bank PEEK(32752) as it is in
    flash against the voices it knows (OLD_VOICES: name, kind, sums): at
    32759 the kind of the one it is (1 an earlier version of this voice, 2
    the other voice), 0 none"""
    table = "\n".join(f"                fdb     ${a:04X},${b:04X}" for a, b in sums)
    olds = OLD_VOICES if olds is None else olds         # (first: the voice's first bank; olds: earlier voices')
    stride = 1 + 4 * len(banks)                        # (a voice's table: its kind, then each bank's sums)
    rows = []
    for _, kind, v in olds:
        rows.append(f"                fcb     {kind}")
        rows += [f"                fdb     ${v.get(b, (0, 0))[0]:04X},${v.get(b, (0, 0))[1]:04X}" for b in banks]
    oldt = "\n".join(rows) or "                fdb     0"
    open(path, "w").write('''; verify.asm: made by tools/al2card.py: a flash bank against $5000-$6FFF, and empty or not
                cpu     6801
                org     $8000
                tpa
                psha
                sei
                ldaa    $06
                psha
                ldaa    $7FF0
                staa    $06
                clr     $7FF1           ; (0: the same so far)
                ldaa    #1
                staa    $7FF2           ; (1: empty so far)
                ldx     #$C000
                stx     $7FF4
                ldx     #$5000
-               ldaa    0,x
                pshx
                ldx     $7FF4
                ldab    0,x
                cmpb    #$FF
                beq     +
                clr     $7FF2           ; (a byte not $FF: not empty)
+               cba
                beq     +
                ldab    #1
                stab    $7FF1           ; (a byte not the file's: not the same)
+               inx
                stx     $7FF4
                pulx
                inx
                cpx     #$7000
                bne     -
                pula
                staa    $06
                pula
                tap
                rts
                org     $8080
check:          ldd     #0              ; (Fletcher-16 of $5000-$6FFF)
                std     $7FF8
                std     $7FFA
                ldx     #$5000
-               ldab    0,x
                clra
                addd    $7FF8
                std     $7FF8
                addd    $7FFA
                std     $7FFA
                inx
                cpx     #$7000
                bne     -
                ldab    $7FF0           ; (its bank's expected sums: (bank - first) x 4)
                subb    #''' + str(first) + '''
                aslb
                aslb
                ldx     #sums
                abx
                clr     $7FF6
                ldd     $7FF8
                subd    0,x
                bne     bad
                ldd     $7FFA
                subd    2,x
                beq     +
bad:            ldaa    #1
                staa    $7FF6
+               rts
sums:
''' + table + '''
                org     $8100
old:            tpa                     ; (Fletcher-16 of the bank, through the $C000 window)
                psha
                sei
                ldaa    $06
                psha
                ldaa    $7FF0
                staa    $06
                ldd     #0
                std     $7FF8
                std     $7FFA
                ldx     #$C000
-               ldab    0,x
                clra
                addd    $7FF8
                std     $7FF8
                addd    $7FFA
                std     $7FFA
                inx
                cpx     #$E000
                bne     -
                pula
                staa    $06
                pula
                tap
                clr     $7FF7           ; (0: none it knows)
                ldx     #olds
                ldab    #''' + str(len(olds)) + '''
                beq     olde
-               pshb
                ldaa    0,x             ; (this voice's kind)
                staa    $7FFC
                inx
                pshx
                ldab    $7FF0           ; (its sums for the bank: at (bank - first) x 4)
                subb    #''' + str(first) + '''
                aslb
                aslb
                abx
                ldd     $7FF8
                subd    0,x
                bne     +
                ldd     $7FFA
                subd    2,x
                bne     +
                ldaa    $7FFC
                staa    $7FF7
+               pulx
                ldab    #''' + str(stride - 1) + '''          ; (the next voice's table)
                abx
                pulb
                decb
                bne     -
olde:           rts
olds:
''' + oldt + "\n")


def main():
    global SHAPE
    SHAPE, out, card = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    os.makedirs(card, exist_ok=True)
    cache = os.path.join(out, "al2card.cache")
    data, plays = build(cache)
    ram, ram_where = ram_layout(data)
    pickle.dump(data, open(cache, "wb"))
    play, labels_all = [("GI", 0)], []
    for text in al2.SENTENCES:
        labels = al2.cts(text)
        labels_all += labels
        play += merge_pauses(play_of(labels, plays, data), data)
    play.append(("GO", 0))
    sounds = {k: d["chunks"] for k, d in data.items() if k not in ("GI", "GO")}
    if al2.EQ:                      # (SPEAK 2.0's voice: packed in name order, the same from any fresh build;
        sounds = dict(sorted(sounds.items()))   # 1.1's in its cache's order, as released)
    where = banked.pack(sounds)
    used = sum(len(c) + 1 for c in sounds.values())
    print(f"voice: {len(sounds)} sounds, {used} bytes in banks {banked.BANKS[0]}-{banked.BANKS[-1]} "
          f"({len(banked.BANKS) * 8192} bytes); play list {len(play)} entries ({3 * len(play)} bytes)")
    for b, img in banked.images(sounds, where, finals={"BO"}).items():
        decb(os.path.join(card, f"VOICE{b}.BIN"), 0x5000, bytes(img))
    open(os.path.join(card, "INSTALL.BAS"), "w", newline="\r\n").write(INSTALL.replace("{OTHER}", "VOTRAX SC-01"))
    imgs = banked.images(sounds, where, finals={"BO"})
    verify_asm(os.path.join(out, "verify.asm"), [fletcher(bytes(imgs[b])) for b in banked.BANKS])
    subprocess.run(["asl", "-q", "-L", "-U", "verify.asm"], cwd=out, check=True)
    subprocess.run([os.path.join(ROOT, "build", "p2decb"), os.path.join(out, "verify.p"),
                    os.path.join(card, "VERIFY.BIN"), "8000", "8000-81FF"], check=True, capture_output=True)
    banked.program(play, {**where, **ram_where}, os.path.join(out, "sayal2.asm"), final="GO")
    open(os.path.join(out, "sayal2.asm"), "a").write("\n".join(ram_asm(ram, ram_where)) + "\n")
    subprocess.run(["asl", "-q", "-L", "-U", "sayal2.asm"], cwd=out, check=True)
    subprocess.run([os.path.join(ROOT, "build", "p2decb"), os.path.join(out, "sayal2.p"),
                    os.path.join(card, "SAYAL2.BIN"), "0400", "0400-1FFF", f"{RAM_BASE:04X}-5FFF", "6000-A1FF"], check=True,
                   capture_output=True)
    # SPEAK.BIN: type a line, hear it (src/say.asm: the CTS rules, the recipes, the player)
    recipes(os.path.join(out, "recipes.inc"), plays, data, where, ram_where)
    open(os.path.join(out, "ramsounds.inc"), "w").write("\n".join(ram_asm(ram, ram_where)) + "\n")
    banked.speaker(os.path.join(out, "voice.inc"))
    subprocess.run(["cpp", "-E", "-P", "-w", "-x", "assembler-with-cpp", "-I" + os.path.join(ROOT, "src"),
                    "-I" + os.path.join(ROOT, "build"), "-I.", os.path.join(ROOT, "src", "say.asm"), "-o", "say.s"],
                   cwd=out, check=True)
    subprocess.run(["asl", "-q", "-L", "-U", "say.s"], cwd=out, check=True)
    subprocess.run([os.path.join(ROOT, "build", "p2decb"), os.path.join(out, "say.p"),
                    os.path.join(card, "SPEAK.BIN"), "0400", "0400-1FFF", f"{RAM_BASE:04X}-5FFF", "6000-A1FF"], check=True,
                   capture_output=True)
    tl = os.path.join(out, "al2.tl")
    mk.timeline({**sounds, **ram}, play, tl, final="GO")
    al2.render(tl, os.path.join(out, "al2_real_tv.wav"))


if __name__ == "__main__":
    main()
