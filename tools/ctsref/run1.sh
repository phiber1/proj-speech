#!/bin/bash
# run1.sh LINE: one line of text through the CTS256A-AL2 emulator: "LINE<TAB>allophones" (output capped). Public domain (Unlicense).
# one line of words through the CTS256A-AL2 emulator: "words<TAB>allophones"
line="$1"
out=$(printf '%s\n' "$line" | timeout 10 "$(dirname "$0")/../../build/cts256" -n 2>&1 | head -c 20000 | grep -E '^ (PA|[A-Z])' | head -1)
printf '%s\t%s\n' "$line" "$out"
