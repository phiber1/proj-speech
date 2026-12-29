#!/usr/bin/env python3
"""sentences.py: 1500 made-up lines for checking the CTS rules: words,
words with apostrophes, numbers, hyphenated and capitalized words, all
capitals, commas, semicolons, colons, and endings (. ? ! none).
Public domain (Unlicense)."""
import random
random.seed(7)
words = [w.strip() for w in open("/usr/share/dict/words") if w.strip().isascii()]
plain = [w for w in words if w.isalpha()]
apos = [w for w in words if "'" in w and w.replace("'", "").isalpha()]
for n in range(1500):
    toks = []
    for k in range(random.randint(3, 9)):
        r = random.random()
        if r < 0.55:
            toks.append(random.choice(plain))
        elif r < 0.65:
            toks.append(random.choice(apos))
        elif r < 0.75:
            toks.append(str(random.randint(0, 99999)))
        elif r < 0.80:
            toks.append(random.choice(plain).capitalize() + "-" + random.choice(plain))
        else:
            toks.append(random.choice(plain).upper())
        if random.random() < 0.15:
            toks[-1] += random.choice([",", ";", ":"])
    print(" ".join(toks) + random.choice([".", "?", "!", "", " "]))
