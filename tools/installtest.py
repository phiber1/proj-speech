#!/usr/bin/env python3
"""installtest.py: INSTALL.BAS in VMC10, headless, in each case it can meet,
the flash read back after each:

  1. a fresh board (banks 7-15 empty): one question, the voice written
  2. run again: "already installed", nothing written
  3. another program's data in bank 10, the warning answered N: cancelled,
     every bank as it was
  4. the same answered Y: installed, bank 10 now the voice's
  5. a damaged VOICE file on the card: named, nothing written
  6. (--earlier DIR) an earlier version of the voice (DIR's) installed: named
     as one, no warning, one question, the voice written
  7. (--earlier DIR) that, and another program's data in bank 10: the
     warning names bank 10 alone
  8, 9. (--other DIR) the same with the other voice installed (the AL2's,
     the Votrax's: they share banks 7-15): named as that voice

  python3 tools/installtest.py CARDDIR [--earlier DIR] [--other DIR] ...

The banks: the card's VOICE files' (7-15 the AL2's, 6-15 the Votrax's).

Public domain (Unlicense)."""
import os
import re
import subprocess
import sys
import tempfile

VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
BANKS = range(7, 16)            # (main() sets them from the card)


def image(card, b):
    """a VOICEn.BIN's 8K (one DECB segment)"""
    d = open(os.path.join(card, f"VOICE{b}.BIN"), "rb").read()
    n = d[1] << 8 | d[2]
    return d[5:5 + n]


def run(flash, card, steps):
    """INSTALL run headless on the flash image given; the screens after each
    step, and the banks 7-15 at the end"""
    args = [os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"),
            "mcx32sd:" + flash, "sd:" + card, "out:" + tempfile.gettempdir(), "frames:150"]
    for s in steps:
        args += s + ["screen"]
    args += [f"flash:{b * 0x2000:05X},8192" for b in BANKS]
    out = subprocess.run(args, capture_output=True, text=True, timeout=900).stdout
    screens, cur = [], []
    for ln in out.splitlines():
        if ln.startswith("|"):
            cur.append(ln[1:33].rstrip())
            if len(cur) == 16:
                screens.append("\n".join(x for x in cur if x))
                cur = []
    banks = {}
    for mm in re.finditer(r"flash ([0-9A-F]{5}):([0-9A-F ]+)", out):
        banks[int(mm.group(1), 16) // 0x2000] = bytes(int(h, 16) for h in mm.group(2).split())
    return screens, banks


def banks_of(card):
    return sorted(int(f[5:-4]) for f in os.listdir(card) if re.fullmatch(r"VOICE\d+\.BIN", f))


def main():
    global BANKS
    card = sys.argv[1]
    priors, a = [], 2
    while a < len(sys.argv):
        kind = {"--earlier": "AN EARLIER VERSION", "--other": None}[sys.argv[a]]
        priors.append((sys.argv[a + 1], kind))
        a += 2
    BANKS = banks_of(card)
    seed = os.path.join(VMC10, "roms", "mcx32sd_flash.bin")
    base = open(seed, "rb").read()
    imgs = {b: image(card, b) for b in BANKS}
    empty = b"\xff" * 0x2000
    nb = len(BANKS)
    start = ['type:RUN "INSTALL"\n', f"frames:{100 * nb}"]   # (the check: the files loaded, the banks read)
    yes = ["hold:Y,6", f"frames:{300 * nb}"]
    no = ["hold:N,6", "frames:120"]
    bad = 0

    def expect(name, ok, screen):
        nonlocal bad
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print("      " + screen.replace("\n", "\n      "))

    # 1, 2: a fresh board, then INSTALL again in the same session
    scr, banks = run(seed, card, [start, yes, ['type:RUN "INSTALL"\n', "frames:900"]])
    expect(f"fresh: one question, then all {nb} banks written", "THE VOICE IS INSTALLED." in scr[1]
           and "WARNING" not in scr[1] and all(banks[b] == imgs[b] for b in BANKS), scr[1])
    expect("again: 'already installed', nothing asked", "ALREADY INSTALLED" in scr[2]
           and "PRESS Y" not in scr[2], scr[2])
    # 3, 4: another program's data in bank 10
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        other = bytearray(base)
        other[10 * 0x2000:10 * 0x2000 + 16] = b"SOMEONE ELSE'S!!"
        f.write(other)
        path = f.name
    try:
        scr, banks = run(path, card, [start, yes, no])
        expect("other data: the warning names bank 10", "WARNING! BANK(S) 10" in scr[1], scr[1])
        expect("other data, N: cancelled, every bank as it was", "NOTHING WAS CHANGED" in scr[2]
               and all(banks[b] == bytes(other[b * 0x2000:(b + 1) * 0x2000]) for b in BANKS), scr[2])
        scr, banks = run(path, card, [start, yes, yes])
        expect("other data, Y: installed, bank 10 the voice's", "THE VOICE IS INSTALLED." in scr[2]
               and all(banks[b] == imgs[b] for b in BANKS), scr[2])
    finally:
        os.unlink(path)
    # 5: a damaged VOICE file on the card (one byte off): named, nothing written
    import shutil
    bad_card = tempfile.mkdtemp()
    try:
        for f in os.listdir(card):
            shutil.copy(os.path.join(card, f), bad_card)
        v = bytearray(open(os.path.join(bad_card, "VOICE11.BIN"), "rb").read())
        v[5 + 3000] ^= 0x10
        open(os.path.join(bad_card, "VOICE11.BIN"), "wb").write(v)
        scr, banks = run(seed, bad_card, [start, yes])
        expect("a damaged VOICE file: named, nothing changed", "VOICE11.BIN IS DAMAGED" in scr[0]
               and all(banks[b] == empty for b in BANKS), scr[0])
    finally:
        shutil.rmtree(bad_card)
    # 6-9: a voice INSTALL knows installed (an earlier version, or the other voice), then with another
    # program's data in bank 10 too
    for pdir, want in priors:
        pb = banks_of(pdir)
        pimg = {b: image(pdir, b) for b in pb}
        assert any(pimg[b] != imgs.get(b) for b in pb), f"installtest: {pdir}'s voice is this one"
        if want is None:                    # (the other voice: its INSTALL's title names it)
            other = open(os.path.join(pdir, "INSTALL.BAS")).read().split('"')[1].replace(" VOICE INSTALLER", "")
            want = f"THE {other} VOICE IS"
        what = "an earlier version" if want.startswith("AN EARLIER") else f"the {other} voice"
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            prev = bytearray(base)
            for b in pb:
                prev[b * 0x2000:(b + 1) * 0x2000] = pimg[b]
            f.write(prev)
            p6 = f.name
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            mixed = bytearray(prev)
            mixed[10 * 0x2000:10 * 0x2000 + 16] = b"SOMEONE ELSE'S!!"
            f.write(mixed)
            p7 = f.name
        try:
            scr, banks = run(p6, card, [start, yes])
            expect(f"{what} installed ({os.path.basename(pdir.rstrip('/'))}): named, no warning, then installed",
                   want in scr[0] and "WARNING" not in scr[0] + scr[1] and "THE VOICE IS INSTALLED." in scr[1]
                   and all(banks[b] == imgs[b] for b in BANKS), scr[0] + "\n--\n" + scr[1])
            scr, banks = run(p7, card, [start, yes, yes])
            expect(f"{what} and other data: the warning names bank 10 alone",
                   want in scr[0] and re.search(r"WARNING! BANK\(S\) 10\s*$", scr[1], re.M)
                   and "THE VOICE IS INSTALLED." in scr[2] and all(banks[b] == imgs[b] for b in BANKS),
                   scr[0] + "\n--\n" + scr[1] + "\n--\n" + scr[2])
        finally:
            os.unlink(p6)
            os.unlink(p7)
    print("the installer's screen, a fresh board:")
    run_scr, _ = run(seed, card, [start, yes])
    print("      " + run_scr[1].replace("\n", "\n      "))
    assert all(base[b * 0x2000:(b + 1) * 0x2000] == empty for b in BANKS)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
