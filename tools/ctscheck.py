#!/usr/bin/env python3
"""ctscheck.py: tools/cts.py against the CTS256A-AL2 emulator's own
output (reference files of "text<TAB>allophones" lines, made by running
the emulator: tools/ctsref/make_ref.sh): the lines (and, for word lines,
the words) that differ.

  python3 tools/ctscheck.py REF.tsv [N]

Public domain (Unlicense)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cts                                          # noqa: E402


def words(text, allo):
    """the line's words ("w." each) with their allophones: split at the
    sentence ends (PA5 PA5)"""
    ws = [w for w in text.split() if w]
    parts, cur = [], []
    toks = allo
    i = 0
    while i < len(toks):
        if toks[i] == "PA5" and i + 1 < len(toks) and toks[i + 1] == "PA5":
            parts.append(cur)
            cur = []
            i += 2
            continue
        cur.append(toks[i])
        i += 1
    return list(zip(ws, parts))


def main():
    ref, show = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20
    total = bad = 0
    shown = 0
    lines = lbad = 0
    for ln in open(ref):
        if "\t" not in ln:
            continue
        text, allo = ln.rstrip("\n").split("\t")
        mine = cts.line(text)
        lines += 1
        lbad += mine != allo.split()
        for (w, a), (w2, b) in zip(words(text, allo.split()), words(text, mine)):
            total += 1
            if a != b:
                bad += 1
                if shown < show:
                    print(f"{w:20s} chip: {' '.join(a)}\n{'':20s} mine: {' '.join(b)}")
                    shown += 1
    print(f"{lines - lbad}/{lines} lines identical; {total - bad}/{total} words ({100 * (total - bad) / max(total, 1):.2f}%)")


if __name__ == "__main__":
    main()
