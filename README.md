# MC-10 speech

Text to speech on the TRS-80 MC-10, in either of two classic voices, with
no speech chip: everything is played through the MC-10's one-bit sound.
For an MC-10 with the MCX32-SD (the voice lives in its flash).

- **The SP0256-AL2** (General Instrument, sold at Radio Shack), read by the
  CTS256A-AL2's text-to-speech rules.
- **The Votrax SC-01**, read by the Votrax Type 'n Talk's own rules.

Each voice is its own package, with its own INSTALL and SPEAK:

| Package | Folder | Voice | Flash banks | Version |
|---|---|---|---|---|
| SPEECH-GI | `release/` | SP0256-AL2 | 7-15 (about 70 KB) | 2.0.1 |
| SPEECH-VOTRAX | `release-votrax/` | Votrax SC-01 | 6-15 (about 80 KB) | 1.0 |

The two voices share the flash, so only one is installed at a time. Each
INSTALL recognizes the other voice, says so, and asks before replacing
it; each SPEAK checks that its own voice is there.

## Using it

Copy a package's `.BAS` and `.BIN` files to the MCX32-SD's card, then:

1. `RUN "INSTALL"` once. It checks every VOICE file on the card against
   its known checksum, writes the voice into flash, and checks each bank
   as it goes. The firmware's banks (0-5) are never touched, and the voice
   stays there across power-offs. If a bank already holds something else,
   INSTALL names it and asks again before erasing it; any answer but Y
   changes nothing. An earlier version of the voice, or the other voice,
   is recognized as such.
2. `RUNM"SPEAK"`: type a line (up to 128 characters, edited with the same
   keys as BASIC's INPUT) and press ENTER to hear it. BREAK returns to
   BASIC.

`RUNM"BANKTEST"` shows what is in each of the 16 flash banks, with a
checksum of each.

Each package has a one-page guide (`speak.pdf`), a README.TXT, and a
TIPS.TXT: like the real chips, SPEAK gets some words wrong, and the tips
list the common ones and the spellings that fix them
([TIPS.md](TIPS.md) for the SP0256-AL2, [TIPS-votrax.md](TIPS-votrax.md)
for the Votrax).

### The SP0256-AL2 voice (SPEECH-GI)

Numbers, money, percent signs and punctuation are read as the CTS256A-AL2
reads them. A line is prepared at once; a line too long for one play list
is spoken in parts, cut at a comma or sentence pause. `RUNM"SAYAL2"`
speaks a few test sentences.

- **2.0.1:** INSTALL recognizes the Votrax voice and asks before replacing
  it. Only INSTALL.BAS and VERIFY.BIN changed (no reinstall from 2.0).
- **2.0:** a louder voice, nearer the real chip's, its hiss sounds (S, Z,
  SH, F) back to full strength and brightness, and the grid control
  routine. A new voice: INSTALL once more (it recognizes the earlier one).
- **1.1:** no soft "shk" at the start and end of each line, and silent
  pauses between words.

### The Votrax voice (SPEECH-VOTRAX)

SPEAK prepares the whole line before speaking it, about two thirds of the
line's own length (under a second for a short phrase). The Type 'n Talk's
rules read numbers one digit at a time, and pause before small words like
AND, IS and HAVE; TIPS-votrax.md shows how to spell around both.

## How it works

- **The player** (both voices). A page-dispatch loop writes six speaker
  bits every 37 cycles, about 145,000 a second (`tools/mktest.py`). It
  walks a play list of three-byte entries (a flash bank, an address),
  switching each bank into the `$C000` window as it goes
  (`tools/banked.py`). Its control routine writes on the idle pattern's
  own rhythm, so pauses are silent; each line starts and ends with a 10
  ms glide between the speaker's rest and the idle pattern
  (`tools/bridges.py`).
- **The sounds** (both voices). Each stored sound is worked out ahead of
  time as the speaker's bits (`tools/shape.c`) for the sound path through
  the TV, its pre-emphasis the exact inverse of the TV's analog
  de-emphasis.

The SP0256-AL2:

- **The rules.** `src/cts.asm` is the CTS256A-AL2's 432 English rules in
  6803 code: text in, SP0256-AL2 allophones out, the same as the chip
  (about 2,800 cycles a character).
- **The voice.** The SP0256-AL2's sounds come from its own frame
  parameters, through a model of its filter (`tools/al2.py`). Each
  distinct pitch period and noise is stored once; each noise is
  re-aimed by measuring it as played (`tools/al2card.py`).
- **The program.** `src/say.asm` turns each allophone into its play-list
  entries (a fixed recipe per allophone, from `tools/al2card.py`).

The Votrax SC-01:

- **The rules.** The Type 'n Talk's own ROM program runs on the MC-10:
  `tools/tntmc.py` relocates it from its disassembly (its RAM moved off
  the 6803's registers, its output appended to SPEAK's buffer instead of
  the chip's queue). Its phonemes match the ROM's on all 4,694 test lines
  (`make tnt-asm`).
- **The chip.** The SC-01's sounds come from a port of MAME's SC-01
  simulation (`tools/sc01/sc01core.h`). A codebook of 193 settings
  (`data/sc01`, by spectral clustering over 1,500 sentences; each noisy
  one stored as four periods) stands in for the thousands the chip's
  glides visit.
- **The control logic.** `src/sc01ctl.asm` runs the SC-01's control logic
  in 6803 code: each phoneme's targets, the glides toward them, the pitch
  (which depends on F1), from one event to the next. At each pitch period
  it picks the nearest codebook entry through small learned tables and a
  k-d tree (`tools/sc01/sc01metric.cpp`, `tools/sc01mc.py`). Its periods match
  the full simulator's on 300 test sentences (`make sc01-asm`).
- **The program.** `src/vsay.asm`: the rules, the control logic (each
  period's record), then the play list (`src/vbuild.asm`), then the
  player.

## Building

Needs `asl`/`p2bin` (the Macro Assembler AS), a C compiler and C++,
Python 3, [VMC10](https://github.com/phiber1/vmc10-linux) and the
[MC-10 game engine](https://github.com/phiber1/mc10-game-engine) (for
`p2decb`). Three projects are cloned or downloaded alongside (not
included here):

- `SP0256_CTS256A-AL2/`: GmEsoft's SP0256 / CTS256A-AL2 emulator (the
  SP0256-AL2's voice and rules; built natively with the shims in
  `tools/sp0256shim/`).
- `votrax-sc01a-vhdl/`: shufps's SC-01 repository (the phoneme ROM, MAME's
  tables).
- `votrax-tnt/`: Simon Rowe's disassembly of the Type 'n Talk's ROM
  (`typetalk.asm`, from eden.mose.org.uk).

```
make release                release/: the SP0256-AL2 package (make docs: the PDFs, by headless Chromium)
make release VOICE=votrax   release-votrax/: the Votrax package
make run-release [VOICE=votrax]   VMC10 on a card of exactly a package's files
make al2card                the SP0256-AL2 card files, in build/sd-al2/ (VOICE=1.1: 1.1's voice)
make votrax                 the Votrax card files, in build/sd-votrax/
make install-test           INSTALL in VMC10: fresh, again, other data, a damaged file, the earlier and the other voice
make votrax-install-test    the same for the Votrax's INSTALL
make speak-test             SPEAK (SP0256-AL2) in VMC10: each play list checked, the sound compared
make votrax-test            SPEAK (Votrax) in VMC10: the same, and that it refuses if its voice isn't there
make al2card-test           INSTALL and SAYAL2 in VMC10
make cts-check              tools/cts.py (the rules in Python) against the CTS256A-AL2 emulator
make cts-asm                src/cts.asm against tools/cts.py in VMC10
make tnt-asm                the relocated Type 'n Talk rules against its ROM (tntref), in VMC10
make sc01-asm               src/sc01ctl.asm against tools/sc01ctl.py (and the simulator), in VMC10
```

The CTS256A-AL2 rules match the chip exactly, on every word of a
63,875-word dictionary and on 1,500 mixed lines (capitals, numbers,
punctuation).

## License

Public domain (the Unlicense): see `LICENSE`, except
`tools/sc01/sc01core.h`, a port of MAME's Votrax SC-01 simulation (by
Olivier Galibert), which keeps MAME's BSD-3-Clause license. The SP0256 /
CTS256A-AL2 emulator, the SC-01 repository and the Type 'n Talk
disassembly are separate projects and are not included here.
