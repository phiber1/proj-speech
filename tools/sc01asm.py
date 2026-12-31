#!/usr/bin/env python3
"""sc01asm.py: src/sc01ctl.asm (the SC-01's control logic on the 6803)
against tools/sc01ctl.py's events(), in VMC10: each line's phonemes (from
tntref's output), in batches, run headless (src/sc01test.asm), each
period's entry, length and latch read back and compared.

  python3 tools/sc01asm.py PHON.TXT [N]          (N: the first N lines)
  python3 tools/sc01asm.py --bench PHON.TXT [N]  cycles a period, seconds a line

Public domain (Unlicense)."""
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sc01ctl as c                                 # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
RAW = os.path.join(ROOT, "build", "sc01mc", "sc01test.raw")
BATCH = 3
FRAMES = 4000


def expected(names, R, ents, near):
    idx = {e: i for i, e in enumerate(ents)}
    out = []
    for n, ph, va, fa, fc, f1, f2, f2q, f3, L, latch in c.events([c.NAMES.index(x) for x in names], R, near):
        e = idx[(va, fa, fc, f1, f2, f2q, f3)] if (va or fa) else 0xFF
        out.append((e, L, latch))
    return out


def headless(batch, extra):
    data = b"".join(bytes(c.NAMES.index(x) for x in names) + b"\xff" for names in batch) + b"\xfe"
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        return subprocess.run([os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"),
                               "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "out:" + tempfile.gettempdir(),
                               "frames:10", f"load:{RAW},0400", f"load:{path},5000", "pc:0400"] + extra,
                              capture_output=True, text=True, timeout=1200).stdout
    finally:
        os.unlink(path)


def run(batch):
    out = headless(batch, [f"frames:{FRAMES}", "mem:8000,11776"])
    mem = []
    for mm in re.finditer(r"mem [0-9A-F]{4}:([0-9A-F ]+)", out):
        mem += [int(h, 16) for h in mm.group(1).split()]
    if 0xFC not in mem[0::4]:
        return None
    res, cur = [], []
    for k in range(0, len(mem) - 3, 4):
        e, h, l, la = mem[k:k + 4]
        if e == 0xFC:
            break
        if e == 0xFD:
            res.append(cur)
            cur = []
        else:
            cur.append((e, h << 8 | l, la))
    return res


def lines(path, n):
    out = [ln.rstrip("\n").split("\t", 1)[1].split() for ln in open(path) if "\t" in ln]
    return out[:n] if n else out


def main():
    if sys.argv[1] == "--bench":
        ls = lines(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3)[:BATCH]
        out = headless(ls, [f"cprof:{FRAMES}", "mem:8000,16"])
        lst = open(os.path.join(ROOT, "build", "sc01mc", "sc01test.lst")).read()
        spin = int(re.search(r"/\s*([0-9A-F]+) :\s+(?:[0-9A-F]{2}\s+)*spin:", lst).group(1), 16)
        cyc = sum(int(cc) for a, cc in re.findall(r"cprof ([0-9A-F]{4}) (\d+)", out) if 0x0400 <= int(a, 16) < 0x2000 and int(a, 16) != spin)
        R = c.rom(); ents, tabs = c.codebook()
        per = sum(len(expected(x, R, ents, c.Nearest(ents, tabs))) for x in ls)
        print(f"{len(ls)} lines, {per} periods: {cyc} cycles, {cyc / per:.0f} a period, {cyc / len(ls) / 894886:.2f} s a line")
        return
    ls = lines(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    R = c.rom()
    ents, tabs = c.codebook()
    near = c.Nearest(ents, tabs)
    want = [expected(x, R, ents, near) for x in ls]
    batches = [ls[i:i + BATCH] for i in range(0, len(ls), BATCH)]
    with multiprocessing.Pool(8) as pool:
        got = pool.map(run, batches)
    bad = total = 0
    k = 0
    for b, g in zip(batches, got):
        for i in range(len(b)):
            total += 1
            w = want[k]
            k += 1
            r = g[i] if g is not None and i < len(g) else None
            if r != w:
                bad += 1
                if bad <= 4:
                    if r is None:
                        print(f"line {k}: no result (the batch didn't finish?)")
                    else:
                        d = next((j for j in range(min(len(r), len(w))) if r[j] != w[j]), min(len(r), len(w)))
                        print(f"line {k}: {len(r)} periods vs {len(w)}; first difference at {d}: MC-10 {r[d] if d < len(r) else None}, Python {w[d] if d < len(w) else None}")
    print(f"{total - bad}/{total} lines' periods identical (the MC-10's vs Python's)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
