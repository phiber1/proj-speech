#!/usr/bin/env python3
"""ctsasm.py: src/cts.asm (the 6803 rules) against tools/cts.py, in VMC10:
reference lines (the files make cts-check uses) in batches, each loaded at
$5000 with build/ctstest.raw, run headless, the codes read back from $8000
and compared line by line with the Python's.

  python3 tools/ctsasm.py REF.tsv [REF2.tsv ...]
  python3 tools/ctsasm.py --bench     the speed: the test sentences (tools/al2.py's),
                                      the matcher's cycles in all (cprof), per character

Public domain (Unlicense)."""
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import al2                                          # noqa: E402
import cts                                          # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
RAW = os.environ.get("CTSTEST", os.path.join(ROOT, "build", "ctstest.raw"))
BATCH = 20
FRAMES = 3000


def lines(batch):
    return b"".join(t.encode("ascii", "replace") + b"\0" for t in batch) + b"\0"


def bench():
    texts = al2.SENTENCES
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(lines(texts))
        path = f.name
    try:
        out = subprocess.run([os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"), "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "out:" + tempfile.gettempdir(),
                              "frames:10", f"load:{RAW},0400", f"load:{path},5000", "pc:0400",
                              f"cprof:{FRAMES}", "mem:8000,4096"], capture_output=True, text=True, timeout=600).stdout
    finally:
        os.unlink(path)
    assert "FE" in re.findall(r"mem [0-9A-F]{4}:([0-9A-F ]+)", out)[-1].split() or "FE" in out
    cyc = sum(int(c) for a, c in re.findall(r"cprof ([0-9A-F]{4}) (\d+)", out) if 0x0404 <= int(a, 16) < 0x2000)
    chars = sum(len(t) + 2 for t in texts)
    print(f"{len(texts)} sentences, {chars} characters (with CR LF): {cyc} cycles, {cyc / chars:.0f} a character, "
          f"{cyc / 894886:.2f} s in all, {cyc / len(texts) / 894886:.2f} s a sentence")


def run(batch):
    data = lines(batch)
    assert len(data) < 0x2000 and max(map(len, batch)) < 0xFF0
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        out = subprocess.run([os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"), "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "out:" + tempfile.gettempdir(),
                              "frames:10", f"load:{RAW},0400", f"load:{path},5000", "pc:0400",
                              f"frames:{FRAMES}", "mem:8000,12032"], capture_output=True, text=True, timeout=600).stdout
    finally:
        os.unlink(path)
    mem = []
    for m in re.finditer(r"mem [0-9A-F]{4}:([0-9A-F ]+)", out):
        mem += [int(h, 16) for h in m.group(1).split()]
    if 0xFE not in mem:
        return None
    mem = mem[:mem.index(0xFE)]
    res, cur = [], []
    for v in mem:
        if v == 0xFF:
            res.append([al2.LABELS[c] if c < 64 else f"?{c:02X}" for c in cur])
            cur = []
        else:
            cur.append(v)
    return res


def main():
    if sys.argv[1:] == ["--bench"]:
        return bench()
    texts = []
    for f in sys.argv[1:]:
        texts += [ln.split("\t")[0] for ln in open(f) if "\t" in ln]
    batches = [texts[i:i + BATCH] for i in range(0, len(texts), BATCH)]
    with multiprocessing.Pool(8) as pool:
        results = pool.map(run, batches)
    bad = total = 0
    for batch, res in zip(batches, results):
        if res is None or len(res) != len(batch):
            print(f"a batch didn't finish ({len(batch)} lines from {batch[0][:30]!r})")
            bad += len(batch)
            total += len(batch)
            continue
        for t, r in zip(batch, res):
            total += 1
            want = cts.line(t)
            if r != want:
                bad += 1
                if bad <= 5:
                    print(repr(t)); print("  6803  :", " ".join(r)); print("  python:", " ".join(want))
    print(f"{total - bad}/{total} lines identical (6803 vs Python)")


if __name__ == "__main__":
    main()
