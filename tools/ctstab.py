#!/usr/bin/env python3
"""ctstab.py: the CTS256A-AL2's rules (tools/cts.py's reading of them) as
6803 assembly data for src/cts.asm.

  python3 tools/ctstab.py build/cts_rules.inc

  cts_groups   28 addresses: the groups of A-Z, then punctuation and
               spaces (":"), then digits ("#")
  a group      its rules in order, then $FF; a rule:
                 left context's length, its bytes REVERSED (the matcher
                   reads them forward as it steps back through the text),
                 the match's length, its characters,
                 right context's length, its bytes,
                 the allophones' count, their codes (0-63)
  context bytes: a letter or ' is itself; a pattern symbol is a code
               below $20 (the CTS_* equates); "$" (ignored by the ROM)
               left out

Public domain (Unlicense)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import al2                                          # noqa: E402  (the allophones' order)
import cts                                          # noqa: E402

CODES = {"#": 1, "?": 2, ":": 3, "*": 4, "^": 5, ".": 6, "+": 7, ">": 8, "<": 9, "%": 10, "&": 11, "@": 12}
NAMES = {"#": "VOWELS", "?": "VOWELS2", ":": "CONS0", "*": "CONS1", "^": "CONS", ".": "VOICED", "+": "FRONT",
         ">": "BACK", "<": "NONLET", "%": "SUFFIX", "&": "SIBIL", "@": "LONGU"}


def ctx(s):
    return [CODES[c] if c in CODES else ord(c) for c in s if c != "$"]


def main():
    out = sys.argv[1]
    groups = cts.load()
    order = [chr(ord("A") + i) for i in range(26)] + [":", "#"]
    L = ["; cts_rules.inc: made by tools/ctstab.py (don't edit): the CTS256A-AL2's rules"]
    L += [f"CTS_{NAMES[c]:8s}equ     {v}" for c, v in CODES.items()]
    L += ["cts_groups:"] + [f"                fdb     ctsg_{ord(g):02X}" for g in order]
    for g in order:
        L.append(f"ctsg_{ord(g):02X}:")
        for left, match, right, allo in groups[g]:
            b = [len(ctx(left))] + ctx(left)[::-1] + [len(match)] + [ord(c) for c in match]
            b += [len(ctx(right))] + ctx(right) + [len(allo)] + [al2.LABELS.index(a) for a in allo]
            L.append("                fcb     " + ",".join(f"${v:02X}" for v in b) + f"   ; {left}[{match}]{right}")
        L.append("                fcb     $FF")
    # the alternatives' lists: each string's length then its letters, longest first; 0 ends
    for name, lst in (("cts_suffixes", cts.SUFFIXES), ("cts_sibilants", cts.SIBILANTS), ("cts_longu", cts.LONG_U)):
        L.append(f"{name}:")
        for s in sorted(lst, key=len, reverse=True):
            L.append(f"                fcb     {len(s)}," + ",".join(f"'{c}'" for c in s))
        L.append("                fcb     0")
    open(out, "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
