#!/usr/bin/env python3
"""speaktest.py: SPEAK.BIN (src/say.asm) in VMC10, headless: the voice
installed by INSTALL.BAS, then lines typed at SPEAK's prompt.  Each play
list it builds (caught as it calls speak) is compared byte for byte with
the same plan made here (tools/cts.py's allophones, al2card's records, the
same cuts at pauses), the first line's sound with the model's, and BREAK
must return to BASIC.

  python3 tools/speaktest.py SHAPE BUILDDIR CARDDIR

Public domain (Unlicense)."""
import os
import re
import subprocess
import tempfile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import al2                                          # noqa: E402
import al2card                                      # noqa: E402
import banked                                       # noqa: E402
import cts                                          # noqa: E402
import mktest as mk                                 # noqa: E402

VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
PLIST = 0xA200
CYCLES_A_FRAME = 894886 / 60
LINES = ["Hello, Mark.",
         "It costs $25.99, or 10% off!",
         "Four score and seven years ago our fathers brought forth on this continent a new nation, "
         "conceived in liberty, and so on."]


def symbols(lst):
    out = {}
    for ln in open(lst):
        mm = re.match(r"\s*\d+/\s*([0-9A-F]+) :\s+(?:[0-9A-F]{2}\s+)*(\w+):", ln)
        if mm:
            out.setdefault(mm.group(2), int(mm.group(1), 16))
    return out


def plan(text, recs, most, bi, bo, pend):
    """the play lists SPEAK makes for a line: [[(bank, address)]]"""
    codes = [al2.LABELS.index(lab) for lab in cts.line(text)]
    parts, cp = [], 0
    while cp < len(codes):
        lst, cut, big = [bi], None, None
        while cp < len(codes):
            if pend - (PLIST + 3 * len(lst)) < 3 * most + 3:       # (full: cut at a pause)
                at = big or cut
                if at:
                    cp, n = at
                    lst = lst[:n]
                break
            c = codes[cp]
            cp += 1
            for b, a, cnt in recs[c]:
                lst += [(b, a)] * cnt
            if c <= 4:
                cut = (cp, len(lst))
                if c >= 3:
                    big = (cp, len(lst))
        parts.append(lst + [bo])
    return parts


def main():
    shape, out, card = sys.argv[1:4]
    al2card.SHAPE = shape
    data, plays = al2card.build(os.path.join(out, "al2card.cache"))
    sounds = {k: d["chunks"] for k, d in data.items() if k not in ("GI", "GO")}   # (the glides: RAM)
    if al2.EQ:                                          # (as al2card: SPEAK 2.0's voice in name order)
        sounds = dict(sorted(sounds.items()))
    where = banked.pack(sounds)
    ram, ram_where = al2card.ram_layout(data)          # (the long idle and the glides, in RAM)
    recs, most = al2card.records(plays, data, where, ram_where)
    sounds.update(ram)
    sym = symbols(os.path.join(out, "say.lst"))
    names = {}
    for n, (b, a) in {**where, **ram_where}.items():
        for sk in range(len(sounds[n])):
            names[(b, a + sk)] = (n, sk)
    # (the play list's end: SPEAK's, from BASIC's stack, read once it runs)
    args = [os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"),
            "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "sd:" + card, "out:" + tempfile.gettempdir(),
            "frames:150", 'type:RUN "INSTALL"\n', "frames:900", "hold:Y,6", "frames:2700",
            'type:RUNM"SPEAK"\n', "frames:200", f"mem:{sym['s_pend']:04X},2"]
    pend = int("".join(re.findall(r"mem [0-9A-F]{4}: ([0-9A-F]{2}) ([0-9A-F]{2})",
                                  subprocess.run(args, capture_output=True, text=True).stdout)[0]), 16)
    plans = [plan(t, recs, most, ram_where["GI"], ram_where["GO"], pend) for t in LINES]
    raw = os.path.join(out, "speak.raw")
    for i, parts in enumerate(plans):
        args.append(f"type:{LINES[i]}\n")
        for j, p in enumerate(parts):
            args += [f"bp:{sym['speak']:04X}", f"mem:{PLIST:04X},{3 * len(p)}"]
            if i == 0 and j == 0:
                args.append("audio:" + raw)
            if j == len(parts) - 1:         # (a line's last part: its time; the parts before, straight on)
                cyc = sum((len(sounds[names[e][0]]) - names[e][1]) * sum(mk.ROUT) + mk.CTL for e in p)
                args.append(f"frames:{int(cyc / CYCLES_A_FRAME) + 60}")
    args += ["frames:60", "break:5", "frames:60", "screen"]
    res = subprocess.run(args, capture_output=True, text=True).stdout
    got = []
    for mm in re.finditer(r"bp ([0-9A-F]{4}) (hit|NOT hit)", res):
        got.append(mm.group(2) == "hit")
    dumps = [[int(h, 16) for h in mm.group(1).split()] for mm in re.finditer(r"mem A2[0-9A-F]{2}:([0-9A-F ]+)", res)]
    # (mem prints 48 bytes a line: join each dump's lines)
    joined, k = [], 0
    for parts in plans:
        for p in parts:
            n, b = 3 * len(p), []
            while len(b) < n:
                b += dumps[k]
                k += 1
            joined.append(b[:n])
    bad, k = 0, 0
    for i, parts in enumerate(plans):
        for j, p in enumerate(parts):
            want = [v for b, a in p for v in (b, a >> 8, a & 255)]
            ok = got[k] and joined[k] == want
            bad += not ok
            print(f"line {i + 1} part {j + 1}/{len(parts)}: {len(p)} entries, "
                  f"{'identical' if ok else 'DIFFERENT'}")
            if not ok:
                d = next((x for x in range(len(want)) if joined[k][x:x + 1] != want[x:x + 1]), None)
                print(f"  (caught: {got[k]}; from byte {d}: VMC10 {joined[k][d:d + 12]}, here {want[d:d + 12]})")
            k += 1
    screen = [ln for ln in res.splitlines() if ln.startswith("|")]
    back = any(ln.startswith("|OK") for ln in screen[-6:])
    print("BREAK: back to BASIC" if back else "BREAK: NOT back to BASIC")
    print("\n".join(screen))
    # (the first line's sound against the model's)
    tl = os.path.join(out, "speak.tl")
    mk.timeline(sounds, [names[e] for e in plans[0][0]], tl, final="GO")
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vstest.py"),
                    tl, raw, os.path.join(out, "speak")], check=True)
    sys.exit(1 if bad or not back else 0)


if __name__ == "__main__":
    main()
