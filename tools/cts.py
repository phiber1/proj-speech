#!/usr/bin/env python3
"""cts.py: the CTS256A-AL2's text-to-speech rules, in Python: English text
to SP0256-AL2 allophones, rule for rule as the chip's ROM has them
(SP0256_CTS256A-AL2/RULES.TXT, extracted from it); the reference for the
MC-10's own (6803) version, itself checked against the CTS256A-AL2
emulator (tools/ctscheck.py).

  python3 tools/cts.py "Hello world."

The rules come in groups (a letter's; ":" punctuation and spaces; "#" the
digits), each LEFT[MATCH]RIGHT = [ALLOPHONES], tried in order: the first
whose MATCH is the text here, its LEFT context matching the text before
it (read backwards) and its RIGHT context the text after, gives its
allophones, and the text moves past MATCH.

Public domain (Unlicense)."""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RULES = os.path.join(ROOT, "SP0256_CTS256A-AL2", "RULES.TXT")

VOWELS = set("AEIOUY")                  # (Y too: "EY" is two vowels to the chip)
VOICED = set("BDGJLMNRVWZ")             # ".": Z, not the file's X (measured: "-ZED" voiced, "-XED" not)
FRONT = set("EIY")                      # '+'
BACK = set("OU")                        # '>'
SUFFIXES = ["ER", "E", "ES", "ED", "ING", "ELY", "ERS", "OR", "MENT"]   # "%": the file's list, and (measured against the chip) ERS, OR, MENT
SIBILANTS = ["S", "C", "G", "Z", "X", "J", "CH", "SH"]  # '&'
LONG_U = ["T", "S", "R", "D", "L", "Z", "N", "J", "TH", "CH", "SH"]   # '@'


def letter(c):
    return c is not None and "A" <= c <= "Z"


def vowel(c):
    return c in VOWELS if c else False


def consonant(c):
    return letter(c) and not vowel(c)


def load(path=RULES):
    """{group: [(left, match, right, [allophones])]} in the file's order"""
    groups, g = {}, None
    for ln in open(path):
        m = re.match(r"== \[ (.) \] ==", ln)
        if m:
            g = m.group(1)
            groups[g] = []
            continue
        m = re.match(r"[0-9A-F]{4}:\s+(.*?)\[(.*?)\](.*?) = \[([^\]]*)\]", ln)   # (a comment may follow)
        if m and g:
            groups[g].append((m.group(1), m.group(2), m.group(3), m.group(4).split()))
    return groups


def right_ok(pat, text, j):
    """does the right context pat match text from j on?"""
    def go(p, j):
        if p == len(pat):
            return True
        c = pat[p]
        t = text[j] if j < len(text) else None
        if c == "$":
            return go(p + 1, j)
        if c == "#":                    # one or more vowels
            if not vowel(t):
                return False
            k = j
            while k < len(text) and vowel(text[k]):
                k += 1
            return go(p + 1, k)
        if c == "?":                    # two or more vowels
            k = j
            while k < len(text) and vowel(text[k]):
                k += 1
            return k - j >= 2 and go(p + 1, k)
        if c == ":":                    # zero or more consonants
            k = j
            while k < len(text) and consonant(text[k]):
                k += 1
            return go(p + 1, k)
        if c == "*":                    # one or more consonants
            if not consonant(t):
                return False
            k = j
            while k < len(text) and consonant(text[k]):
                k += 1
            return go(p + 1, k)
        if c == "^":
            return consonant(t) and go(p + 1, j + 1)
        if c == ".":
            return t in VOICED and go(p + 1, j + 1)
        if c == "+":
            return t in FRONT and go(p + 1, j + 1)
        if c == ">":
            return t in BACK and go(p + 1, j + 1)
        if c == "<":
            return not letter(t) and go(p + 1, j + 1)
        if c == "%":                    # (a suffix ends the word)
            return any(text.startswith(s, j) and not letter(text[j + len(s)] if j + len(s) < len(text) else None)
                       and go(p + 1, j + len(s)) for s in sorted(SUFFIXES, key=len, reverse=True))
        if c == "&":
            return any(text.startswith(s, j) and go(p + 1, j + len(s)) for s in sorted(SIBILANTS, key=len, reverse=True))
        if c == "@":
            return any(text.startswith(s, j) and go(p + 1, j + len(s)) for s in sorted(LONG_U, key=len, reverse=True))
        return t == c and go(p + 1, j + 1)
    return go(0, j)


def left_ok(pat, text, j):
    """does the left context pat match the text before j (read backwards)?"""
    def at(k):
        return text[k] if k >= 0 else None

    def go(p, k):                       # (p: the pattern from its end; k: the text from j-1 down)
        if p < 0:
            return True
        c = pat[p]
        t = at(k)
        if c == "$":
            return go(p - 1, k)
        if c == "#":
            if not vowel(t):
                return False
            while k >= 0 and vowel(text[k]):
                k -= 1
            return go(p - 1, k)
        if c == "?":
            k0 = k
            while k >= 0 and vowel(text[k]):
                k -= 1
            return k0 - k >= 2 and go(p - 1, k)
        if c == ":":
            while k >= 0 and consonant(text[k]):
                k -= 1
            return go(p - 1, k)
        if c == "*":
            if not consonant(t):
                return False
            while k >= 0 and consonant(text[k]):
                k -= 1
            return go(p - 1, k)
        if c == "^":
            return consonant(t) and go(p - 1, k - 1)
        if c == ".":
            return t in VOICED and go(p - 1, k - 1)
        if c == "+":
            return t in FRONT and go(p - 1, k - 1)
        if c == ">":
            return t in BACK and go(p - 1, k - 1)
        if c == "<":
            return not letter(t) and go(p - 1, k - 1)
        if c in "%&@":
            lst = {"%": SUFFIXES, "&": SIBILANTS, "@": LONG_U}[c]
            return any(k - len(s) + 1 >= 0 and text[k - len(s) + 1:k + 1] == s and go(p - 1, k - len(s))
                       for s in sorted(lst, key=len, reverse=True))
        return t == c and go(p - 1, k - 1)
    return go(len(pat) - 1, j - 1)


def group_of(c):
    if letter(c):
        return c
    if c.isdigit():
        return "#"
    return ":"


def convert(text, groups=None, trace=None):
    """text to allophone labels"""
    groups = groups or GROUPS
    text = text.upper()
    out, i = [], 0
    while i < len(text):
        rules = groups.get(group_of(text[i]), [])
        for left, match, right, allo in rules:
            if match and not text.startswith(match, i):
                continue
            if not match and False:
                continue
            j = i + len(match)
            if right_ok(right, text, j) and left_ok(left, text, i):
                out += allo
                if trace is not None:
                    trace.append((i, f"{left}[{match}]{right}"))
                i = j if match else i + 1
                break
        else:
            i += 1                      # (no rule: the character skipped)
    return out


def line(text):
    """a typed line, as the chip takes it: its CR LF too (each a character
    no rule but the empty one takes: PA3 each)"""
    return convert(text + "\r\n")


GROUPS = load()

if __name__ == "__main__":
    print(" ".join(line(" ".join(sys.argv[1:]))))
