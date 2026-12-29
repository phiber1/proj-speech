# Speaking tips for SPEAK

SPEAK reads text exactly the way the CTS256A-AL2 chip did, quirks and all.
Its rules come straight from the chip's ROM, so it gets some everyday words
wrong, just as the real chip did in the 1980s. The fix is the one owners
used back then: spell the word the way it should sound.

Every respelling below has been checked against the CTS256A-AL2's own ROM,
running in an emulator.

## Common words the chip gets wrong

| Word | The chip says | Type instead |
|---|---|---|
| FINE, LINE, MINE, WINE, SHINE | "FEEN", "LEEN", ... | `FYNE` or `FIGN`, `LYNE`, `MYNE`, ... |
| DONE | "DOAN" | `DUN` |
| GONE | "GOAN" | `GAWN` |
| LOSE | "LOZE" | `LOOZ` |
| GOODBYE | "GOOD-BIH" | `GOOD BYE` |
| BREAK | "BREEK" | `BRAKE` |
| COLOR | "COLE-ER" | `CULLER` |
| ORANGE | "OR-AINJ" | `ORINJ` |
| WOMEN | "WUH-MEN" | `WIMIN` |
| LION | "L-YUN" (one syllable) | `LYUN` (two: "LIE-UN") |
| PILOT | "PILL-OT" | `PYLUT` |
| IDEA | "IH-DEE-UH" | `EYEDEA` |
| ISLAND | "IS-LAND" | `EYELAND` |
| TIGER | "TY-JER" | `TYGUR` |
| WINDOW | "WYNE-DOE" | `WINNDO` |
| CHILDREN | "CHYLD-REN" | `CHILLDREN` |
| ALIEN | "UH-LEE-IN" | `AYLEEUN` |
| LISTEN | "LIS-TEN" | `LISSEN` |
| ANSWER | "AN-SWER" | `ANSER` |
| TUESDAY | "TOO-ES-DAY" | `TOOZDAY` |
| WEDNESDAY | "WED-NES-DAY" | `WENZDAY` |
| OKAY | "AH-KAY" | `OAKAY` |
| I'M | "I-EM" | `EYEM` |

## Numbers and names

The chip reads numbers **one digit at a time**: `1983` comes out as "one
nine eight three", and `10` as "one zero". Write numbers as words instead:

| You want | Type |
|---|---|
| 1983 | `NINE-TEEN EIGHTY THREE` |
| 10 | `TEN` |
| $4.95 | `FOUR DOLLARS AND NINETY FIVE CENTS` |
| 50% | `FIFTY PERCENT` |
| 3:15 | `THREE FIFTEEN` |

Letters typed on their own are read by name, so spell out initials with
spaces: `T R S EIGHTY`. `MC` is read as "M K", so type `EM SEE TEN` for
the MC-10.

## General tricks

- **A weak sound? Double the letter.** Some stops come out weak, like the G
  in GAME. `GGAME` picks a stronger G.
- **A long I:** spell it with a Y before a final E (`FYNE`), or with IGN
  (`FIGN`, as in SIGN).
- **Silent letters:** leave them out (`LISSEN`, `ANSER`).
- **A short U sound:** write a U (`DUN`, `CULLER`).
- **Long words:** split them with a space or a hyphen (`GOOD BYE`,
  `NINE-TEEN`). A hyphen makes the shorter pause.
- **Pauses:** a comma makes a short pause, and a period a longer one.

If a word sounds wrong, try a spelling that looks the way it sounds.
That's how we did it on the real chips.
