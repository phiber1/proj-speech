SPEAK VOTRAX 1.0: THE VOTRAX SC-01 VOICE FOR THE TRS-80 MC-10
===============================================================

Type a line and hear it, in the voice of the Votrax SC-01 speech chip,
read by the Votrax Type 'n Talk's own text-to-speech rules. There is no
speech chip and no added sound hardware: everything plays through the
MC-10's one-bit sound.

The rules are the Type 'n Talk's own program, from its ROM, running on
the MC-10. The chip's sound is worked out ahead of time from a model of
the SC-01, stored in the MCX32-SD's flash, and its control logic (how
each sound glides into the next) runs on the MC-10 as the line is
prepared.


WHAT YOU NEED
-------------
- A TRS-80 MC-10 with the MCX32-SD (its flash, MCX BASIC and SD card).
- A TV or monitor with sound.
- It also runs in the VMC10 emulator for Linux, started with --mcx32sd.


THE FILES
---------
Copy all the .BAS and .BIN files to the MCX32-SD's card.

  INSTALL.BAS     writes the voice into flash (run it once)
  VERIFY.BIN      INSTALL's checks
  VOICE6.BIN ..   the voice, one file per flash bank (about 80 KB)
  VOICE15.BIN
  SPEAK.BIN       type a line, hear it
  BANKTEST.BIN    shows what is in each of the 16 flash banks
  TIPS.TXT        spellings that fix the words the rules get wrong
  README.TXT      this file


INSTALLING THE VOICE (ONCE)
---------------------------
Type RUN "INSTALL". It checks each VOICE file on the card and compares
it with flash banks 6-15, asks you to confirm, and writes the voice
into them, checking each bank as it goes. It takes about a minute.
The voice stays in flash when the power is off, so you only install
it once.

INSTALL never touches banks 0-5, where the MCX32-SD keeps its firmware
and BASIC. If any of banks 6-15 already holds something else, it tells
you which, and asks again before erasing it. Answer anything but Y and
nothing is changed.

If INSTALL says a VOICE file IS DAMAGED, nothing was changed: copy
that file to the card again from this package, then rerun INSTALL.


THE TWO VOICES
--------------
This voice and SPEAK's SP0256-AL2 voice (a separate package) share the
flash: only one is installed at a time. Each INSTALL recognizes the
other voice, says so, and asks before replacing it. To switch, run the
other package's INSTALL; each SPEAK checks that its own voice is there.


SPEAKING
--------
Type RUNM"SPEAK", then a line of up to 128 characters (edited as in
BASIC), and press ENTER. BREAK returns to BASIC.

SPEAK prepares the whole line before it speaks it: the wait is about
two thirds of the line's own length (under a second for THIS IS A
TEST).

Like the real Type 'n Talk, SPEAK gets some words wrong, reads numbers
digit by digit, and pauses before small words like AND, IS and HAVE.
Spell a word the way it should sound: TIPS.TXT lists the common ones,
and how to avoid the pauses.


WHAT'S NEW
----------
1.0  First release.


Public domain (Unlicense). Source and details:
https://github.com/phiber1/proj-speech
The rules are the Votrax Type 'n Talk's ROM (Simon Rowe's
disassembly); the SC-01's model is MAME's. Tested in the VMC10
emulator; reports from real hardware are welcome.
