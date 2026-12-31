# MC-10 speech

Text to speech on the TRS-80 MC-10, in the voice of the General
Instrument SP0256-AL2 with the CTS256A-AL2's text-to-speech rules, and
no speech chip: everything is played through the MC-10's one-bit sound.
For an MC-10 with the MCX32-SD (the voice lives in its flash).

## Using it

The release is in `release/`: the card's files and a one-page guide,
`speak.pdf`. Copy the `.BAS` and `.BIN` files to the MCX32-SD's card,
then:

1. `RUN "INSTALL"` once. It writes the voice (about 70 KB) into flash
   banks 7-15, checking each bank as it goes. Banks 0-6 are never
   touched, and the voice stays there across power-offs. If any of banks
   7-15 already holds something else, INSTALL names it and asks again
   before erasing it; any answer but Y changes nothing.
2. `RUNM"SPEAK"`: type a line (up to 128 characters, edited with the same
   keys as BASIC's INPUT) and press ENTER to hear it. Numbers, money,
   percent signs and punctuation are read as the CTS256A-AL2 reads them.
   BREAK returns to BASIC.

Like the real chip, SPEAK gets some words wrong, and reads numbers digit
by digit. [TIPS.md](TIPS.md) lists the common ones and the spellings that
fix them.

`RUNM"SAYAL2"` speaks a few test sentences. `RUNM"BANKTEST"` shows what
is in each of the 16 flash banks.

**Updating from 1.0 or 1.1:** version 2.0 has a new voice, so copy all
the `.BAS` and `.BIN` files to the card and `RUN "INSTALL"` once more.
INSTALL recognizes the earlier voice and replaces it. Version 2.0's voice
is louder, nearer the real chip's, with its hiss sounds (S, Z, SH, F) back
to full strength and brightness. Version 1.1 removed the soft "shk" at
the start and end of each line, and the faint ticking in the pauses
between words.

## How it works

- **The rules.** `src/cts.asm` is the CTS256A-AL2's 432 English rules in
  6803 code: text in, SP0256-AL2 allophones out, the same as the chip.
  Converting a line takes about 2,800 cycles a character.
- **The voice.** The SP0256-AL2's sounds come from its own frame
  parameters, through a model of its filter (`tools/al2.py`). Each
  distinct pitch period and noise is stored once, as the speaker's bits.
  The bits are worked out ahead of time (`tools/shape.c`) for the sound
  path through the TV.
- **The player.** A page-dispatch loop writes six speaker bits every 37
  cycles (`tools/mktest.py`). It walks a play list of three-byte entries
  (a flash bank, an address), switching each bank into the `$C000`
  window as it goes (`tools/banked.py`).
- **The program.** `src/say.asm` turns each allophone into its play-list
  entries (a fixed recipe per allophone, from `tools/al2card.py`). A line
  too long for one play list is spoken in parts, cut at a comma or
  sentence pause. Each line starts and ends with a 10 ms glide between
  the speaker's rest and the player's idle pattern, and each pause is a
  few long stretches of the idle pattern; both are kept in RAM at
  `$5600-$5FFF` (`tools/bridges.py`), so the flash holds only the voice.

## Building

Needs `asl`/`p2bin` (the Macro Assembler AS), a C compiler, Python 3,
[VMC10](https://github.com/phiber1/vmc10-linux) and the
[MC-10 game engine](https://github.com/phiber1/mc10-game-engine) (for
`p2decb`). The voice is taken from GmEsoft's SP0256 / CTS256A-AL2
emulator: clone it into `SP0256_CTS256A-AL2/` (it is built natively
with the shims in `tools/sp0256shim/`).

```
make release        release/: the card files and speak.pdf (make docs: the PDF, by headless Chromium)
make al2card        the card files, in build/sd-al2/
make install-test   INSTALL in VMC10: a fresh board, run again, another program's data in a bank
make speak-test     SPEAK in VMC10: lines typed, each play list checked, the sound compared
make al2card-test   INSTALL and SAYAL2 in VMC10
make cts-check      tools/cts.py (the rules in Python) against the CTS256A-AL2 emulator
make cts-asm        src/cts.asm against tools/cts.py in VMC10
```

The rules match the CTS256A-AL2 exactly, on every word of a 63,875-word
dictionary and on 1,500 mixed lines (capitals, numbers, punctuation).

## License

Public domain (the Unlicense): see `LICENSE`. The SP0256 / CTS256A-AL2
emulator is a separate project and is not included here.
