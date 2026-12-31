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


def encode(item):
    k, (kind, x) = item
    rb = sum(mk.ROUT)
    if kind == "period":
        bits = mk.steady_bits(SHAPE, lambda n: x[:n], 1.0, key=k)[0]
        return k, {"chunks": mk.chunks(bits), "base": mk.BASES[k]}
    if kind == "loop":
        nb = int(CAP * m.CLOCK / rb)
        return k, {"chunks": mk.chunks(loop_bits(x, nb)), "noise": (m.FS, x), "loop": True}
    nb = int(len(x) / m.FS * m.CLOCK / rb)
    return k, {"chunks": mk.chunks(mk.segment_bits(SHAPE, x, nb, fs=m.FS)), "noise": (m.FS, x)}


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
60 DIM S(15):LOADM "VERIFY":N=0:O=0:O$=""
70 FOR B=7 TO 15
80 F$="VOICE"+MID$(STR$(B),2):LOADM F$
85 POKE 32752,B:EXEC 32896:IF PEEK(32758)<>0 THEN 600
90 POKE 32752,B:EXEC 32768:S(B)=2
100 IF PEEK(32753)=0 THEN S(B)=0:N=N+1
110 IF S(B)=2 AND PEEK(32754)=1 THEN S(B)=1
120 IF S(B)=2 THEN O=O+1:O$=O$+STR$(B)
130 NEXT
140 IF N=9 THEN PRINT "THE VOICE IS ALREADY INSTALLED.":GOTO 400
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


def verify_asm(path, sums):
    """VERIFY.BIN ($8000): bank PEEK(32752) against $5000-$6FFF: at 32753
    0 the same, 1 not; at 32754 1 if the bank is empty (all $FF), 0 if not.
    CHECK ($8080, EXEC 32896): the VOICE file loaded at $5000-$6FFF for bank
    PEEK(32752) against its expected sums (built in): at 32758 0 sound, 1
    damaged (a bad copy on the card would otherwise be written and verified
    against itself)"""
    table = "\n".join(f"                fdb     ${a:04X},${b:04X}" for a, b in sums)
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
                ldab    $7FF0           ; (its bank's expected sums: (bank - 7) x 4)
                subb    #7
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
''' + table + "\n")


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
    where = banked.pack(sounds)
    used = sum(len(c) + 1 for c in sounds.values())
    print(f"voice: {len(sounds)} sounds, {used} bytes in banks {banked.BANKS[0]}-{banked.BANKS[-1]} "
          f"({len(banked.BANKS) * 8192} bytes); play list {len(play)} entries ({3 * len(play)} bytes)")
    for b, img in banked.images(sounds, where, finals={"BO"}).items():
        decb(os.path.join(card, f"VOICE{b}.BIN"), 0x5000, bytes(img))
    open(os.path.join(card, "INSTALL.BAS"), "w", newline="\r\n").write(INSTALL)
    imgs = banked.images(sounds, where, finals={"BO"})
    verify_asm(os.path.join(out, "verify.asm"), [fletcher(bytes(imgs[b])) for b in banked.BANKS])
    subprocess.run(["asl", "-q", "-L", "-U", "verify.asm"], cwd=out, check=True)
    subprocess.run([os.path.join(ROOT, "build", "p2decb"), os.path.join(out, "verify.p"),
                    os.path.join(card, "VERIFY.BIN"), "8000", "8000-80FF"], check=True, capture_output=True)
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
