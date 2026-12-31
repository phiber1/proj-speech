#!/usr/bin/env python3
"""sc01card.py: the Votrax SC-01's voice in our one-bit form (the codebook's
periods encoded, and lines played as the MC-10 would play them, through the
player's model).

  python3 tools/sc01card.py SHAPE SETTINGS PERIODS MAP OUTDIR LOG [LOG...]

  SETTINGS  the codebook's entries, one setting a line (sc01sim -p's input)
  PERIODS   sc01sim -p -k K's output: K consecutive periods of each entry (40 kHz),
            K lines an entry, in SETTINGS' order
  MAP       sc01vq's map (its entries: SETTINGS' set)
  LOG       sc01sim -m MAP -l logs of lines to play (each period's setting,
            already its codebook entry): rendered to OUTDIR/<log name>.wav

  SC01_ONSETS=FILE,PERIODS   entries (settings, a line each) that also keep an
            onset period (sc01sim -o -p's output, line for line): the chip's
            first period from rest, played when the entry follows a silence.  The
            noise routed through F2's resonance (fc high: H, and F, P, K, SH's)
            rings up from rest; a settled period starts at full strength: a
            breath (H) became a fricative (Mark: "very short, almost fricative")

Each entry's period is played whole, once per pitch period, its length (in
the player's 37-cycle chunks, with the control routine's 111 cycles) the
nearest to the chip's own.  A voiced entry is one period; a noisy entry
(noise in it) all K, played in turn: one frozen period repeated buzzes at
the pitch (Mark heard it on S and SH), K different ones don't.  Encoded as
the AL2's periods were (placed where the control routine's bits do least
harm, polished as a loop), at 20 kHz.  The level: the AL2's "limit" (the
median voiced period at 0.2 rms, a soft knee above half scale).  Silent
periods (no voice or noise, or a stop's closure latched: the chip's output
faded out) play the idle chunk, as many as keep the line in step with
the chip's own timeline.

Public domain (Unlicense)."""
import math
import multiprocessing
import os
import pickle
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import al2                                          # noqa: E402  (its level and helpers)
import banked                                       # noqa: E402
import model as m                                   # noqa: E402
import mktest as mk                                 # noqa: E402

m.FS = 20000
m.CPS = m.CLOCK / m.FS
banked.use()
SHAPE = None
CHIP_FS = 40000.0                                   # (sc01sim's rate: the chip's clock / 18)
LEVEL = float(os.environ.get("SC01_LEVEL", "0.2"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def entries(settings_path, periods_path, map_path):
    """[(setting, [periods at 40 kHz])]: the codebook, each entry's K periods
    with the setting they were made from (SETTINGS line for line)"""
    keys = [tuple(map(int, ln.split())) for ln in open(settings_path) if ln.strip()]
    pers = [list(map(float, ln.split()[1:])) for ln in open(periods_path)]
    assert len(pers) % len(keys) == 0
    K = len(pers) // len(keys)
    assert set(keys) == {tuple(map(int, ln.split("->")[1].split()[:7])) for ln in open(map_path)}
    return [(k, pers[i * K:(i + 1) * K]) for i, k in enumerate(keys)]


def stored(s, pers):
    """the periods an entry keeps: all its K if it's noisy, else one"""
    return pers if s[1] > 0 else pers[:1]


def selfcheck(ents):
    """each period really is its setting's: three entries' first periods made
    again by the simulator from their settings, compared"""
    sim = os.path.join(ROOT, "build", "sc01sim")
    rom = os.path.join(ROOT, "votrax-sc01a-vhdl", "rtl", "sc01_rom.vhd")
    pick = [0, len(ents) // 2, len(ents) - 1]
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "s.txt"), "w").write("".join(" ".join(map(str, ents[i][0])) + "\n" for i in pick))
        subprocess.run([sim, "-p", os.path.join(d, "s.txt"), rom, os.path.join(d, "p.txt")], check=True, capture_output=True)
        again = [list(map(float, ln.split()[1:])) for ln in open(os.path.join(d, "p.txt"))]
    for i, p in zip(pick, again):
        q = ents[i][1][0]
        if len(p) != len(q) or max(abs(a - b) for a, b in zip(p, q)) > 1e-4:
            raise SystemExit(f"sc01card: entry {i} ({ents[i][0]}): its period isn't its setting's (SETTINGS and PERIODS out of step?)")


def nearest(s, ents):
    """a setting's nearest codebook entry, by the settings (voice and noise
    amplitude, the formants and the noise's routing weighed alike)"""
    w = (2, 2, 1, 2, 1, 1, 2)
    return min((e for e, _ in ents), key=lambda e: sum(wi * (a - b) ** 2 for wi, a, b in zip(w, s, e)))


def harmonics(x):
    """a period's harmonics (complex), up to its Nyquist"""
    n = len(x)
    return [sum(x[j] * complex(math.cos(2 * math.pi * k * j / n), -math.sin(2 * math.pi * k * j / n)) for j in range(n)) / n
            for k in range(n // 2)]


def resample(h, n):
    """the period with harmonics h as n samples (band-limited: only the harmonics below n/2)"""
    top = min(len(h), (n - 1) // 2)
    out = []
    for j in range(n):
        s = h[0].real
        for k in range(1, top):
            ph = 2 * math.pi * k * j / n
            s += 2 * (h[k].real * math.cos(ph) - h[k].imag * math.sin(ph))
        out.append(s)
    return out


def level(ents):
    """the gain: the median voiced period at LEVEL rms, at the encoder's rate"""
    rms = []
    for s, pers in ents:
        if s[0] > 0 and s[1] == 0:
            y = al2.emph(resample(harmonics(pers[0]), len(pers[0]) // 2))
            rms.append(math.sqrt(sum(v * v for v in y) / len(y)))
    return LEVEL / sorted(rms)[len(rms) // 2]


CLEAN = float(os.environ.get("SC01_CLEAN_H", "0"))   # (dB off H's noise outside its resonance, before encoding)


def cleaned(h, L, db):
    """H's period with its noise outside the F2 resonance (1.2-2.7 kHz) turned
    down: a stored period of noise, and the one-bit stream, each fill in around
    the resonance (H's free-running noise is 29.5 dB down there, a stored period
    26, one-bit 22): turned down first, it comes out near the chip's"""
    f = CHIP_FS / L
    return [c if 1200 <= k * f <= 2700 or k == 0 else c * 10 ** (-db / 20) for k, c in enumerate(h)]


def maker(h, g):
    def make(n):
        y = al2.emph(resample(h, n))
        y = [math.tanh(v * g) if abs(v * g) > 0.5 else v * g for v in y]
        if os.environ.get("SPEECH_IDLE") and not banked.REST:   # (the voice centered on the idle's level, scaled to fit)
            lv = banked.idle_level()
            y = [v * (1 + lv) + lv / mk.SCALE for v in y]
        if banked.REST:                                # (its average just above rest by its own swing)
            o = min(0.0, -1 / mk.SCALE - min(y) + float(os.environ.get("SC01_REST_MARGIN", "0.03")))
            cls = os.environ.get("SC01_REST_CLASSES")   # (the levels allowed, e.g. "-0.6,0": the lowest that fits)
            if cls:
                o = min((c for c in map(float, cls.split(",")) if c >= o), default=0.0)
            y = [v + o for v in y]
        return y
    return make


BOOST = float(os.environ.get("SC01_BOOST_H", "0"))   # (dB on the quiet resonant noise: H's)


def boosted(s):
    """the quiet noise routed through F2's resonance (H's): its narrow
    resonance sits close to the one-bit stream's fixed floor of error, which
    fills in around it (a breath heard as a fricative)"""
    return s[0] == 0 and 0 < s[1] <= 2 and s[2] >= 10


def encode(item):
    (i, v), p, g, clean = item
    if banked.REST and not os.environ.get("SC01_REST_POLISH"):
        mk.POLISH = ""                                 # (the polish counts harmonics, not the level: it would let it drift)
    cycles = len(p) / CHIP_FS * m.CLOCK
    mk.NBYTES = round((cycles - mk.CTL) / sum(mk.ROUT))
    h = harmonics(p)
    if clean:
        h = cleaned(h, len(p), clean)
    bits = mk.steady_bits(SHAPE, maker(h, g), 1.0, key=f"E{i:03d}v{v}")[0]
    return (i, v), {"chunks": mk.chunks(bits)}


def name(i, v):
    return f"E{i:03d}v{v}" if v != "o" else f"E{i:03d}on"


def onsets(ents):
    """{entry index: its onset period}, from SC01_ONSETS"""
    spec = os.environ.get("SC01_ONSETS")
    if not spec:
        return {}
    sp, pp = spec.split(",")
    keys = [tuple(map(int, ln.split())) for ln in open(sp) if ln.strip()]
    pers = [list(map(float, ln.split()[1:])) for ln in open(pp)]
    assert len(keys) == len(pers)
    index = {s: i for i, (s, _) in enumerate(ents)}
    return {index[k]: p for k, p in zip(keys, pers)}


def glide(ms, up):
    """a silent bridge between rest and the idle pattern (see SC01_RAMP): its chunks"""
    rb = sum(mk.ROUT)
    n = int(ms / 1000 * m.CLOCK / rb)
    pre, post = 300, 60                                   # (chunks to settle before; fixed idle chunks at the idle end)
    rest, idl = -1.0, banked.idle_level()
    lo, hi = (rest, idl) if up else (idl, rest)
    idle_bits = [(mk.IDLE >> (5 - j)) & 1 for j in range(6)]
    pat, levels = [], []
    def chunk(fixed):
        for j, c in enumerate(mk.ROUT):
            pat.append(f"{c}:{idle_bits[j]}" if fixed else str(c))
    nchunks = pre + n + post
    for k in range(nchunks):
        if up:
            fixed = k >= pre + n
        else:
            fixed = k < pre
        chunk(fixed)
    # the target, sample by sample (at the encoder's rate), as the speaker's level / SCALE
    total = nchunks * rb
    ns = int(total / m.CLOCK * m.FS) + 8
    x = []
    for i in range(ns):
        c = i * m.CLOCK / m.FS / rb                      # (in chunks)
        if c < pre: v = lo
        elif c < pre + n:
            q = 0.5 - 0.5 * math.cos(math.pi * (c - pre) / n)
            v = lo + (hi - lo) * q
        else: v = hi
        x.append(v / mk.SCALE)
    # (the encoder's weighting for a bridge: SC01_GLIDE="M LP NBQ DE": no voice to mask the
    # error, so it's counted flat (DE 0) to the TV's band edge, pushing it above, where the TV
    # removes it; the voice's weighting (DE 2122) treats 5-15 kHz as cheap: hiss there)
    gm, glp, gnbq, gde = (os.environ.get("SC01_GLIDE", f"{mk.SEARCH} 15000 2 2122").split())
    out = subprocess.run([SHAPE, ",".join(pat), gm, "48", str(mk.SCALE), glp, gnbq, "-", "0", gde, "0"],
                         input=struct.pack("<%df" % len(x), *x), capture_output=True, check=True,
                         env=dict(os.environ, SHAPE_FS=str(m.FS))).stdout
    bits = [b - 48 for b in out]
    ch = [sum(bits[6 * k + j] << (5 - j) for j in range(6)) for k in range(nchunks)]
    return ch[pre:pre + n] if up else ch[pre:pre + n + post // 2]


def stairs(ms, up, P=None):
    """a silent bridge between rest and the idle pattern: a staircase of patterns
    that repeat every P chunks (a repeating pattern makes no noise, only tones at
    its rate and above, which the TV's de-emphasis and the ear cut), each level's
    the pattern with the weakest tones (weighed as heard); the average level from
    rest (no 1s) to the idle pattern's on a raised cosine.  Every step in average
    level thumps through the TV's coupling, as big as the step: P chunks make the
    steps 1/P as big (P=4: 1/148 of the swing, ~37 dB under the whole jump)"""
    import cmath
    import itertools
    P = P or int(os.environ.get("SC01_STAIRS_P", "4"))
    holds = [4, 4, 4, 14, 4, 7]
    offs = [0, 4, 8, 12, 26, 30]
    L = 37 * P
    def tones(p):
        e = 0.0
        for hk in range(1, P):                            # (the lines below 24.2 kHz: CLOCK / L x hk)
            f = m.CLOCK / L * hk
            w = 2 * math.pi * hk / L
            c = 0
            for k in range(P):
                for j in range(6):
                    if (p[k] >> (5 - j)) & 1:
                        a0 = 37 * k + offs[j]
                        c += (cmath.exp(-1j * w * a0) - cmath.exp(-1j * w * (a0 + holds[j]))) / (1j * w)
            tv = 1 / (1 + (f / 2122) ** 2) / (1 + (f / 15000) ** 8)
            e += abs(c) ** 2 * tv
        return e
    # the single chunks: the quietest pattern for each hold-sum up to the idle's (18)
    single = {}
    for c in range(64):
        h = sum(holds[j] for j in range(6) if (c >> (5 - j)) & 1)
        if h <= 18 and (h not in single or bin(c).count("1") < bin(single[h]).count("1")):
            single[h] = c
    single[18] = mk.IDLE
    best = {}
    for combo in itertools.combinations_with_replacement(sorted(single), P):
        h = sum(combo)
        for p in set(itertools.permutations([single[v] for v in combo])):
            t = tones(p)
            if h not in best or t < best[h][0]:
                best[h] = (t, p)
    top = 18 * P
    levels = sorted(best)
    n = int(ms / 1000 * m.CLOCK / L)
    out = []
    for k in range(n):
        q = 0.5 - 0.5 * math.cos(math.pi * (k + 0.5) / n)
        t = top * (q if up else 1 - q)
        h = min(levels, key=lambda v: abs(v - t))
        out += list(best[h][1])
    return out + ([] if up else [0] * 8)

def main():
    global SHAPE
    SHAPE, settings, periods, mapp, out = sys.argv[1:6]
    logs = sys.argv[6:]
    os.makedirs(out, exist_ok=True)
    ents = entries(settings, periods, mapp)
    selfcheck(ents)
    g = level(ents)
    cache = os.path.join(out, "sc01card.cache")
    data = pickle.load(open(cache, "rb")) if os.path.exists(cache) else {}
    ons = onsets(ents)
    gb = g * 10 ** (BOOST / 20)
    todo = [((i, v), p, gb if boosted(s) else g, CLEAN if boosted(s) else 0)
            for i, (s, pers) in enumerate(ents) for v, p in enumerate(stored(s, pers)) if (i, v) not in data]
    todo += [((i, "o"), p, gb if boosted(ents[i][0]) else g, CLEAN if boosted(ents[i][0]) else 0) for i, p in ons.items() if (i, "o") not in data]
    if os.environ.get("SC01_ONLY_USED"):            # (experiments: only the entries the logs play)
        index0 = {s: i for i, (s, _) in enumerate(ents)}
        used = set()
        for logp in logs:
            for ln in open(logp):
                p = ln.split()
                s = tuple(map(int, p[2:9]))
                if s[0] == 0 and s[1] == 0:
                    continue
                used.add(index0[s] if s in index0 else index0[nearest(s, ents)])
        todo = [t for t in todo if t[0][0] in used]
    if todo:
        with multiprocessing.get_context("fork").Pool(int(os.environ.get("SC01_JOBS", "8"))) as pool:
            for key, d in pool.imap_unordered(encode, todo):
                data[key] = d
                pickle.dump(data, open(cache, "wb"))
                print(f"  {name(*key)}: {len(d['chunks'])} bytes ({len(data)})", file=sys.stderr)
    if "--" not in data:
        mk.NBYTES = 228
        data["--"] = {"chunks": mk.chunks(mk.steady_bits(SHAPE, None)[0])}
        pickle.dump(data, open(cache, "wb"))
    nper = sum(1 for k in data if k != "--" and (k[1] != "o" or k[0] in ons))
    total = sum(len(d["chunks"]) + 1 for k, d in data.items() if k != "--" and (k[1] != "o" or k[0] in ons))
    print(f"codebook: {len(ents)} entries, {nper} periods stored, {total} bytes ({total / 1024:.1f} KB)")
    index = {s: i for i, (s, _) in enumerate(ents)}
    nvar = {i: len(stored(s, pers)) for i, (s, pers) in enumerate(ents)}
    sounds = {("--" if k == "--" else name(*k)): d["chunks"] for k, d in data.items()}
    idle = len(data["--"]["chunks"]) * sum(mk.ROUT) + mk.CTL
    # SC01_LONG_IDLE=N: a pause played as few long idle entries (N bytes of the idle chunk; the
    # last started part way in) instead of a chain of short ones: each entry ends in the control
    # routine, whose fixed writes leave a tick; a chain of 9.5 ms entries ticked 105 times a second
    # in every pause (heard as a buzz)
    long_n = int(os.environ.get("SC01_LONG_IDLE", "0"))
    if long_n:
        sounds["--L"] = [mk.IDLE] * long_n
    rb = sum(mk.ROUT)

    def pause(play, cycles):
        """a pause of `cycles`: long idle entries; returns the cycles played"""
        done = 0.0
        full = long_n * rb + mk.CTL
        while cycles - done >= full:
            play.append(("--L", 0))
            done += full
        k = round((cycles - done - mk.CTL) / rb)       # (the rest: one entry started part way in)
        if k >= 1:
            play.append(("--L", long_n - k))
            done += k * rb + mk.CTL
        return done
    for logp in logs:
        play, missing, turn = [], 0, {}
        lag = 0.0                                      # (the chip's time minus ours, in cycles: silences make it up)
        for ln in open(logp):
            p = ln.split()
            s = tuple(map(int, p[2:9]))
            L = int(p[10])
            lag += L / CHIP_FS * m.CLOCK
            muted = int(p[11]) == 1                    # (a stop's closure latched: the chip's output faded out)
            if not (s[0] == 0 and s[1] == 0) and not muted and s not in index:
                s = nearest(s, ents)                   # (a setting the codebook never saw: its nearest entry)
                missing += 1
            if s[0] == 0 and s[1] == 0 or muted:
                if long_n:
                    continue                           # (the pause is played when sound resumes)
                while lag >= idle / 2:                 # (silence: idle entries, as many as keep us in step)
                    play.append(("--", 0))
                    lag -= idle
                continue
            if long_n:                                 # (the pause before this period, all at once)
                here = L / CHIP_FS * m.CLOCK
                if lag - here > mk.CTL + rb:
                    lag -= pause(play, lag - here)
            i = index[s]
            if (i, 0) not in data:
                raise SystemExit(f"sc01card: entry {i} not encoded (SC01_ONLY_USED with other logs?)")
            if i in ons and (not play or play[-1][0] in ("--", "--L")):
                v = "o"                                # (after a silence: its onset period, ringing up)
            else:
                v = turn.get(i, 0) % nvar[i]           # (a noisy entry's periods in turn)
                turn[i] = turn.get(i, 0) + 1
            play.append((name(i, v), 0))
            lag -= len(data[(i, v)]["chunks"]) * sum(mk.ROUT) + mk.CTL
        if long_n and lag > mk.CTL + rb:
            lag -= pause(play, lag)
        # (the breaths at the ends, as SPEAK plays them: the AL2's, from its card's cache: in from
        # the speaker at rest, out to it, so the line doesn't click in and out)
        ramp_ms = float(os.environ.get("SC01_RAMP", "0"))
        if banked.REST:
            sounds["BI"], sounds["BO"] = [0] * 4, [0] * 4      # (no jump to hide: rest to rest)
        elif ramp_ms:
            # (or encoded glides: the speaker's average level from rest (all 0s: -1 in the
            # encoder's units) to the idle pattern's (its 1s held 18 of 37 cycles: -0.027), on a
            # raised cosine, every bit chosen by the encoder with its error pushed above the
            # TV's band; idle chunks fixed after (or before, going out) so it lands exactly on
            # the idle pattern.  The AL2's breaths hide the jump instead: heard as "SHK")
            if os.environ.get("SC01_RAMP_KIND", "stairs") == "stairs":
                sounds["BI"], sounds["BO"] = stairs(ramp_ms, True), stairs(ramp_ms, False)
            else:
                sounds["BI"], sounds["BO"] = glide(ramp_ms, True), glide(ramp_ms, False)
        else:
            al2c = pickle.load(open(os.path.join(ROOT, "build", "al2card", "al2card.cache"), "rb"))
            sounds["BI"], sounds["BO"] = al2c["BI"]["chunks"], al2c["BO"]["chunks"]
        play = [("BI", 0)] + play + [("BO", 0)]
        nm = os.path.splitext(os.path.basename(logp))[0]
        tl = os.path.join(out, nm + ".tl")
        mk.timeline(sounds, play, tl, final="BO")
        al2.render(tl, os.path.join(out, nm + ".wav"))
        print(f"{nm}: {len(play)} entries ({missing} periods not in the codebook's map: their nearest entry)")


if __name__ == "__main__":
    main()
