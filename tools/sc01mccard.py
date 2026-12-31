#!/usr/bin/env python3
"""sc01mccard.py: the Votrax SC-01's voice for the card (SPEAK's Votrax
build): the codebook's encoded periods (sc01card.py's cache, the voice of
listen/112: the grid control routine, long idle, 10 ms glides) in flash
banks 6-15, the INSTALL and VERIFY for them, the tables SPEAK's Votrax
build keeps in the player's page tails, and the play-list builder's
reference (plays()): the 6803's, integer for integer.

  SPEECH_CTL=grid python3 tools/sc01mccard.py SHAPE CACHE OUTDIR CARDDIR

CACHE: sc01card.py's (build/sc01cardG/sc01card.cache).  OUTDIR gets the
includes (vdata.inc, vramsounds.inc) and the glides' cache; CARDDIR the
card files.

The play list from a line's periods (sc01card.py's way, in integers): the
line kept in step with the chip's own time (lag, in 1/16 cycles; a chip
sample is 358 of them, 894886.25 / 40000 x 16); a silent period (no sound,
or a stop's closure latched) plays nothing, and the pause before a sound
is played when the sound comes, as long idle entries (the last started
part way in); a noisy entry's four periods in turn; an entry with an onset
period plays it after a silence (or first).

Public domain (Unlicense)."""
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sc01card as sc                               # noqa: E402  (its rate, 20 kHz; banked.use())
import al2card                                      # noqa: E402  (INSTALL, VERIFY, DECB)
import banked                                       # noqa: E402
import bridges                                      # noqa: E402
import mktest as mk                                 # noqa: E402
import sc01mc                                       # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BANKS = list(range(6, 16))      # (the voice: 80 KB; bank 6 free, the guide says, as 7-15)
SIGNATURE = b"SC01 VOICE V1\0\0\0"
END_SIG = b"SC01 VOICE END\0\0"  # (the last bank's last 16 bytes: the AL2's INSTALL, writing 7-15, overwrites it;
                                 #  SPEAK checks both, or it would take bank 6's signature alone for the voice)
LONG = 2400                     # (the long idle: SC01_LONG_IDLE's)
GLIDE_MS = 10.0
CYC16 = 358                     # (a chip sample in 1/16 cycles)
RAM_BASE = 0x5300               # (the RAM sounds: the long idle and the glides)
SPLIT = sc01mc.COL              # (a slot table's rows in one page tail: slots past it in the second)


def entries():
    return [tuple(map(int, ln.split())) for ln in open(os.path.join(ROOT, "data", "sc01", "entries.txt")) if ln.strip()]


def name(i, v):
    return f"e{i}{'o' if v == 'o' else 'v' + str(v)}"


def voice(cache):
    """the sounds ({name: chunks}), each entry's variants' count, the onsets"""
    data = pickle.load(open(cache, "rb"))
    ents = entries()
    nvar = {i: (4 if e[1] > 0 else 1) for i, e in enumerate(ents)}
    ons = sorted(i for (i, v) in (k for k in data if k != "--") if v == "o")
    sounds = {}
    for i in range(len(ents)):
        for v in range(nvar[i]):
            sounds[name(i, v)] = data[(i, v)]["chunks"]
    for i in ons:
        sounds[name(i, "o")] = data[(i, "o")]["chunks"]
    return sounds, nvar, ons


def slots(nvar, ons):
    """the sounds in slot order: each entry's variants, then the onsets"""
    out = []
    for i in sorted(nvar):
        out += [name(i, v) for v in range(nvar[i])]
    out += [name(i, "o") for i in ons]
    return out


def ram_sounds(shape, out):
    """the glides (cached: encoding them takes a while) and the long idle"""
    path = os.path.join(out, "glides.cache")
    if os.path.exists(path):
        gi, go = pickle.load(open(path, "rb"))
    else:
        gi, go = bridges.glide(shape, GLIDE_MS, True), bridges.glide(shape, GLIDE_MS, False)
        pickle.dump((gi, go), open(path, "wb"))
    ram = {"--L": [mk.IDLE] * LONG, "GI": gi, "GO": go}
    where, a = {}, RAM_BASE
    for n in ("--L", "GI", "GO"):
        where[n] = (BANKS[0], a)
        a += len(ram[n]) + 1
    assert a <= 0x6000, f"sc01mccard: the RAM sounds end at ${a:04X}"
    return ram, where


def plays(records, sounds, nvar, ons):
    """the play list for a line's periods [(code, L)] (code: the entry, or
    $FF silent; L: samples): [(name, skip)], GI first, GO last"""
    rb, ctl = sum(mk.ROUT), mk.CTL
    full16 = (LONG * rb + ctl) * 16
    play, lag, turn = [("GI", 0)], 0, {}

    def pause(c16):
        done = 0
        while c16 - done >= full16:
            play.append(("--L", 0))
            done += full16
        k = (c16 - done - ctl * 16 + rb * 8) // (rb * 16)
        if k >= 1:
            play.append(("--L", LONG - k))
            done += (k * rb + ctl) * 16
        return done
    for code, L in records:
        lag += L * CYC16
        if code == 0xFF:
            continue
        here = L * CYC16
        if lag - here > (ctl + rb) * 16:
            lag -= pause(lag - here)
        i = code
        if i in ons and play[-1][0] in ("GI", "--L"):
            nm = name(i, "o")
        else:
            nm = name(i, turn.get(i, 0) % nvar[i])
            if nvar[i] > 1:
                turn[i] = turn.get(i, 0) + 1
        play.append((nm, 0))
        lag -= (len(sounds[nm]) * rb + ctl) * 16
    if lag > (ctl + rb) * 16:
        pause(lag)
    play.append(("GO", 0))
    return play


def records(log, ents):
    """sc01ctl's log to the 6803's records: (the entry or $FF, L)"""
    idx = {e: i for i, e in enumerate(ents)}
    out = []
    for n, ph, va, fa, fc, f1, f2, f2q, f3, L, latch in log:
        code = idx[(va, fa, fc, f1, f2, f2q, f3)] if (va or fa) and not latch else 0xFF
        out.append((code, L))
    return out


def tables(sounds, nvar, ons, where):
    """the builder's columns: per entry its flags (bit 7 noisy: four
    variants), first slot (hi, lo) and onset slot (in the second half's
    rows, or $FF); per slot (two halves of SPLIT rows) its bank, address
    and chunks - 256; and the noisy entries' turns (RAM)"""
    order = slots(nvar, ons)
    first, k = {}, 0
    for i in sorted(nvar):
        first[i] = k
        k += nvar[i]
    ons_slot = {i: order.index(name(i, "o")) for i in ons}
    n = len(nvar)
    cols = [("v_bflag", [0x80 if nvar[i] > 1 else 0 for i in range(n)]),
            ("v_bfh", [first[i] >> 8 for i in range(n)]),
            ("v_bfl", [first[i] & 255 for i in range(n)]),
            ("v_bons", [ons_slot[i] - SPLIT if i in ons else 0xFF for i in range(n)])]
    assert all(ons_slot[i] >= SPLIT for i in ons)
    for h, part in (("a", order[:SPLIT]), ("b", order[SPLIT:])):
        assert len(part) <= SPLIT
        cols.append((f"v_s{h}bank", [where[nm][0] for nm in part]))
        cols.append((f"v_s{h}hi", [where[nm][1] >> 8 for nm in part]))
        cols.append((f"v_s{h}lo", [where[nm][1] & 255 for nm in part]))
        assert all(256 <= len(sounds[nm]) < 512 for nm in part)
        cols.append((f"v_s{h}len", [len(sounds[nm]) - 256 for nm in part]))
    cols.append(("v_bturn", [0] * n))
    return cols


def main():
    shape, cache, out, card = sys.argv[1:5]
    assert banked.GRID, "sc01mccard: the Votrax voice is the grid control routine's (SPEECH_CTL=grid)"
    os.makedirs(out, exist_ok=True)
    os.makedirs(card, exist_ok=True)
    banked.BANKS[:] = BANKS
    banked.SIGNATURE = SIGNATURE
    sounds, nvar, ons = voice(cache)
    where = banked.pack(dict(sorted(sounds.items())))
    ram, ram_where = ram_sounds(shape, out)
    imgs = banked.images(sounds, where)
    assert all(v == 0xFF for v in imgs[BANKS[-1]][-16:]), "sc01mccard: no room for the end signature"
    imgs[BANKS[-1]][-16:] = END_SIG
    for b, img in imgs.items():
        al2card.decb(os.path.join(card, f"VOICE{b}.BIN"), 0x5000, bytes(img))
    used = sum(len(c) + 1 for c in sounds.values())
    print(f"voice: {len(sounds)} sounds, {used} bytes in banks {BANKS[0]}-{BANKS[-1]} ({len(BANKS) * 8192} bytes)")
    # INSTALL and VERIFY for banks 6-15
    inst = al2card.INSTALL.replace("SP0256-AL2 VOICE INSTALLER", "VOTRAX SC-01 VOICE INSTALLER").replace("{OTHER}", "SP0256-AL2")
    # (no SAYAL2 in this package: line 400, where "already installed" goes too, says how to speak)
    sp = 'PRINT "TO TYPE AND HEAR: RUNM";CHR$(34);"SPEAK";CHR$(34)'
    for a, b in (('400 PRINT "TO HEAR IT: RUNM";CHR$(34);"SAYAL2";CHR$(34)\n410 ' + sp + "\n", "400 " + sp + "\n"),
                 ("BANKS 7-15", "BANKS 6-15"), ("FOR B=7 TO 15", "FOR B=6 TO 15"), ("IF N=9 THEN", "IF N=10 THEN"),
                 ("(BANKS 0-6 ARE NEVER TOUCHED.)", "(BANKS 0-5 ARE NEVER TOUCHED.)")):
        assert a in inst, a
        inst = inst.replace(a, b)
    open(os.path.join(card, "INSTALL.BAS"), "w", newline="\r\n").write(inst)
    al2card.verify_asm(os.path.join(out, "verify.asm"), [al2card.fletcher(bytes(imgs[b])) for b in BANKS], first=BANKS[0],
                       olds=[("SP0256-AL2 1.0/1.1", 2, al2card.AL2_1X), ("SP0256-AL2 2.0", 2, al2card.AL2_2_0)])
    import subprocess
    subprocess.run(["asl", "-q", "-L", "-U", "verify.asm"], cwd=out, check=True)
    subprocess.run([os.path.join(ROOT, "build", "p2decb"), os.path.join(out, "verify.p"),
                    os.path.join(card, "VERIFY.BIN"), "8000", "8000-81FF"], check=True, capture_output=True)
    # the page tails: the control logic's tables, the builder's
    cols, roots, n = sc01mc.data()
    cols += tables(sounds, nvar, ons, where)
    assert len(cols) <= 64, f"sc01mccard: {len(cols)} columns, 64 page tails"
    open(os.path.join(out, "vdata.inc"), "w").write(sc01mc.asm(cols, roots, n, "tails") + "                org     sp_here\n")
    open(os.path.join(out, "vramsounds.inc"), "w").write("\n".join(al2card.ram_asm(ram, ram_where)) + "\n")
    L = [f"V_LONG          equ     {LONG}",
         f"V_SPLIT         equ     {SPLIT}",
         f"V_CYC16         equ     {CYC16}",
         f"V_RB            equ     {sum(mk.ROUT)}",
         f"V_CTL           equ     {mk.CTL}",
         f"v_gi            fcb     {ram_where['GI'][0]},${ram_where['GI'][1] >> 8:02X},${ram_where['GI'][1] & 255:02X}",
         f"v_go            fcb     {ram_where['GO'][0]},${ram_where['GO'][1] >> 8:02X},${ram_where['GO'][1] & 255:02X}",
         f"V_LONGADDR      equ     ${ram_where['--L'][1]:04X}",
         "v_esig          fcb     " + ",".join(f"${c:02X}" for c in END_SIG),
         f"V_RECS          equ     ${0x6020 + len(cols) * 0x100:04X}          ; (the periods' records: the page tails past the tables')"]
    open(os.path.join(out, "vconst.inc"), "w").write("\n".join(L) + "\n")
    pickle.dump({"sounds": sounds, "nvar": nvar, "ons": ons, "where": where, "ram": ram, "ram_where": ram_where},
                open(os.path.join(out, "voice.pickle"), "wb"))
    print(f"tables: {len(cols)} columns in page tails ({sum(len(b) for _, b in cols)} bytes)")
    # SPEAK.BIN, the Votrax build (src/vsay.asm: the TNT's rules, the control logic, the builder, the player)
    banked.speaker(os.path.join(out, "voice.inc"))
    subprocess.run(["cpp", "-E", "-P", "-w", "-x", "assembler-with-cpp", "-I" + os.path.join(ROOT, "src"),
                    "-I" + os.path.join(ROOT, "build", "tnt"), "-I.", os.path.join(ROOT, "src", "vsay.asm"), "-o", "vsay.s"],
                   cwd=out, check=True)
    subprocess.run(["asl", "-q", "-L", "-U", "vsay.s"], cwd=out, check=True)
    subprocess.run([os.path.join(ROOT, "build", "p2decb"), os.path.join(out, "vsay.p"),
                    os.path.join(card, "SPEAK.BIN"), "0400", "0400-1FFF", f"{RAM_BASE:04X}-5FFF",
                    "6000-A1FF"], check=True, capture_output=True)


if __name__ == "__main__":
    main()
