#!/usr/bin/env python3
"""vspeaktest.py: SPEAK's Votrax build in VMC10, headless: the voice installed
by its INSTALL, then lines typed at SPEAK's prompt.  Each line's play list
(caught as it calls speak) compared byte for byte with the plan made here
(tntref's phonemes, sc01ctl's control logic, sc01mccard's builder), the
first line's sound with the model's, BREAK back to BASIC; and, the AL2's
voice installed over it (its INSTALL writes banks 7-15), SPEAK must say its
voice isn't there (bank 6's signature is, bank 15's end signature not).

  SPEECH_CTL=grid python3 tools/vspeaktest.py OUTDIR VCARD AL2CARD

Public domain (Unlicense)."""
import os
import pickle
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sc01mccard as vc                             # noqa: E402
import sc01ctl as c                                 # noqa: E402
import mktest as mk                                 # noqa: E402
import al2                                          # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
LINES = ["THIS IS A TEST.", "WELCOME TO THE FUTURE.", "YOU HAVE 3 NEW MESSAGES, AND 12 MORE!",
         "GAME OVER 10."]   # (the last: a pause before nearly every sound; it once overran the records and froze)


def base(card):
    return [os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"),
            "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "sd:" + card, "out:" + tempfile.gettempdir(),
            "frames:150", 'type:RUN "INSTALL"\n', "frames:1000", "hold:Y,6", "frames:3200"]


def screen(out):
    return [ln[1:33].rstrip() for ln in out.splitlines() if ln.startswith("|")]


def main():
    out, vcard, al2card = sys.argv[1:4]
    V = pickle.load(open(os.path.join(out, "voice.pickle"), "rb"))
    where = {**V["where"], **V["ram_where"]}
    lst = open(os.path.join(out, "vsay.lst")).read()
    sp = int(re.search(r"/\s*([0-9A-F]+) :\s+(?:[0-9A-F]{2}\s+)*speak:", lst).group(1), 16)
    R = c.rom()
    ents, tabs = c.codebook()
    near = c.Nearest(ents, tabs)
    # (the plans: the rules' phonemes line after line, as one session, the ROM's state carried)
    ph = subprocess.run([os.path.join(ROOT, "build", "tntref"), os.path.join(ROOT, "build", "tnt", "tnt.rom")],
                        input="".join(t + "\n" for t in LINES), capture_output=True, text=True).stdout.splitlines()
    plays = []
    for ln in ph:
        names = ln.split("\t", 1)[1].split()
        log = c.events3([c.NAMES.index(x) for x in names], R, near)
        plays.append(vc.plays(vc.records(log, ents), V["sounds"], V["nvar"], V["ons"]))
    card = tempfile.mkdtemp()
    for f in os.listdir(vcard):
        shutil.copy(os.path.join(vcard, f), card)
    raw = os.path.join(out, "speak.raw")
    args = base(card) + ['type:RUNM"SPEAK"\n', "frames:200"]
    for i, (t, pl) in enumerate(zip(LINES, plays)):
        args += [f"type:{t}\n", f"bp:{sp:04X}", f"mem:A200,{3 * len(pl)}"]
        if i == 0:
            args.append("audio:" + raw)
        cyc = sum((len({**V["sounds"], **V["ram"]}[n]) - sk) * sum(mk.ROUT) + mk.CTL for n, sk in pl)
        args.append(f"frames:{int(cyc / (894886 / 60)) + 60}")
    args += ["frames:60", "break:5", "frames:60", "screen"]
    res = subprocess.run(args, capture_output=True, text=True, timeout=1800).stdout
    hits = re.findall(r"bp ([0-9A-F]{4}) (hit|NOT hit)", res)
    dumps, cur, want_n = [], [], [3 * len(pl) for pl in plays]
    for mm in re.finditer(r"mem A2[0-9A-F]{2}:([0-9A-F ]+)", res):
        cur += [int(h, 16) for h in mm.group(1).split()]
        if len(cur) >= want_n[len(dumps)]:
            dumps.append(cur[:want_n[len(dumps)]])
            cur = []
            if len(dumps) == len(plays):
                break
    bad = 0
    for i, pl in enumerate(plays):
        want = [v for n, sk in pl for v in (where[n][0], (where[n][1] + sk) >> 8, (where[n][1] + sk) & 255)]
        ok = i < len(hits) and hits[i][1] == "hit" and i < len(dumps) and dumps[i] == want
        bad += not ok
        print(f"line {i + 1}: {len(pl)} entries, {'identical' if ok else 'DIFFERENT'}")
    sc = screen(res)
    back = any(ln.startswith("OK") for ln in sc[-6:])
    print("BREAK: back to BASIC" if back else "BREAK: NOT back to BASIC")
    bad += not back
    # (the first line's sound against the model's: vstest, past SPEAK's lead (the line typed, prepared))
    tl = os.path.join(out, "speak.tl")
    mk.timeline({**V["sounds"], **V["ram"]}, plays[0], tl, final="GO")
    d = open(raw, "rb").read()
    trim = os.path.join(out, "speak_trim.raw")
    lead = 0
    import struct
    x = struct.unpack(f"<{len(d) // 2}h", d)
    while lead < len(x) and abs(x[lead]) < 300:     # (the speech's start: the first loud sample, less 0.3 s)
        lead += 1
    open(trim, "wb").write(d[max(0, lead - int(0.3 * 44100)) * 2:])
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vstest.py"), tl, trim, out],
                       capture_output=True, text=True).stdout.strip().splitlines()[-1]
    print("sound:", r)
    db = float(r.split("differ by ")[1].split(" dB")[0])
    bad += db > -30
    # (the AL2's voice over it: SPEAK must refuse.  The Votrax voice installed, banks 6-15 read back into a
    # flash image; on it, the AL2's card with this SPEAK as VSPEAK.BIN: its INSTALL (every question Y), then VSPEAK)
    seed = open(os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "rb").read()
    o1 = subprocess.run(base(card) + [f"flash:{b * 0x2000:05X},8192" for b in range(6, 16)], capture_output=True,
                        text=True, timeout=900).stdout
    flash = bytearray(seed)
    for mm in re.finditer(r"flash ([0-9A-F]{5}):([0-9A-F ]+)", o1):
        at = int(mm.group(1), 16)
        data = bytes(int(h, 16) for h in mm.group(2).split())
        flash[at:at + len(data)] = data
    assert flash[6 * 0x2000:6 * 0x2000 + 16] == vc.SIGNATURE, "vspeaktest: the Votrax voice wasn't installed"
    fpath = os.path.join(tempfile.mkdtemp(), "flash.bin")
    open(fpath, "wb").write(flash)
    c2 = tempfile.mkdtemp()
    for f in os.listdir(al2card):
        shutil.copy(os.path.join(al2card, f), c2)
    shutil.copy(os.path.join(vcard, "SPEAK.BIN"), os.path.join(c2, "VSPEAK.BIN"))
    a2 = [os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"), "mcx32sd:" + fpath, "sd:" + c2,
          "out:" + tempfile.gettempdir(), "frames:150", 'type:RUN "INSTALL"\n', "frames:900", "hold:Y,6", "frames:120",
          "hold:Y,6", "frames:3000", "screen", 'type:RUNM"VSPEAK"\n', "frames:200", "screen"]
    o2 = subprocess.run(a2, capture_output=True, text=True, timeout=900).stdout
    sc2 = screen(o2)
    installed = any("THE VOICE IS INSTALLED." in ln for ln in sc2)
    refused = any("ISN'T IN THE" in ln for ln in sc2[-16:])
    print("the AL2's voice installed over it: " + ("installed; " if installed else "NOT installed; ") +
          ("SPEAK refuses (its voice isn't there)" if refused else "SPEAK DID NOT refuse"))
    bad += not (installed and refused)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
