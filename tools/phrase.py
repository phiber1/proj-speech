#!/usr/bin/env python3
"""phrase.py: "SPEAK AND SPELL" for the MC-10: S P IY K / AE N D / S P EH L.

A codebook of stored sounds and a play list, played by the page-dispatch
loop (tools/mktest.py's):

  voiced    pitch periods at the formants and loudness each needs (vowels,
            the N's murmur, the L; the glides into and out of consonants,
            stored in steps toward each consonant's place: its "locus")
  noise     the S's hiss (4-8 kHz: made at 24 kHz, above the voice's 6),
            the stops' bursts (P low, K mid with its breath after, D high)
  silence   the stops' closures and the pauses between words

The phrase starts with the S's fade in carrying the speaker's mean up from
rest, and ends with the L's last periods carrying it back (MCPHREAK's
bridges); the end routine after the last sound.

  python3 tools/phrase.py SHAPE build/phrase.asm build/phrase.tl

Writes the program, its timeline, and the ideal (the same sounds and cuts,
no bits: build/phrase_ideal.f32) for tools/vstest.py.

Public domain (Unlicense)."""
import cmath
import math
import os
import random
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m                                   # noqa: E402
import mktest as mk                                 # noqa: E402

# the voiced sounds: formants (Hz) and loudness against a vowel's
VOICED = {"IY": ((270, 2290, 3010), 1.0), "AE": ((660, 1720, 2410), 1.0), "EH": ((530, 1840, 2480), 1.0),
          "N": ((250, 1700, 2600), 0.35), "L": ((360, 1050, 2700), 0.6)}
# where a consonant pulls the formants at its edge (its locus), and how loud
# the voice is there
LOCUS = {"P": ((250, 800, 2200), 0.6), "K": ((270, 2200, 2450), 0.7), "D": ((250, 1700, 2600), 0.6)}
GLIDE = 0.04                    # a glide's seconds (into or out of a consonant, between two voiced sounds)
STEPS = 3                       # ... the steps it's stored in
GRID = 0.05                     # formants this near (a fraction) share a stored period
ONSET = [0.45, 0.75]            # a vowel from silence: its first periods' loudness
FS_N = 24000                    # the noises' sample rate

# the phrase: (kind, ...)
#   noise NAME SECONDS          (a noise segment; the same name again reuses it, shorter by skipping)
#   sil SECONDS
#   voice [(SOUND, SECONDS), ...] FROM TO F0_START F0_END
#       FROM, TO: the consonants either side (their loci), or None
SCRIPT = [("noise", "S", 0.11),
          ("sil", 0.055), ("noise", "P", 0.008),
          ("voice", [("IY", 0.17)], "P", "K", 128, 121),
          ("sil", 0.065), ("noise", "K", 0.06),
          ("sil", 0.06),
          ("voice", [("AE", 0.14), ("N", 0.07)], None, "D", 124, 115),
          ("sil", 0.035), ("noise", "D", 0.01),
          ("sil", 0.09),
          ("noise", "S2", 0.10),        # (its own: the first S carries the bridge up from rest)
          ("sil", 0.055), ("noise", "P", 0.008),
          ("voice", [("EH", 0.12), ("L", 0.12)], "P", None, 127, 108)]
FADE = [0.75, 0.5, 0.3]         # the last periods' loudness
END_N, END_BRIDGE = 2, 0.008    # the last periods as one segment, the speaker's drop to rest in its last 8 ms
S_FADE = 0.02                   # the first S's fade in (the speaker's mean rises with it)

# variants (environment, for comparing what the memory budget costs):
#   PHRASE_HIGH=1      a higher voice: stored periods 191 bytes (125 Hz), pitch x1.2
#   PHRASE_STEPS=N     a glide's stored steps (default 3)
#   PHRASE_RESTRICT=1  the inventory's limits: a sound's loudness only full or soft (0.55),
#                      the S's hiss 40 ms stored, repeated from random places
HIGH = os.environ.get("PHRASE_HIGH") == "1"
STEPS = int(os.environ.get("PHRASE_STEPS", STEPS))
RESTRICT = os.environ.get("PHRASE_RESTRICT") == "1"
BREATH = os.environ.get("PHRASE_BREATH") == "1"     # (generic bridges: a faint breath in before, out after)
BREATH_S = 0.06                 # a breath's seconds
BREATH_AMP = 0.18               # its peak, against a vowel's
BREATH_EDGE = 0.04              # its part where the speaker's mean moves with its loudness
F0X = 1.2 if HIGH else 1.0
if HIGH:
    mk.NBYTES, mk.PRE_MIN, mk.PRE_MAX, mk.F_HI, mk.OPENING = 191, 10, 34, 155, 27
LOOP_S = 0.08                   # (restricted: the hiss's stored loop, seconds: it repeats this often)
IN_S = 0.04                     # (... and the first S's opening piece, the speaker's rise from rest in it)

BASES, NOISE = {}, {}


def lerp(a, b, u):
    return tuple(x + (y - x) * u for x, y in zip(a, b))


def key_of(fm, amp):
    return "V" + "_".join(str(round(math.log(f) / math.log(1 + GRID))) for f in fm) + f"_{round(amp * 20)}"


def formants_of(key):
    p = key[1:].split("_")
    return tuple(round((1 + GRID) ** int(x)) for x in p[:3]), int(p[3]) / 20


def voiced_plan(sounds, frm, to, f0a, f0b, onset, fade):
    """a voiced stretch's pitch periods: (codebook entry, bytes skipped)"""
    keys = []                           # (time, formants, loudness): the stretch's shape
    t = 0.0
    for i, (snd, d) in enumerate(sounds):
        fm, a = VOICED[snd]
        if i == 0 and frm:
            keys.append((0.0, LOCUS[frm][0], LOCUS[frm][1] * a))
            keys.append((min(GLIDE, d / 2), fm, a))
        else:
            keys.append((t + (GLIDE / 2 if i else 0.0), fm, a))
        end = t + d
        if i + 1 < len(sounds):
            keys.append((end - GLIDE / 2, fm, a))
        elif to:
            keys.append((max(t + d / 2, end - GLIDE), fm, a))
            keys.append((end, LOCUS[to][0], LOCUS[to][1] * a))
        else:
            keys.append((end, fm, a))
        t = end
    total = t
    rb = sum(mk.ROUT)
    out, t = [], 0.0
    while t < total:
        f0 = f0a + (f0b - f0a) * t / total
        nb = min(mk.NBYTES, round((m.CLOCK / f0 - mk.CTL) / rb))
        j = max(i for i in range(len(keys)) if keys[i][0] <= t)
        if j + 1 < len(keys) and keys[j + 1][0] > keys[j][0]:
            u = (t - keys[j][0]) / (keys[j + 1][0] - keys[j][0])
            u = (math.floor(u * STEPS) + 0.5) / STEPS if keys[j][1] != keys[j + 1][1] else u
            fm, a = lerp(keys[j][1], keys[j + 1][1], u), keys[j][2] + (keys[j + 1][2] - keys[j][2]) * u
        else:
            fm, a = keys[j][1], keys[j][2]
        if RESTRICT:                    # (full or soft only: against the louder of its neighbors)
            full = max(keys[j][2], keys[min(j + 1, len(keys) - 1)][2])
            a = full if a >= 0.8 * full else 0.55 * full
        out.append([fm, a, mk.NBYTES - nb])
        t += (nb * rb + mk.CTL) / m.CLOCK
    if onset:
        for i, g in enumerate(ONSET):
            out[i][1] *= 0.55 if RESTRICT and g < 0.8 else (1.0 if RESTRICT else g)
    if fade:
        for i, g in enumerate(FADE):
            out[-len(FADE) + i][1] *= 0.55 if RESTRICT else g
    return [(key_of(fm, a), sk) for fm, a, sk in out]


def filtered_noise(n, seed, stages, fs=FS_N):
    """white noise through biquads: stages, [(kind, f, q)], kind 'bp', 'hp', 'lp'"""
    rnd = random.Random(seed)
    x = [rnd.uniform(-1, 1) for _ in range(n)]
    for kind, f, q in stages:
        w = 2 * math.pi * f / fs
        al = math.sin(w) / (2 * q)
        c = math.cos(w)
        if kind == "bp":
            b0, b1, b2 = al, 0, -al
        elif kind == "hp":
            b0, b1, b2 = (1 + c) / 2, -(1 + c), (1 + c) / 2
        else:
            b0, b1, b2 = (1 - c) / 2, 1 - c, (1 - c) / 2
        a0, a1, a2 = 1 + al, -2 * c, 1 - al
        y, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
        for v in x:
            o = (b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) / a0
            x2, x1, y2, y1 = x1, v, y1, o
            y.append(o)
        x = y
    peak = max(abs(v) for v in x)
    return [v / peak for v in x]


def noise(name, secs, fade_in=True, fade_out=True):
    """a noise's samples (at FS_N), peaking at its loudness (a loop's or a
    piece's: without the fades a whole sound has, or it dips at each join)"""
    n = int(secs * FS_N)
    if name.startswith("S"):            # the hiss: 4-8 kHz, steady, faded in and out
        x = filtered_noise(n, 11, [("hp", 4000, 0.7), ("hp", 4000, 0.7), ("lp", 8500, 0.7)])
        env = [min(1.0, i / (0.02 * FS_N) if fade_in else 1.0, (n - 1 - i) / (0.015 * FS_N) if fade_out else 1.0)
               for i in range(n)]
        amp = 0.55
    elif name == "P":                   # a bilabial burst: low, broad, short
        x = filtered_noise(n, 12, [("bp", 900, 0.7)])
        env = [math.exp(-i / (0.003 * FS_N)) for i in range(n)]
        amp = 0.5
    elif name == "K":                   # a velar burst (2 kHz) and the breath after it
        x = filtered_noise(n, 13, [("bp", 2100, 2.0)])
        env = [0.9 * math.exp(-i / (0.004 * FS_N)) + 0.25 * min(1.0, (n - 1 - i) / (0.03 * FS_N)) for i in range(n)]
        amp = 0.55
    else:                               # D: an alveolar burst, high
        x = filtered_noise(n, 14, [("bp", 3800, 1.2)])
        env = [math.exp(-i / (0.0025 * FS_N)) for i in range(n)]
        amp = 0.45
    return [v * e * amp for v, e in zip(x, env)]


def loop_bits(shape, x, nb, reps=5):
    """a noise loop's bits, seamless: x (one loop, at FS_N, its control
    routine's time included) repeated, the loop's pattern (data, the control
    routine's bits) repeated, the bits of the 4th time round (settled)"""
    one = [str(c) for c in mk.ROUT * nb]
    one[-1] = str(mk.CTL_BITS[0][0])
    one += [f"{mk.CTL_BITS[i + 1][0] if i + 1 < len(mk.CTL_BITS) else 7}:{b}" for i, (_, b) in enumerate(mk.CTL_BITS)]
    xx = x * (reps + 1)
    out = subprocess.run([shape, ",".join(one * reps), str(mk.SEARCH), "48", str(mk.SCALE)],
                         input=struct.pack("<%df" % len(xx), *xx), capture_output=True, check=True,
                         env=dict(os.environ, SHAPE_FS=str(FS_N))).stdout
    bits = [b - 48 for b in out]
    return bits[3 * len(one):3 * len(one) + nb * 6]


def into_bits(shape, target, nb, loop_chunks, loop_x):
    """an opening piece's bits (exact scale), planned into the loop that
    follows it: the loop's bits fixed after it"""
    one = [str(c) for c in mk.ROUT * nb]
    one[-1] = str(mk.CTL_BITS[0][0])
    pat = one + [f"{mk.CTL_BITS[i + 1][0] if i + 1 < len(mk.CTL_BITS) else 7}:{b}" for i, (_, b) in enumerate(mk.CTL_BITS)]
    lb = [(c >> (5 - j)) & 1 for c in loop_chunks for j in range(6)]
    lp = [f"{h}:{b}" for h, b in zip(mk.ROUT * len(loop_chunks), lb)]
    pat += lp
    xx = list(target) + [mk.SCALE * v for v in loop_x]
    out = subprocess.run([shape, ",".join(pat), str(mk.SEARCH), "48", "1"],
                         input=struct.pack("<%df" % len(xx), *xx), capture_output=True, check=True,
                         env=dict(os.environ, SHAPE_FS=str(FS_N))).stdout
    return [b - 48 for b in out][:nb * 6]


def breath_noise(secs):
    """a breath: soft noise through a neutral vowel's formants, widened (an
    unvoiced schwa), at FS_N, peaking at BREATH_AMP (no envelope)"""
    n = int(secs * FS_N)
    x = filtered_noise(n, 21, [("bp", 600, 0.8), ("bp", 1300, 0.8), ("lp", 4000, 0.7)])
    y = filtered_noise(n, 22, [("bp", 2400, 1.0)])
    z = [a + 0.5 * b for a, b in zip(x, y)]
    peak = max(abs(v) for v in z)
    return [v / peak * BREATH_AMP for v in z]


def harmonics(base):
    nb = len(base)
    return [sum(x * cmath.exp(-2j * math.pi * q * i / nb) for i, x in enumerate(base)) / nb for q in range(1, nb // 2)]


def voice_samples(entries, nbytes):
    """these periods' voice (codebook entries, cut for their pitch) at 6 kHz,
    as one stretch nbytes long"""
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


def silence(secs):
    """play list entries of silence lasting about secs"""
    rb = sum(mk.ROUT)
    left, out = secs * m.CLOCK, []
    while left >= mk.period_cycles():
        out.append(("--", 0))
        left -= mk.period_cycles()
    nb = round((left - mk.CTL) / rb)
    if nb > 2:
        out.append(("--", mk.NBYTES - nb))
    return out


def ideal(periods, play, path, fs=24000):
    """the play list with no bits, at fs (24 kHz: the S's hiss is above 3 kHz)"""
    P, rb = mk.period_cycles(), sum(mk.ROUT)
    harm = {k: harmonics(b) for k, b in BASES.items()}
    spans, t = [], 0
    for n, sk in play:
        ln = (len(periods[n]) - sk) * rb + mk.CTL
        spans.append((t, t + ln, n, sk * rb))
        t += ln
    step = m.CLOCK / fs
    out, j = [], 0
    for i in range(int(t / step)):
        tc = i * step
        while spans[j][1] <= tc:
            j += 1
        t0, _, n, tau = spans[j]
        tt = tc - t0 + tau
        if n in harm:
            out.append(sum(2 * (Z * cmath.exp(2j * math.pi * q * tt / P)).real for q, Z in enumerate(harm[n], 1)))
        elif n in NOISE:
            nfs, x = NOISE[n]
            k = int(tt / m.CLOCK * nfs)
            out.append(x[k] if k < len(x) else 0.0)
        else:
            out.append(0.0)
    open(path, "wb").write(struct.pack("<%df" % len(out), *out))


def main():
    shape, asm, tl = sys.argv[1:4]
    rb = sum(mk.ROUT)
    periods, play = {}, []
    script = SCRIPT
    if RESTRICT:                        # (the S's: the first piece S_IN, the rest pieces of the loop S)
        script = [("noise", "S_IN" if i == 0 and not BREATH else "S", e[2]) if e[0] == "noise" and e[1].startswith("S")
                  else e for i, e in enumerate(SCRIPT)]
    lengths = {}                        # (each noise's bytes as stored: its first, longest use)
    for e in script:
        if e[0] == "noise" and e[1] not in lengths:
            secs = ((IN_S if e[1] == "S_IN" else LOOP_S) if RESTRICT and e[1].startswith("S")
                    else max(x[2] for x in script if x[0] == "noise" and x[1] == e[1]))
            lengths[e[1]] = int(secs * m.CLOCK / rb)
    mid = (2 * sum(h for h, b in zip(mk.ROUT, f"{mk.IDLE:06b}") if b == "1") - rb) / rb
    if RESTRICT:                        # (the S's loop first: seamless, then S_IN planned into it)
        lengths = dict(sorted(lengths.items(), key=lambda kv: kv[0] != "S"))
    for name, nb in lengths.items():
        if RESTRICT and name == "S":
            per = nb * rb + mk.CTL      # (the loop's cycles, the control routine's bits in them)
            x = noise("S", per / m.CLOCK, fade_in=False, fade_out=False)
            NOISE[name] = (FS_N, x)
            periods[name] = mk.chunks(loop_bits(shape, x, nb))
            continue
        if RESTRICT and name == "S_IN":
            x = noise("S", nb * rb / m.CLOCK, fade_out=False)
            NOISE[name] = (FS_N, x)
            e_in = [0.5 - 0.5 * math.cos(math.pi * min(1.0, i / (S_FADE * FS_N))) for i in range(len(x))]
            target = [(e - 1) + mk.SCALE * v for v, e in zip(x, e_in)]
            periods[name] = mk.chunks(into_bits(shape, target, nb, periods["S"], NOISE["S"][1]))
            continue
        x = noise(name, nb * rb / m.CLOCK)
        NOISE[name] = (FS_N, x)
        if name == script[0][1]:        # (the phrase's first sound: the speaker's mean rises with its fade in)
            e_in = [0.5 - 0.5 * math.cos(math.pi * min(1.0, i / (S_FADE * FS_N))) for i in range(len(x))]
            target = [(e - 1) + mk.SCALE * v for v, e in zip(x, e_in)]
            periods[name] = mk.chunks(mk.segment_bits(shape, target, nb, exact=True, fs=FS_N))
        else:
            periods[name] = mk.chunks(mk.segment_bits(shape, x, nb, fs=FS_N))
    periods["--"] = mk.chunks(mk.steady_bits(shape, None)[0])
    plans = []
    rnd = random.Random(7)
    for i, e in enumerate(script):
        if e[0] == "noise" and RESTRICT and e[1].startswith("S"):
            left = int(e[2] * m.CLOCK / rb)             # (pieces: the first S_IN whole, if it's that;
            if e[1] == "S_IN":                         # ... then the loop from random places)
                play.append(("S_IN", 0))
                left -= lengths["S_IN"] + mk.CTL // rb
            first = e[1] != "S_IN"      # (after silence: the first piece from a random place in
            while left > 10:            # ... the loop; then whole loops, seamless; the last cut)
                take = lengths["S"]
                if first:
                    take = rnd.randrange(lengths["S"] // 3, lengths["S"])
                    first = False
                take = min(left, take)
                play.append(("S", lengths["S"] - take))
                left -= take + mk.CTL // rb
        elif e[0] == "noise":
            play.append((e[1], lengths[e[1]] - int(e[2] * m.CLOCK / rb)))
        elif e[0] == "sil":
            play += silence(e[1])
        else:
            _, sounds, frm, to, f0a, f0b = e
            last = i == len(script) - 1
            plan = voiced_plan(sounds, frm, to, f0a * F0X, f0b * F0X, onset=frm is None, fade=last)
            plans.append(plan)
            play += plan
    for k in dict.fromkeys(k for p in plans for k, _ in p):
        fm, amp = formants_of(k)
        bits = mk.steady_bits(shape, fm, amp, key=k)[0]
        BASES[k] = mk.BASES[k]
        periods[k] = mk.chunks(bits)
    if BREATH:                          # (the breaths: generic bridges, in before and out after)
        nbb = int(BREATH_S * m.CLOCK / rb)
        bx = breath_noise(nbb * rb / m.CLOCK)
        n, edge = len(bx), int(BREATH_EDGE * FS_N)
        rise = [0.5 - 0.5 * math.cos(math.pi * min(1.0, i / edge)) for i in range(n)]
        fall = [0.5 - 0.5 * math.cos(math.pi * min(1.0, (n - 1 - i) / edge)) for i in range(n)]
        # in: loudness and mean rise together, then the breath fades at the middle
        lin = [r * min(1.0, (n - 1 - i) / (0.4 * n)) for i, r in enumerate(rise)]
        NOISE["BI"] = (FS_N, [v * a for v, a in zip(bx, lin)])
        periods["BI"] = mk.chunks(mk.segment_bits(shape, [(r - 1) + mk.SCALE * v * a for v, r, a in zip(bx, rise, lin)],
                                                  nbb, exact=True, fs=FS_N))
        # out: the breath rises at the middle, then loudness and mean fall together
        lout = [f * min(1.0, i / (0.3 * n)) for i, f in enumerate(fall)]
        NOISE["BO"] = (FS_N, [v * a for v, a in zip(bx, lout)])
        periods["BO"] = mk.chunks(mk.segment_bits(shape, [(f - 1) + mk.SCALE * v * a for v, f, a in zip(bx, fall, lout)],
                                                  nbb, exact=True, final=True, fs=FS_N))
        play = [("BI", 0)] + play + [("BO", 0)]
        mk.program(periods, play, asm, tl, final="BO")
        ideal(periods, play, tl.replace(".tl", "_ideal24.f32"))
        used = sum(len(v) + 1 for v in periods.values())
        secs = sum((len(periods[n]) - sk) * rb + mk.CTL for n, sk in play) / m.CLOCK
        print(f"SPEAK AND SPELL (breaths): {secs:.2f} s, {len(play)} entries; {used} bytes of sound")
        return
    # the end: the last periods as one segment, the voice and the speaker's
    # mean falling together in its last 8 ms, the end routine after it
    tail = play[-END_N:]
    nbe = sum(mk.NBYTES - sk for _, sk in tail) + (len(tail) - 1) * mk.CTL // rb
    voice = voice_samples(tail, nbe)
    n, br = len(voice), int(END_BRIDGE * m.FS)
    e_out = [0.5 + 0.5 * math.cos(math.pi * min(1.0, max(0.0, (i - (n - br)) / br))) for i in range(n)]
    v_out = [v * e for v, e in zip(voice, e_out)]
    NOISE["END"] = (m.FS, v_out)
    periods["END"] = mk.chunks(mk.segment_bits(shape, [(e - 1) + mk.SCALE * v for v, e in zip(v_out, e_out)], nbe,
                                               exact=True, final=True))
    play = play[:-END_N] + [("END", 0)]
    mk.program(periods, play, asm, tl, final="END")
    ideal(periods, play, tl.replace(".tl", "_ideal24.f32"))
    used = sum(len(v) + 1 for v in periods.values())
    nv = sum(1 for k in periods if k.startswith("V"))
    secs = sum((len(periods[n]) - sk) * rb + mk.CTL for n, sk in play) / m.CLOCK
    print(f"SPEAK AND SPELL: {secs:.2f} s, {len(play)} entries; {nv} stored periods, "
          f"{len(lengths)} noises; {used} bytes of sound, the play list {2 * len(play)} bytes")


if __name__ == "__main__":
    main()
