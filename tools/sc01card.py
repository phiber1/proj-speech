#!/usr/bin/env python3
"""sc01card.py: the Votrax SC-01's voice in our one-bit form (the first step:
the codebook's periods encoded, and lines played as the MC-10 would play
them, through the player's model).

  python3 tools/sc01card.py SHAPE SETTINGS PERIODS MAP OUTDIR LOG [LOG...]

  SETTINGS  the codebook's entries, one setting a line (sc01sim -p's input)
  PERIODS   sc01sim -p's output: each entry's period (40 kHz), line for line
  MAP       sc01vq's map (its entries: SETTINGS' set)
  LOG       sc01sim -m MAP -l logs of lines to play (each period's setting,
            already its codebook entry): rendered to OUTDIR/<log name>.wav

Each entry's period is played whole, once per pitch period, its length
(in the player's 37-cycle chunks, with the control routine's 111 cycles)
the nearest to the chip's own; encoded as the AL2's periods were (placed
where the control routine's bits do least harm, polished as a loop), at
20 kHz.  The level: the AL2's "limit" (the median voiced period at 0.2 rms,
a soft knee above half scale).  Silent periods (no voice or noise, or the
stop's closure fully on: the chip's output muted) play the idle chunk.

Public domain (Unlicense)."""
import math
import multiprocessing
import os
import pickle
import sys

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
LEVEL = 0.2


def entries(settings_path, periods_path, map_path):
    """[(setting, period samples at 40 kHz)]: the codebook, each period with
    the setting it was made from (SETTINGS: sc01sim -p's input, line for line)"""
    keys = [tuple(map(int, ln.split())) for ln in open(settings_path) if ln.strip()]
    pers = [list(map(float, ln.split()[1:])) for ln in open(periods_path)]
    assert len(keys) == len(pers)
    assert set(keys) == {tuple(map(int, ln.split("->")[1].split()[:7])) for ln in open(map_path)}
    return list(zip(keys, pers))


def selfcheck(ents, settings):
    """each period really is its setting's: three of them made again by the
    simulator from their settings, compared"""
    import subprocess
    import tempfile
    sim = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "sc01sim")
    rom = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "votrax-sc01a-vhdl", "rtl", "sc01_rom.vhd")
    pick = [0, len(ents) // 2, len(ents) - 1]
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "s.txt"), "w").write("".join(" ".join(map(str, ents[i][0])) + "\n" for i in pick))
        subprocess.run([sim, "-p", os.path.join(d, "s.txt"), rom, os.path.join(d, "p.txt")], check=True, capture_output=True)
        again = [list(map(float, ln.split()[1:])) for ln in open(os.path.join(d, "p.txt"))]
    for i, p in zip(pick, again):
        q = ents[i][1]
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


def targets(ents):
    """each entry: (bytes, a maker of its period at any length): emphasized, leveled"""
    out = []
    hs = [harmonics(p) for _, p in ents]
    # (the level: from the voiced periods at the encoder's rate)
    rms = []
    for (s, p), h in zip(ents, hs):
        if s[0] > 0 and s[1] == 0:
            y = al2.emph(resample(h, len(p) // 2))
            rms.append(math.sqrt(sum(v * v for v in y) / len(y)))
    g = LEVEL / sorted(rms)[len(rms) // 2]
    for (s, p), h in zip(ents, hs):
        cycles = len(p) / CHIP_FS * m.CLOCK
        nb = round((cycles - mk.CTL) / sum(mk.ROUT))
        out.append((nb, h, g))
    return out


def maker(h, g):
    def make(n):
        y = al2.emph(resample(h, n))
        return [math.tanh(v * g) if abs(v * g) > 0.5 else v * g for v in y]
    return make


def encode(item):
    i, (nb, h, g) = item
    mk.NBYTES = nb
    bits = mk.steady_bits(SHAPE, maker(h, g), 1.0, key=f"E{i:03d}")[0]
    return i, {"chunks": mk.chunks(bits), "nbytes": nb}


def main():
    global SHAPE
    SHAPE, settings, periods, mapp, out = sys.argv[1:6]
    logs = sys.argv[6:]
    os.makedirs(out, exist_ok=True)
    ents = entries(settings, periods, mapp)
    selfcheck(ents, settings)
    tg = targets(ents)
    cache = os.path.join(out, "sc01card.cache")
    data = pickle.load(open(cache, "rb")) if os.path.exists(cache) else {}
    todo = [(i, t) for i, t in enumerate(tg) if i not in data]
    if todo:
        with multiprocessing.get_context("fork").Pool(int(os.environ.get("SC01_JOBS", "8"))) as pool:
            for i, d in pool.imap_unordered(encode, todo):
                data[i] = d
                pickle.dump(data, open(cache, "wb"))
                print(f"  E{i:03d}: {len(d['chunks'])} bytes ({len(data)}/{len(tg)})", file=sys.stderr)
    if "--" not in data:
        mk.NBYTES = 228
        data["--"] = {"chunks": mk.chunks(mk.steady_bits(SHAPE, None)[0])}
        pickle.dump(data, open(cache, "wb"))
    total = sum(len(d["chunks"]) + 1 for k, d in data.items() if k != "--")
    print(f"codebook: {len(ents)} periods, {total} bytes ({total / 1024:.1f} KB)")
    index = {s: i for i, (s, _) in enumerate(ents)}
    sounds = {f"E{i:03d}" if i != "--" else "--": d["chunks"] for i, d in data.items()}
    idle = len(data["--"]["chunks"]) * sum(mk.ROUT) + mk.CTL
    for logp in logs:
        play, missing = [], 0
        lag = 0.0                                      # (the chip's time minus ours, in cycles: silences make it up)
        for ln in open(logp):
            p = ln.split()
            s = tuple(map(int, p[2:9]))
            L = int(p[10])
            lag += L / CHIP_FS * m.CLOCK
            muted = int(p[9]) >= 28                    # (the closure fully on: the chip's output silent)
            if not (s[0] == 0 and s[1] == 0) and not muted and s not in index:
                s = nearest(s, ents)                   # (a setting the codebook never saw: its nearest entry)
                missing += 1
            if s[0] == 0 and s[1] == 0 or muted:
                while lag >= idle / 2:                 # (silence: idle entries, as many as keep us in step)
                    play.append(("--", 0))
                    lag -= idle
                continue
            k = index[s]
            play.append((f"E{k:03d}", 0))
            lag -= len(data[k]["chunks"]) * sum(mk.ROUT) + mk.CTL
        name = os.path.splitext(os.path.basename(logp))[0]
        tl = os.path.join(out, name + ".tl")
        mk.timeline(sounds, play, tl)
        al2.render(tl, os.path.join(out, name + ".wav"))
        print(f"{name}: {len(play)} entries ({missing} periods not in the codebook's map: their nearest entry)")


if __name__ == "__main__":
    main()
