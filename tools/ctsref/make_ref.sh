#!/bin/bash
# make_ref.sh OUTDIR: the CTS256A-AL2 emulator's allophones for every plain
# word of /usr/share/dict/words (20 a line, "word." each: OUTDIR/ref.tsv) and
# for 1500 made-up lines with capitals, apostrophes, numbers, hyphens and
# punctuation (OUTDIR/sref.tsv); one emulator run a line (a long line
# overflows its input buffer), output capped.  Public domain (Unlicense).
set -e
OUT=$1; HERE=$(cd "$(dirname "$0")" && pwd); mkdir -p "$OUT"
LC_ALL=C grep -E "^[a-z]+$" /usr/share/dict/words | awk '{printf "%s.%s", $0, (NR%20==0?"\n":" ")}' > "$OUT/lines.txt"
python3 "$HERE/sentences.py" > "$OUT/sent.txt"
for f in lines sent; do
    tr '\n' '\0' < "$OUT/$f.txt" | nice -n 19 xargs -0 -P8 -n1 "$HERE/run1.sh" > "$OUT/$([ $f = lines ] && echo ref || echo sref).tsv"
done
