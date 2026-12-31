#!/usr/bin/env python3
"""sc01ctl.py: the Votrax SC-01's control logic alone (tools/sc01/sc01core.h's
chip_update: no filters, no sound), its settings replaced at every commit by
the nearest codebook entry (data/sc01's tables: sc01sim -n -T), as the MC-10
will run it: each pitch period's settings, length and closure latch, the
lines of sc01sim -l's log (bar its closure counter).

  python3 tools/sc01ctl.py --check PHON.TXT     each line's log against sc01sim -n -T's

PHON.TXT: tntref's output ("line<TAB>phonemes").  Two models, checked
against each other and the simulator: step() one chip update at a time,
and events(): from one event to the next (the 6803's way).

Public domain (Unlicense)."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
NAMES = ("EH3 EH2 EH1 PA0 DT A1 A2 ZH AH2 I3 I2 I1 M N B V CH SH Z AW1 NG AH1 OO1 OO L K J H G F D S "
         "A AY Y1 UH3 AH P O I U Y T R E W AE AE1 AW2 UH2 UH1 UH O2 O1 IU U1 THV TH ER EH E1 AW PA1 STOP").split()
NV = (16, 16, 16, 16, 32, 16, 16)


def rom(path=None):
    """the phoneme ROM (sc01sim's reading of the VHDL): {phone: (f1 va f2 fc f2q f3 fa cld vd closure duration)}"""
    path = path or os.path.join(ROOT, "votrax-sc01a-vhdl", "rtl", "sc01_rom.vhd")
    vals = [int(h, 16) for h in re.findall(r'x"([0-9A-Fa-f]{16})"', open(path).read())]
    assert len(vals) == 64, f"sc01ctl: {len(vals)} ROM words in {path}"

    def bits(v, bs):
        r = 0
        for b in bs:
            r = (r << 1) | ((v >> b) & 1)
        return r
    out = {}
    for v in vals:
        ph = (v >> 56) & 0x3F
        out[ph] = (bits(v, (0, 7, 14, 21)), bits(v, (1, 8, 15, 22)), bits(v, (2, 9, 16, 23)), bits(v, (3, 10, 17, 24)),
                   bits(v, (4, 11, 18, 25)), bits(v, (5, 12, 19, 26)), bits(v, (6, 13, 20, 27)),
                   bits(v, (34, 32, 30, 28)), bits(v, (35, 33, 31, 29)), bits(v, (36,)), bits(~v, (37, 38, 39, 40, 41, 42, 43)))
    return out


def codebook():
    ents = [tuple(map(int, ln.split())) for ln in open(os.path.join(ROOT, "data", "sc01", "entries.txt")) if ln.strip()]
    rows = [list(map(int, ln.split())) for ln in open(os.path.join(ROOT, "data", "sc01", "tables.txt")) if ln.strip()]
    assert [len(r) for r in rows] == list(NV)
    return ents, rows


class Nearest:
    """the nearest entry by the tables (noisy settings among the noisy
    entries only); ties: the first (as sc01sim)"""
    def __init__(self, ents, tabs):
        self.ents, self.tabs = ents, tabs
        self.coord = [[tabs[j][e[j]] for j in range(7)] for e in ents]
        self.memo = {}

    def __call__(self, s):
        if s in self.memo:
            return self.memo[s]
        c = [self.tabs[j][s[j]] for j in range(7)]
        noisy = s[1] > 0
        best, bd = None, None
        for e, ec in zip(self.ents, self.coord):
            if (e[1] > 0) != noisy:
                continue
            d = sum((a - b) ** 2 for a, b in zip(c, ec))
            if bd is None or d < bd:
                best, bd = e, d
        self.memo[s] = best
        return best


def run(phones, R, near, infl=0, tail=None):
    """sc01sim's main loop (its -n -T remap), one chip update at a time:
    the log, [(sample, phone, va fa fc f1 f2 f2q f3, length, latch)]"""
    st = dict(phone=0x3F, ar=True, phonetick=0, ticks=0, uc=0, pitch=0, closure=True)
    cur = dict(fa=0, fc=0, va=0, f1=0, f2=0, f2q=0, f3=0)
    filt = dict(fa=0, fc=0, va=0, f1=0, f2=0, f2q=0, f3=0)
    p = {}

    def commit_phone(ph):
        f1, va, f2, fc, f2q, f3, fa, cld, vd, clo, dur = R[ph]
        p.update(f1=f1, va=va, f2=f2, fc=fc, f2q=f2q, f3=f3, fa=fa, cld=cld, vd=vd, closure=clo, duration=dur,
                 pause=ph in (0x03, 0x3E))
        st["phonetick"] = st["ticks"] = 0
        if vd == 0:
            st["closure"] = bool(clo)

    def interp(k, target):
        cur[k] = (cur[k] - (cur[k] >> 3) + (target << 1)) & 0xFF

    def filters_commit():
        filt.update(fa=cur["fa"] >> 4, fc=cur["fc"] >> 4, va=cur["va"] >> 4, f1=cur["f1"] >> 4, f2=cur["f2"] >> 3,
                    f2q=cur["f2q"] >> 4, f3=cur["f3"] >> 4)
        if filt["va"] or filt["fa"]:
            e = near((filt["va"], filt["fa"], filt["fc"], filt["f1"], filt["f2"], filt["f2q"], filt["f3"]))
            filt.update(zip(("va", "fa", "fc", "f1", "f2", "f2q", "f3"), e))

    commit_phone(0x3F)
    phones = list(phones) + [0x3F]
    nxt, n, last, out, stop_at = 0, 0, 0, [], None
    tail = int(720000 / 18 * 0.3) if tail is None else tail
    cur_ph = 0x3F
    count = 0
    while stop_at is None or n < stop_at:
        if st["ar"] and nxt < len(phones):
            st["phone"] = phones[nxt]
            st["ar"] = False
            commit_phone(phones[nxt])
            cur_ph = phones[nxt]
            nxt += 1
            if nxt == len(phones):
                stop_at = n + tail
        count += 1
        committed = False
        if count & 1:
            # (chip_update)
            if st["ticks"] != 0x10:
                st["phonetick"] += 1
                if st["phonetick"] == ((p["duration"] << 2) | 1):
                    st["phonetick"] = 0
                    st["ticks"] += 1
                    if st["ticks"] == p["vd"]:
                        st["closure"] = bool(p["closure"])
            else:
                st["ar"] = True
            st["uc"] += 1
            if st["uc"] == 0x30:
                st["uc"] = 0
            t625 = not (st["uc"] & 0xF)
            t208 = st["uc"] == 0x28
            if t208 and (not p["pause"] or not (filt["fa"] or filt["va"])):
                for k in ("f1", "f2", "f2q", "f3"):
                    interp(k, p[k])
            if t625:
                if st["ticks"] >= p["vd"]:
                    interp("fa", p["fa"])
                    interp("fc", p["fc"])
                if st["ticks"] >= p["cld"]:
                    interp("va", p["va"])
            st["pitch"] = (st["pitch"] + 1) & 0xFF
            if st["pitch"] == ((0xE0 ^ (infl << 5) ^ (filt["f1"] << 1)) + 2) & 0xFF:
                st["pitch"] = 0
            if (st["pitch"] & 0xF9) == 0x08:
                filters_commit()
                if st["pitch"] == 0x08:
                    committed = True
        if committed:
            out.append((n, NAMES[cur_ph], filt["va"], filt["fa"], filt["fc"], filt["f1"], filt["f2"], filt["f2q"], filt["f3"],
                        n - last, 1 if st["closure"] else 0))
            last = n
        n += 1
    return out


def events(phones, R, near, infl=0, tail=None):
    """run()'s log, stepped from event to event as the 6803 does: between
    events only the counters move.  Events: a phoneme tick (phonetick at
    its duration), the update counter at 0, 16, 32 (fa fc va glide) or 40
    (the formants), and the pitch at 8, 10, 12, 14 (the commits) or its wrap"""
    phones = list(phones) + [0x3F]
    tail = int(720000 / 18 * 0.3) if tail is None else tail
    cur = [0] * 7                                   # (va fa fc f1 f2 f2q f3: 8 bits each)
    filt = [0] * 7
    out = []
    k = 0                                           # (the update: at sample 2k)
    phonetick = ticks = uc = pitch = 0
    nxt, last, stop_at = 0, 0, None
    closure = True
    ar = True
    p = None

    def load(ph):
        nonlocal p, phonetick, ticks, closure
        f1, va, f2, fc, f2q, f3, fa, cld, vd, clo, dur = R[ph]
        p = dict(t=(va, fa, fc, f1, f2, f2q, f3), cld=cld, vd=vd, clo=bool(clo), D=(dur << 2) | 1, pause=ph in (0x03, 0x3E), ph=ph)
        phonetick = ticks = 0
        if vd == 0:
            closure = p["clo"]
    load(0x3F)
    p["ph"] = 0x3F

    def interp(j):
        cur[j] = (cur[j] - (cur[j] >> 3) + (p["t"][j] << 1)) & 0xFF

    def commit():
        filt[:] = [cur[0] >> 4, cur[1] >> 4, cur[2] >> 4, cur[3] >> 4, cur[4] >> 3, cur[5] >> 4, cur[6] >> 4]
        if filt[0] or filt[1]:
            filt[:] = near(tuple(filt))
    while True:
        # (before the update at sample 2k: a phoneme written if the chip asked for one; sc01sim
        # writes it at the sample after the update that raised A/R, or at sample 0)
        if ar and nxt < len(phones):
            load(phones[nxt])
            ar = False
            nxt += 1
            if nxt == len(phones):
                stop_at = (2 * k - 1 if k else 0) + tail
        if stop_at is not None and 2 * k >= stop_at:
            break
        # (how many updates until something happens, this one included: 1 = this one)
        steps = []
        if ticks != 0x10:
            steps.append(p["D"] - phonetick)        # (the update where phonetick reaches D)
        else:
            steps.append(1)
        u = (uc + 1) % 0x30
        steps.append(min(((t - uc - 1) % 0x30) + 1 for t in (0, 16, 32, 40)))
        W = ((0xE0 ^ (infl << 5) ^ (filt[3] << 1)) + 2) & 0xFF
        steps.append(min(((t - pitch - 1) % 0x100) + 1 for t in (8, 10, 12, 14, W)))
        if stop_at is not None:
            steps.append(max(1, (stop_at - 2 * k + 1) // 2))
        s = min(steps)
        # (s - 1 quiet updates, then the event's)
        if s > 1:
            q = s - 1
            if ticks != 0x10:
                phonetick += q
            uc = (uc + q) % 0x30
            pitch = (pitch + q) & 0xFF
            k += q
        # (the update itself, in chip_update's order)
        if ticks != 0x10:
            phonetick += 1
            if phonetick == p["D"]:
                phonetick = 0
                ticks += 1
                if ticks == p["vd"]:
                    closure = p["clo"]
        else:
            ar = True
        uc = (uc + 1) % 0x30
        if uc == 0x28 and (not p["pause"] or not (filt[1] or filt[0])):
            for j in (3, 4, 5, 6):
                interp(j)
        if not (uc & 0xF):
            if ticks >= p["vd"]:
                interp(1)
                interp(2)
            if ticks >= p["cld"]:
                interp(0)
        pitch = (pitch + 1) & 0xFF
        if pitch == W:
            pitch = 0
        committed = False
        if (pitch & 0xF9) == 0x08:
            commit()
            committed = pitch == 0x08
        if committed:
            n = 2 * k
            out.append((n, NAMES[p["ph"]], *filt, n - last, 1 if closure else 0))
            last = n
        k += 1
    return out


def events2(phones, R, near, infl=0, tail=None, stats=None):
    """events(), with the 6803's economies: the phoneme ticks only where they
    matter (vd: the noise's glide and the closure latch; cld: the voice's;
    16: the next phoneme), from one to the next in (T - ticks) x D updates;
    and each event source's own countdown (the update counter's and the
    pitch's recomputed only when theirs fires, or the wrap moves)"""
    phones = list(phones) + [0x3F]
    tail = int(720000 / 18 * 0.3) if tail is None else tail
    left_init = (tail + 1) // 2
    cur, filt = [0] * 7, [0] * 7
    out = []
    uc = pitch = 0
    ticks = 0
    nxt = 0
    stop = False
    left = 0
    plen = 0
    closure, ar = True, True
    p = None
    cph = 0
    W = 0

    def nextT():
        """the next tick that matters, after ticks; and the updates to it"""
        ts = [t for t in (p["vd"], p["cld"], 16) if t > ticks]
        T = min(ts)
        return T, (T - ticks) * p["D"]

    def load(ph):
        nonlocal p, ticks, closure, cph, T
        f1, va, f2, fc, f2q, f3, fa, cld, vd, clo, dur = R[ph]
        p = dict(t=(va, fa, fc, f1, f2, f2q, f3), cld=cld, vd=vd, clo=bool(clo), D=(dur << 2) | 1, pause=ph in (0x03, 0x3E), ph=ph)
        ticks = 0
        if vd == 0:
            closure = p["clo"]
        T, cph = nextT()

    def interp(j):
        cur[j] = (cur[j] - (cur[j] >> 3) + (p["t"][j] << 1)) & 0xFF

    def setw():
        nonlocal W
        W = ((0xE0 ^ (infl << 5) ^ (filt[3] << 1)) + 2) & 0xFF

    def pitch_left():
        return min(((t - pitch - 1) % 0x100) + 1 for t in (8, 10, 12, 14, W))

    def commit():
        filt[:] = [cur[0] >> 4, cur[1] >> 4, cur[2] >> 4, cur[3] >> 4, cur[4] >> 3, cur[5] >> 4, cur[6] >> 4]
        if filt[0] or filt[1]:
            filt[:] = near(tuple(filt))
        setw()
    T = 0
    load(0x3F)
    setw()
    cuc = ((0 - uc - 1) % 0x30) + 1
    cuc = min(((t - uc - 1) % 0x30) + 1 for t in (0, 16, 32, 40))
    cpit = pitch_left()
    nev = 0
    while True:
        if ar and not stop:
            ph = phones[nxt]
            nxt += 1
            if nxt == len(phones):
                stop, left = True, left_init
            ar = False
            load(ph)
        if stop and left == 0:
            break
        # (ticks at 16: the chip asks at the next update, unless no phoneme is left to give)
        cp = (1 if not stop else 1 << 20) if ticks == 16 else cph
        s = min(cp, cuc, cpit, left if stop else 1 << 20)
        nev += 1
        q = s - 1
        uc = (uc + q) % 0x30
        pitch = (pitch + q) & 0xFF
        plen += q
        if stop:
            left -= q
        cph -= s
        cuc -= s
        cpit -= s
        # (the event's update)
        if ticks != 16:
            if cph == 0:
                ticks = T
                if ticks == p["vd"]:
                    closure = p["clo"]
                if ticks != 16:
                    T, cph = nextT()
        else:
            ar = True
        uc = (uc + 1) % 0x30
        if uc == 0x28 and (not p["pause"] or not (filt[1] or filt[0])):
            for j in (3, 4, 5, 6):
                interp(j)
        if not (uc & 0xF):
            if ticks >= p["vd"]:
                interp(1)
                interp(2)
            if ticks >= p["cld"]:
                interp(0)
        if cuc == 0:
            cuc = min(((t - uc - 1) % 0x30) + 1 for t in (0, 16, 32, 40))
        pitch = (pitch + 1) & 0xFF
        oldW = W
        if pitch == W:
            pitch = 0
        refresh = cpit == 0
        if (pitch & 0xF9) == 0x08:
            commit()
            if pitch == 0x08:
                out.append((0, NAMES[p["ph"]], *filt, 2 * plen, 1 if closure else 0))
                plen = 0
            refresh = refresh or W != oldW
        if refresh:
            cpit = pitch_left()
        plen += 1
        if stop:
            left -= 1
    if stats is not None:
        stats.append(nev)
    # (the samples: the lengths summed, as events()'s)
    t, res = 0, []
    for r in out:
        t += r[9]
        res.append((t,) + r[1:])
    return res


def events3(phones, R, near, infl=0, tail=None, stats=None):
    """events2(), the glides batched too: the update counter's ticks change
    only the registers, read only at a commit, and what gates them (the
    phoneme's pause, the filters, the ticks against vd and cld) changes only
    at the other events; so from one of those to the next, each register
    glides as many times as its ticks fall (fa fc va at 0, 16, 32 of 48;
    the formants at 40), a register already at its target's fixed point
    left alone.  The events left: the pitch's (four commits, the wrap) and
    the phoneme ticks that matter.  src/sc01ctl.asm's way"""
    phones = list(phones) + [0x3F]
    tail = int(720000 / 18 * 0.3) if tail is None else tail
    left_init = (tail + 1) // 2
    cur, filt = [0] * 7, [0] * 7
    out = []
    uc = pitch = ticks = nxt = left = plen = cph = W = T = 0
    stop, closure, ar = False, True, True
    p = None

    def nextT():
        T = min(t for t in (p["vd"], p["cld"], 16) if t > ticks)
        return T, (T - ticks) * p["D"]

    def load(ph):
        nonlocal p, ticks, closure, cph, T
        f1, va, f2, fc, f2q, f3, fa, cld, vd, clo, dur = R[ph]
        p = dict(t=(va, fa, fc, f1, f2, f2q, f3), cld=cld, vd=vd, clo=bool(clo), D=(dur << 2) | 1, pause=ph in (0x03, 0x3E), ph=ph)
        ticks = 0
        if vd == 0:
            closure = p["clo"]
        T, cph = nextT()

    def glide(j, n):
        t2 = p["t"][j] << 1
        for _ in range(n):
            if (cur[j] >> 3) == t2:             # (its fixed point: no more change)
                break
            cur[j] = (cur[j] - (cur[j] >> 3) + t2) & 0xFF

    def glides(u0, q):
        """the glides of the q updates after update counter u0 (its ticks at u0+1 .. u0+q)"""
        n625 = (u0 + q) // 16 - u0 // 16
        n208 = (u0 + q + 8) // 48 - (u0 + 8) // 48
        if n208 and (not p["pause"] or not (filt[1] or filt[0])):
            for j in (3, 4, 5, 6):
                glide(j, n208)
        if n625:
            if ticks >= p["vd"]:
                glide(1, n625)
                glide(2, n625)
            if ticks >= p["cld"]:
                glide(0, n625)

    def setw():
        nonlocal W
        W = ((0xE0 ^ (infl << 5) ^ (filt[3] << 1)) + 2) & 0xFF

    def pitch_left():
        return min(((t - pitch - 1) % 0x100) + 1 for t in (8, 10, 12, 14, W))

    def commit():
        filt[:] = [cur[0] >> 4, cur[1] >> 4, cur[2] >> 4, cur[3] >> 4, cur[4] >> 3, cur[5] >> 4, cur[6] >> 4]
        if filt[0] or filt[1]:
            filt[:] = near(tuple(filt))
        setw()
    load(0x3F)
    setw()
    cpit = pitch_left()
    nev = 0
    while True:
        if ar and not stop:
            ph = phones[nxt]
            nxt += 1
            if nxt == len(phones):
                stop, left = True, left_init
            ar = False
            load(ph)
        if stop and left == 0:
            break
        cp = (1 if not stop else 1 << 20) if ticks == 16 else cph
        s = min(cp, cpit, left if stop else 1 << 20)
        nev += 1
        q = s - 1
        glides(uc, q)                           # (the quiet updates' glides)
        uc = (uc + q) % 0x30
        pitch = (pitch + q) & 0xFF
        plen += q
        if stop:
            left -= q
        cph -= s
        cpit -= s
        # (the event's update)
        if ticks != 16:
            if cph == 0:
                ticks = T
                if ticks == p["vd"]:
                    closure = p["clo"]
                if ticks != 16:
                    T, cph = nextT()
        else:
            ar = True
        glides(uc, 1)                           # (this update's own, after its tick)
        uc = (uc + 1) % 0x30
        pitch = (pitch + 1) & 0xFF
        oldW = W
        if pitch == W:
            pitch = 0
        refresh = cpit == 0
        if (pitch & 0xF9) == 0x08:
            commit()
            if pitch == 0x08:
                out.append((0, NAMES[p["ph"]], *filt, 2 * plen, 1 if closure else 0))
                plen = 0
            refresh = refresh or W != oldW
        if refresh:
            cpit = pitch_left()
        plen += 1
        if stop:
            left -= 1
    if stats is not None:
        stats.append(nev)
    t, res = 0, []
    for r in out:
        t += r[9]
        res.append((t,) + r[1:])
    return res


def sim_log(ph_names):
    """sc01sim -n -T's log for the phonemes (its columns as run()'s: the closure counter dropped)"""
    sim = os.path.join(ROOT, "build", "sc01sim")
    romp = os.path.join(ROOT, "votrax-sc01a-vhdl", "rtl", "sc01_rom.vhd")
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([sim, "-n", os.path.join(ROOT, "data", "sc01", "entries.txt"), "-T", os.path.join(ROOT, "data", "sc01", "tables.txt"),
                        "-l", os.path.join(d, "l.log"), romp, os.path.join(d, "o.raw")], input=" ".join(ph_names) + "\n",
                       capture_output=True, text=True, check=True)
        out = []
        for ln in open(os.path.join(d, "l.log")):
            f = ln.split()
            out.append((int(f[0]), f[1]) + tuple(map(int, f[2:9])) + (int(f[10]), int(f[11])))
        return out


def main():
    if sys.argv[1] == "--check":
        R = rom()
        ents, tabs = codebook()
        near = Nearest(ents, tabs)
        bad = total = 0
        for ln in open(sys.argv[2]):
            if "\t" not in ln:
                continue
            text, ph = ln.rstrip("\n").split("\t", 1)
            names = ph.split()
            got = run([NAMES.index(x) for x in names], R, near)
            want = sim_log(names)
            ev = events([NAMES.index(x) for x in names], R, near)
            ev2 = events3([NAMES.index(x) for x in names], R, near)
            if ev2 != ev:
                k = next((i for i in range(min(len(ev), len(ev2))) if ev[i] != ev2[i]), min(len(ev), len(ev2)))
                print(f"{text[:40]!r}: events3() differs from events() at period {k}: {ev2[k] if k < len(ev2) else None} vs {ev[k] if k < len(ev) else None}")
                bad += 1
                total += 1
                continue
            if ev != got:
                k = next((i for i in range(min(len(ev), len(got))) if ev[i] != got[i]), min(len(ev), len(got)))
                print(f"{text[:40]!r}: events() differs from run() at period {k}: {ev[k] if k < len(ev) else None} vs {got[k] if k < len(got) else None}")
                bad += 1
                total += 1
                continue
            total += 1
            if got != want:
                bad += 1
                k = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
                print(f"{text[:40]!r}: {len(got)} periods vs sc01sim's {len(want)}; first difference at {k}:")
                print("   here  ", got[k] if k < len(got) else None)
                print("   sc01sim", want[k] if k < len(want) else None)
        print(f"{total - bad}/{total} lines' logs identical to sc01sim -n -T")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
