#!/usr/bin/env python3
"""tntmc.py: the Votrax Type 'n Talk's rules (its ROM, from Simon Rowe's
disassembly) as an include file for SPEAK on the MC-10: the same code and
rule tables, with what can't run there changed.

  python3 tools/tntmc.py TYPETALK.ASM OUT.inc

- Every label gets a "tnt_" prefix (SPEAK's own labels stay clear).
- RAM: the grapheme buffer moves from $00-$1F (the 6803's registers) to
  $50-$6F, beside the TNT's variables ($20-$4D: the MCX32-SD's RAM there
  is free); the text buffer is SPEAK's (tnt_textBuf, its equate in the
  including file).  The phoneme queue ($80-$FF, the 6803's internal RAM)
  is gone: addPhos appends each phoneme to SPEAK's buffer (tnt_phoQEnd,
  set by SPEAK, up to tnt_phoLimit), no interrupt to drain it.
- No ACIA: procLine's write to its control register, and tlateWord's
  check of its status between words (a BREAK on the line), are taken out.

Placed at a page's start (as the ROM at $6000: its tables are found by
a high byte and an index, the rule set table's at a page's start).

Entry: the text at tnt_textBuf, its end in tnt_textEnd, tnt_phoQEnd at
SPEAK's buffer; JSR tnt_procLine.  Each patch is checked to have found
its place (the disassembly changed: this stops).

Public domain (Unlicense)."""
import re
import sys

# (each: the lines as in the disassembly, and what replaces them)
PATCHES = [
    ("the grapheme buffer, off the 6803's registers",
     "graBuf\t\t= $0000\t\t; .. to $001F grapheme buffer",
     "graBuf\t\t= $0050\t\t; .. to $006F grapheme buffer (tntmc: off the 6803's registers)"),
    ("no phoneme queue in the 6803's internal RAM",
     "phoQueue\t= $0080\t\t; .. to $00FF phoneme queue",
     "phoQueue\t= $0000\t\t; (tntmc: no phoneme queue: addPhos appends to SPEAK's buffer; only the\n\t\t\t\t;  reset and the interrupt routine, never run, still name it)"),
    ("the text buffer: SPEAK's",
     "textBuf \t= $0100\t\t; .. to $03FF input text buffer",
     "; (tntmc: the text buffer: SPEAK's, tnt_textBuf)"),
    ("procLine: no ACIA",
     "\tldaa\t#$55\t\t; RTS = 1\n\tstaa\tconstat\t\t; set ACIA control register\n\tstaa\tcopyACtrl\t; set copy of ACIA control register\n",
     "\t; (tntmc: no ACIA to signal)\n"),
    ("tlateWord: no BREAK check",
     "\tldaa\tconstat\t\t; get ACIA status register\n\tbita\t#$10\t\t; test framing error/BREAK bit\n\tbne\tL6C8F\t\t; if framing error/BREAK skip processing\n",
     "\t; (tntmc: no ACIA: no BREAK to check for)\n"),
    ("addPhos: append to SPEAK's buffer",
     """L6CCE:
	ldx	phoQEnd		; get phoneme queue end pointer
	cpx	#textBuf-1	; compare with end of buffer
	bne	L6CD8		; if not at end branch to increment

	ldx	#phoQueue-1	; else set to start of buffer -1
L6CD8:
	inx			; increment queue pointer
	cpx	phoQStart	; compare with phoneme queue start pointer
	beq	L6CE3		; if queue is full try to drain it

	staa	$00,x		; save phoneme
	stx	phoQEnd		; set phoneme queue end pointer
	bra	L6CC4		; repeat for next allophone

	; phoneme queue is full

L6CE3:
	sts	graMatchPtr	; save pointer
	lds	stackSav	; restore stack pointer
	cli			; enable interrupts
	nop			; couple of cycles ..
	nop			; .. to allow interrupt processing
	sei			; disable interrupts
	lds	graMatchPtr	; restore pointer
	bra	L6CCE		; try again
""",
     """L6CCE:
	ldx	phoQEnd		; (tntmc: SPEAK's buffer: the next free byte)
	cpx	#phoLimit	; (full: the rest of the line dropped)
	beq	L6CC4
	staa	$00,x		; save phoneme
	inx
	stx	phoQEnd
	bra	L6CC4		; repeat for next allophone
"""),
]
# (the including file's: SPEAK's buffers)
EXTERNAL = {"textBuf", "phoLimit"}


def convert(src):
    s = src.replace("\r\n", "\n")
    for name, old, new in PATCHES:
        if s.count(old) != 1:
            raise SystemExit(f"tntmc: patch '{name}': its lines found {s.count(old)} times (want 1)")
        s = s.replace(old, new)
    # (the assembler's syntax, as the Makefile's tnt.rom: equ, fcb, fdb, #> and #<)
    out = []
    for ln in s.split("\n"):
        ln = re.sub(r"^([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*", r"\1\tequ\t", ln)
        ln = re.sub(r"^([ \t]+)db([ \t])", r"\1fcb\2", ln)
        ln = re.sub(r"^([ \t]+)dw([ \t])", r"\1fdb\2", ln)
        ln = re.sub(r"#>([A-Za-z_][A-Za-z0-9_]*)", r"#(\1>>8)", ln)
        ln = re.sub(r"#<([A-Za-z_][A-Za-z0-9_]*)", r"#(\1&255)", ln)
        if re.match(r"\s*org\s", ln):
            ln = "; (tntmc: placed by SPEAK) " + ln.strip()
        out.append(ln)
    s = "\n".join(out)
    # (every label and equate, prefixed)
    names = set(re.findall(r"^([A-Za-z_][A-Za-z0-9_]*):", s, re.M)) | set(re.findall(r"^([A-Za-z_][A-Za-z0-9_]*)\tequ\t", s, re.M))
    names |= EXTERNAL
    code, comments = [], []
    for ln in s.split("\n"):
        body, sep, com = ln.partition(";")
        body = re.sub(r"\b(" + "|".join(sorted(names, key=len, reverse=True)) + r")\b", r"tnt_\1", body)
        code.append(body + sep + com)
    s = "\n".join(code)
    # (the equates SPEAK supplies: not defined here)
    for e in EXTERNAL:
        if re.search(rf"^tnt_{e}\tequ", s, re.M):
            raise SystemExit(f"tntmc: {e} is still defined here")
    return ("; tnt.inc: made by tools/tntmc.py from the Type 'n Talk ROM's disassembly (don't edit)\n"
            "; the including file supplies tnt_textBuf (the text) and tnt_phoLimit (its phoneme buffer's end)\n"
            "; (a page's start, as the ROM's $6000: its tables are found by a high byte and an index)\n"
            "                align   256\n" + s +
            "\n                if      (tnt_ruleSetAddr & 255) <> 0\n"
            "                error   \"tnt.inc: the rule set table must start a page\"\n"
            "                endif\n")


def main():
    src, out = sys.argv[1:3]
    open(out, "w").write(convert(open(src, encoding="latin-1").read()))


if __name__ == "__main__":
    main()
