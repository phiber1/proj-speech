#!/usr/bin/env python3
"""al2.py: the SP0256-AL2's voice in our 1-bit form: its frames (dumped
from the emulator core by build/sp0256frames into build/al2_frames.txt)
turned into stored periods and noise segments, and sentences (English
text through the CTS256A-AL2 emulator, build/cts256) turned into play
lists and rendered by the model of the MC-10's player, beside the SP0256
emulator's own output of the same allophones.

  python3 tools/al2.py SHAPE OUTDIR

The AL2's voiced frames all have one pitch, 91 samples at 10 kHz (109.9
Hz: its monotone); each frame is one filter held for a number of pitch
periods: one stored period each (its filter's steady response to the
impulses, run with the chip's own arithmetic), played that many times.
Its noise frames (the chip's noise source through the filter) become
segments; its pauses, silence.  Encoded at 10 kHz (the chip's rate: 5 kHz
of band).  The stored sounds are cached in build/al2.cache.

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
import model as m                                   # noqa: E402

m.FS = 10000                    # (the chip's sample rate: the voice is made, and encoded, at it)
m.CPS = m.CLOCK / m.FS
import mktest as mk                                 # noqa: E402
import phrase as ph                                 # noqa: E402

mk.NBYTES = 218                 # (218 x 37 + the control routine: the banked player's 111 cycles, 8177: 109.44 Hz;
                                #  al2card sets it from its PERIOD, for either control routine)
mk.F_HI = 109.94                # (one pitch: no skipping, the polish serves the one loop)
mk.PRE_MIN, mk.PRE_MAX = 0, 88  # (the period's start: anywhere in it)
PER = 91                        # the AL2's pitch period (10 kHz samples)
VARIANT = os.environ.get("AL2_VARIANT", "limit")    # the level's handling (see sounds())
LEVEL = float(os.environ.get("AL2_LEVEL", "0.2"))   # the median voiced period's rms against full scale
KNEE = os.environ.get("AL2_KNEE", "tanh")           # "limit"'s knee: tanh (of all over 0.5), a level (smooth above it), none
LABELS = ("PA1 PA2 PA3 PA4 PA5 OY AY EH KK3 PP JH NN1 IH TT2 RR1 AX MM TT1 DH1 IY EY DD1 UW1 AO AA YY2 AE HH1 "
          "BB1 TH UH UW2 AW DD2 GG3 VV GG1 SH ZH RR2 FF KK2 KK1 ZZ NG LL WW XR WH YY1 CH ER1 ER2 OW DH2 SS NN2 "
          "HH2 OR AR YR GG2 EL BB2").split()
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SENTENCES = ["She sells sea shells.", "One two three four five.", "How now brown cow.",
             "The big green boat.", "Just check your measure.", "Hello M C ten users."]


def frames():
    """{code: [frame]}: each (rpt, per, amp, b[6], f[6], silent)"""
    out = {}
    for ln in open(os.path.join(ROOT, "build", "al2_frames.txt")):
        p = ln.split()
        out.setdefault(int(p[0], 16), []).append((int(p[2]), int(p[3]), int(p[4]), tuple(map(int, p[7:13])),
                                                  tuple(map(int, p[13:19])), p[19] == "1"))
    return out


def chip(amp, b, f, n, noise):
    """the chip's filter (its integer arithmetic, its 8-bit output limit),
    n samples: impulses every PER samples, or its noise source (a 15-bit
    shift register, +-amp each sample)"""
    z = [[0, 0] for _ in range(6)]
    rng, out = 1, []
    for i in range(n):
        bit = rng & 1
        rng = (rng >> 1) ^ (0x4001 if bit else 0)
        samp = (-amp if bit else amp) if noise else (amp if i % PER == 0 else 0)
        for j in range(6):
            samp += (b[j] * z[j][1]) >> 9
            samp += (f[j] * z[j][0]) >> 8
            z[j][1] = z[j][0]
            z[j][0] = samp
        out.append(max(-128, min(127, samp >> 4)))
    return out


EQ = os.environ.get("AL2_EQ", "0") == "1"   # SPEAK 2.0's top end: the exact pre-emphasis (below), noises re-aimed (al2card)
DE_HZ = 2122                    # the TV's de-emphasis (analog, first order)
# the chain's own loss on a period (shape's interpolation; the TV path's 15 kHz low-pass), after
# the exact pre-emphasis: (Hz, dB) measured by listen/exp/chainresp.py, made up for in the targets
PCORR = [(0, 0.0), (4600, 0.0), (4850, 3.0), (5000, 6.0)]


def fft(a):
    """radix 2 (len a power of 2)"""
    n = len(a)
    if n == 1:
        return list(a)
    ev, od = fft(a[0::2]), fft(a[1::2])
    t = [cmath.exp(-2j * math.pi * k / n) * od[k] for k in range(n // 2)]
    return [ev[k] + t[k] for k in range(n // 2)] + [ev[k] - t[k] for k in range(n // 2)]


def curve(f, pts):
    """dB at f: pts [(Hz, dB)] joined by straight lines"""
    if f <= pts[0][0]:
        return pts[0][1]
    for (f0, d0), (f1, d1) in zip(pts, pts[1:]):
        if f <= f1:
            return d0 + (d1 - d0) * (f - f0) / (f1 - f0)
    return pts[-1][1]


def eq_period(x, pts=None, fs=None):
    """a period's target, EQ: the TV's analog de-emphasis undone exactly,
    harmonic by harmonic (its phase too), and the chain's loss (PCORR, or
    pts) made up"""
    n = len(x)
    pts = PCORR if pts is None else pts
    fs = FS10 if fs is None else fs                 # (the period's rate: the AL2's 10 kHz unless given)
    X = [sum(v * cmath.exp(-2j * math.pi * k * i / n) for i, v in enumerate(x)) / n for k in range(n)]
    for k in range(n):
        f = min(k, n - k) * fs / n
        g = complex(1, f / DE_HZ) * 10 ** (curve(f, pts) / 20)
        X[k] *= g if k <= n // 2 else g.conjugate()
    return [sum(X[k] * cmath.exp(2j * math.pi * k * i / n) for k in range(n)).real for i in range(n)]


def eq_fir(pts, taps=63, deemph=True):
    """a linear-phase FIR (at 10 kHz): the de-emphasis undone (its
    magnitude; deemph False: not) times pts' curve; frequency sampling,
    Hann window"""
    N = 512
    H = [(abs(complex(1, min(k, N - k) * FS10 / N / DE_HZ)) if deemph else 1.0) * 10 ** (curve(min(k, N - k) * FS10 / N, pts) / 20)
         for k in range(N)]
    h = [sum(H[k] * math.cos(2 * math.pi * k * (i - taps // 2) / N) for k in range(N)) / N for i in range(taps)]
    return [v * (0.5 - 0.5 * math.cos(2 * math.pi * (i + 1) / (taps + 1))) for i, v in enumerate(h)]


def eq_noise(x, pts=(), loop=False, deemph=True):
    """a noise's target, EQ: eq_fir's filter (zero delay), wrapped round
    for a loop (it plays end to start)"""
    h = eq_fir(list(pts) or [(0, 0.0)], deemph=deemph)
    c, n = len(h) // 2, len(x)
    out = []
    for i in range(n):
        acc = 0.0
        for j, hv in enumerate(h):
            k = i + c - j
            if loop:
                acc += hv * x[k % n]
            elif 0 <= k < n:
                acc += hv * x[k]
        out.append(acc)
    return out


FS10 = 10000.0


def emph(x):
    """the TV's de-emphasis undone (as model.period does)"""
    a = math.exp(-2 * math.pi * 2122 / m.FS)
    prev, y = 0.0, []
    for v in x:
        y.append((v - a * prev) / (1 - a))
        prev = v
    return y


def sounds():
    """the stored sounds' targets: {key: ("period", samples of one period) or
    ("noise", samples)}, all at one scale (the loudest at 1.0); and each
    allophone's play: [(key or None for silence, count or seconds)]"""
    fr = frames()
    raw, plays, vkeys = {}, {}, {}
    for code, fl in fr.items():
        play = []
        for i, (rpt, per, amp, b, f, silent) in enumerate(fl):
            if silent or amp == 0:
                play.append((None, rpt * per / m.FS))
            elif per == 0:
                k = f"N{code:02X}_{i}"
                nz = chip(amp, b, f, rpt * 64, True)
                raw[k] = ("noise", eq_noise(nz) if EQ else emph(nz))
                play.append((k, 1))
            else:
                sig = (amp, b, f)
                if sig not in vkeys:
                    vkeys[sig] = f"V{len(vkeys):03d}"
                    x = chip(amp, b, f, PER * 30, False)[-PER:]
                    raw[vkeys[sig]] = ("period", eq_period(x) if EQ else emph(x))
                play.append((vkeys[sig], rpt))
        plays[code] = play
    # the level: the impulse-struck periods peak ~20x their average (26 dB);
    # scaled to their peaks the voice sits far down in the 1-bit stream (too
    # soft, its noise floor near).  VARIANT "limit": the median voiced period
    # at LEVEL (rms), each sample's excess over full scale softly rounded off
    # (only the spikes' tips); "phase": each period's harmonics kept, their
    # phases spread (Schroeder's) so it peaks near its average, the same
    # gain; "peak": the loudest peak at full scale (the first try)
    voiced = sorted(math.sqrt(sum(v * v for v in x) / len(x)) for kind, x in raw.values() if kind == "period")
    if VARIANT == "peak":
        g = 1 / max(max(abs(v) for v in x) for _, x in raw.values())
    else:
        g = LEVEL / voiced[len(voiced) // 2]
    out = {}
    for k, (kind, x) in raw.items():
        x = [v * g for v in x]
        if VARIANT == "phase" and kind == "period":
            x = spread(x)
        if VARIANT in ("limit", "phase") and KNEE == "tanh":
            x = [math.tanh(v) if abs(v) > 0.5 else v for v in x]   # (a soft knee above half scale)
        elif VARIANT in ("limit", "phase") and KNEE != "none":    # (a knee at KNEE, meeting it smoothly)
            kn = float(KNEE)
            x = [v if abs(v) <= kn else math.copysign(kn + (1 - kn) * math.tanh((abs(v) - kn) / (1 - kn)), v) for v in x]
        out[k] = (kind, x)
    return out, plays


def spread(x):
    """a period with its harmonics' magnitudes kept, their phases Schroeder's
    (low peak for its power): the same sound to the ear, mostly"""
    n = len(x)
    X = [sum(v * complex(math.cos(2 * math.pi * k * i / n), -math.sin(2 * math.pi * k * i / n))
             for i, v in enumerate(x)) / n for k in range(n // 2 + 1)]
    K = n // 2
    y = []
    for i in range(n):
        acc = X[0].real
        for k in range(1, K + 1):
            ph = math.pi * k * (k - 1) / K
            acc += 2 * abs(X[k]) * math.cos(2 * math.pi * k * i / n + ph) * (0.5 if 2 * k == n else 1)
        y.append(acc)
    return y


SHAPE = None


def encode(item):
    k, (kind, x) = item
    if kind == "period":
        bits = mk.steady_bits(SHAPE, lambda n: x[:n], 1.0, key=k)[0]
        return k, {"chunks": mk.chunks(bits), "base": mk.BASES[k]}
    nb = int(len(x) / m.FS * m.CLOCK / sum(mk.ROUT))
    return k, {"chunks": mk.chunks(mk.segment_bits(SHAPE, x, nb, fs=m.FS)), "noise": (m.FS, x)}


def build(shape, cache):
    global SHAPE
    SHAPE = shape
    data = pickle.load(open(cache, "rb")) if os.path.exists(cache) else {}
    targets, plays = sounds()
    todo = [(k, v) for k, v in targets.items() if k not in data]
    if todo:
        with multiprocessing.get_context("fork").Pool(int(os.environ.get("AL2_JOBS", "8"))) as pool:
            for k, d in pool.imap_unordered(encode, todo):
                data[k] = d
                pickle.dump(data, open(cache, "wb"))
                print(f"  {k}: {len(d['chunks'])} bytes ({len(data)}/{len(targets)})", file=sys.stderr)
    if "--" not in data:
        data["--"] = {"chunks": mk.chunks(mk.steady_bits(shape, None)[0])}
    for name in ("BI", "BO"):
        if name not in data:
            data[name] = breath(shape, name == "BO")
    pickle.dump(data, open(cache, "wb"))
    return data, plays


def breath(shape, out):
    """the breaths in and out (the speaker's mean moving with their loudness)"""
    rb = sum(mk.ROUT)
    nb = int(0.06 * m.CLOCK / rb)
    bx = ph.breath_noise(nb * rb / m.CLOCK)
    n, edge = len(bx), int(0.035 * ph.FS_N)
    if not out:
        mean = [0.5 - 0.5 * math.cos(math.pi * min(1.0, i / edge)) for i in range(n)]
        loud = [r * min(1.0, (n - 1 - i) / (0.4 * n)) for i, r in enumerate(mean)]
    else:
        mean = [0.5 - 0.5 * math.cos(math.pi * min(1.0, (n - 1 - i) / n)) for i in range(n)]
        loud = [0.5 * f * min(1.0, i / (0.2 * n)) for i, f in enumerate(mean)]
    target = [(e - 1) + mk.SCALE * v * a for v, e, a in zip(bx, mean, loud)]
    bits = mk.segment_bits(shape, target, nb, exact=True, final=out, fs=ph.FS_N)
    return {"chunks": mk.chunks(bits), "noise": (ph.FS_N, [v * a for v, a in zip(bx, loud)])}


def cts(text):
    """English text to AL2 allophone labels (the CTS256A-AL2 emulator)"""
    r = subprocess.run([os.path.join(ROOT, "build", "cts256"), "-n"], input=text + "\n", capture_output=True,
                       text=True, timeout=60)
    for ln in r.stdout.splitlines():
        t = ln.split()
        if t and all(w in LABELS for w in t):
            return t
    raise RuntimeError(f"cts256: no allophones for {text!r}: {r.stdout!r}")


def play_of(labels, plays):
    out = []
    for lab in labels:
        for key, n in plays[LABELS.index(lab)]:
            if key is None:
                out += ph.silence(n)
            else:
                out += [(key, 0)] * n
    return out


def render(tl, path, over=20):
    ev = [(int(a), int(b)) for a, b in (ln.split() for ln in open(tl))]
    total = ev[-1][0] + int(0.1 * m.CLOCK)
    m.wav(path, m.tv(m.averaged(ev), total, over), 12000)


def main():
    shape, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    data, plays = build(shape, os.path.join(ROOT, "build", f"al2_{VARIANT}.cache"))
    play, labels_all = [("BI", 0)], []
    for j, text in enumerate(SENTENCES):
        labels = cts(text)
        labels_all += labels
        print(f"{text}  ->  {' '.join(labels)}")
        play += play_of(labels, plays)
    play.append(("BO", 0))
    periods = {k: d["chunks"] for k, d in data.items()}
    used = sum(len(periods[k]) + 1 for k in periods)
    print(f"AL2: {sum(1 for k in periods if k[0] == 'V')} periods, {sum(1 for k in periods if k[0] == 'N')} noises, "
          f"{used} bytes of sound; play list {len(play)} entries")
    tl = os.path.join(out, "al2.tl")
    mk.timeline(periods, play, tl, final="BO")
    render(tl, os.path.join(out, "al2_real_tv.wav"))
    # the reference: the SP0256 emulator itself, the same allophones
    subprocess.run([os.path.join(ROOT, "build", "sp0256"), "-mAL2", "-i-", "-w" + os.path.join(out, "al2_sp0256.wav")],
                   input=" ".join(labels_all) + "\n", capture_output=True, text=True, timeout=120)


if __name__ == "__main__":
    main()
