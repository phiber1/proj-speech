#!/usr/bin/env python3
"""tntasm.py: the Type 'n Talk's rules relocated for the MC-10 (tools/tntmc.py;
src/tnttest.asm) against the ROM itself (build/tntref), in VMC10: reference
lines in batches, each loaded at $5000 with build/tnt/tnttest.raw, run
headless, the phonemes read back from $8000 and compared line by line.

  python3 tools/tntasm.py TEXTS [TEXTS ...]     (a line each, or REF.tsv: its first column)
  python3 tools/tntasm.py --bench TEXTS         the speed: cycles per character

Public domain (Unlicense)."""
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
RAW = os.path.join(ROOT, "build", "tnt", "tnttest.raw")
TNTREF = os.path.join(ROOT, "build", "tntref")
ROM = os.path.join(ROOT, "build", "tnt", "tnt.rom")
BATCH = 20
FRAMES = 3000
NAMES = ("EH3 EH2 EH1 PA0 DT A1 A2 ZH AH2 I3 I2 I1 M N B V CH SH Z AW1 NG AH1 OO1 OO L K J H G F D S "
         "A AY Y1 UH3 AH P O I U Y T R E W AE AE1 AW2 UH2 UH1 UH O2 O1 IU U1 THV TH ER EH E1 AW PA1 STOP").split()


def blob(batch):
    return b"".join(t.encode("ascii", "replace") + b"\0" for t in batch) + b"\0"


def headless(path, extra):
    return subprocess.run([os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"),
                           "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "out:" + tempfile.gettempdir(),
                           "frames:10", f"load:{RAW},0400", f"load:{path},5000", "pc:0400"] + extra,
                          capture_output=True, text=True, timeout=900).stdout


def run(batch):
    data = blob(batch)
    assert len(data) < 0x2000 and max(map(len, batch)) < 1000
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        out = headless(path, [f"frames:{FRAMES}", "mem:8000,7936"])
    finally:
        os.unlink(path)
    mem = []
    for mm in re.finditer(r"mem [0-9A-F]{4}:([0-9A-F ]+)", out):
        mem += [int(h, 16) for h in mm.group(1).split()]
    if 0xFE not in mem:
        return None
    mem = mem[:mem.index(0xFE)]
    res, cur = [], []
    for v in mem:
        if v == 0xFF:
            res.append([NAMES[c] if c < 64 else f"?{c:02X}" for c in cur])
            cur = []
        else:
            cur.append(v)
    return res


def reference(texts):
    r = subprocess.run([TNTREF, ROM], input="".join(t + "\n" for t in texts), capture_output=True, text=True, timeout=900)
    out = [ln.split("\t", 1)[1].split() if "\t" in ln else [] for ln in r.stdout.splitlines()]
    assert len(out) == len(texts), f"tntref gave {len(out)} lines for {len(texts)}"
    return out


def read(files):
    texts = []
    for f in files:
        for ln in open(f, encoding="latin-1"):
            ln = ln.rstrip("\n")
            t = ln.split("\t")[0] if "\t" in ln else ln
            if t.strip():
                texts.append(t)
    return texts


def bench(files):
    texts = read(files)
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(blob(texts))
        path = f.name
    try:
        out = headless(path, [f"cprof:{FRAMES}", "mem:8000,16"])
    finally:
        os.unlink(path)
    lst = open(os.path.join(ROOT, "build", "tnt", "tnttest.lst")).read()
    spin = int(re.search(r"/\s*([0-9A-F]+) :\s+(?:[0-9A-F]{2}\s+)*spin:", lst).group(1), 16)   # (done: parked there)
    cyc = sum(int(c) for a, c in re.findall(r"cprof ([0-9A-F]{4}) (\d+)", out) if 0x0400 <= int(a, 16) < 0x2000 and int(a, 16) != spin)
    chars = sum(len(t) for t in texts)
    print(f"{len(texts)} lines, {chars} characters: {cyc} cycles, {cyc / chars:.0f} a character, {cyc / len(texts) / 894886:.3f} s a line")


def main():
    if sys.argv[1] == "--bench":
        return bench(sys.argv[2:])
    texts = read(sys.argv[1:])
    want = reference(texts)
    batches = [texts[i:i + BATCH] for i in range(0, len(texts), BATCH)]
    with multiprocessing.Pool(8) as pool:
        results = pool.map(run, batches)
    bad = total = 0
    k = 0
    for batch, res in zip(batches, results):
        if res is None or len(res) != len(batch):
            print(f"a batch didn't finish ({len(batch)} lines from {batch[0][:30]!r})")
            bad += len(batch)
            total += len(batch)
            k += len(batch)
            continue
        for t, r in zip(batch, res):
            total += 1
            w = want[k]
            k += 1
            if r != w:
                bad += 1
                if bad <= 5:
                    print(repr(t[:80]))
                    print("  MC-10:", " ".join(r)[:200])
                    print("  ROM  :", " ".join(w)[:200])
    print(f"{total - bad}/{total} lines identical (the MC-10's vs the ROM's)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
