SPEAK 2.0.1: THE SP0256-AL2 VOICE FOR THE TRS-80 MC-10
=======================================================

Type a line and hear it, in the voice of the SP0256-AL2 speech chip
that Radio Shack sold in the 1980s, read by the CTS256A-AL2's own
text-to-speech rules. There is no speech chip and no added sound
hardware: everything plays through the MC-10's one-bit sound.

speak.pdf is a one-page guide with the full story.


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
  VOICE7.BIN ..   the voice, one file per flash bank (about 70 KB)
  VOICE15.BIN
  SPEAK.BIN       type a line, hear it
  SAYAL2.BIN      speaks a few sample sentences
  BANKTEST.BIN    shows what is in each of the 16 flash banks
  speak.pdf       the one-page guide
  TIPS.TXT        spellings that fix the words the chip gets wrong
  README.TXT      this file


INSTALLING THE VOICE (ONCE)
---------------------------
Type RUN "INSTALL". It checks each VOICE file on the card and compares
it with flash banks 7-15, asks you to confirm, and writes the voice
into them, checking each bank as it goes. It takes about a minute.
The voice stays in flash when the power is off, so you only install
it once.

INSTALL never touches banks 0-6, where the MCX32-SD keeps its firmware
and BASIC. If any of banks 7-15 already holds something else, it tells
you which, and asks again before erasing it. Answer anything but Y and
nothing is changed. An earlier version of the voice is recognized as
one, and simply replaced.

If INSTALL says a VOICE file IS DAMAGED, nothing was changed: copy
that file to the card again from this package, then rerun INSTALL.


THE TWO VOICES
--------------
SPEAK also comes with the Votrax SC-01's voice and the Type 'n Talk's
rules (a separate package). The two voices share the flash: only one
is installed at a time. Each INSTALL recognizes the other voice, says
so, and asks before replacing it. To switch, run the other package's
INSTALL; each SPEAK checks that its own voice is there.


SPEAKING
--------
Type RUNM"SPEAK", then a line of up to 128 characters (edited as in
BASIC), and press ENTER. BREAK returns to BASIC.

Numbers, money, percentages and punctuation are read the way the
CTS256A-AL2 reads them. Commas and periods make pauses.

Like the real chip, SPEAK gets some words wrong. Do what owners did
back then: spell the word the way it should sound (GGAME firms up the
G in GAME; FIGN says FINE). TIPS.TXT lists the common ones.


UPDATING
--------
From 2.0: only INSTALL.BAS and VERIFY.BIN changed (the voice didn't).
Copy them to the card; there is no need to run INSTALL again.

From 1.0 or 1.1: version 2.0 has a new voice, so it must be installed
once more. Copy all the .BAS and .BIN files from this package to the
card (replacing the old ones), then type RUN "INSTALL". It recognizes
the earlier voice, asks you to confirm, and replaces it in about a
minute.


WHAT'S NEW
----------
2.0.1  INSTALL recognizes the Votrax voice (SPEAK's other voice) and
     asks before replacing it, instead of warning of other data.
2.0  A louder voice, nearer the real chip's. The hiss sounds (S, Z,
     SH, F and the rest) are back to their full strength and
     brightness, and Z no longer wavers ("USERS"). Run INSTALL once.
1.1  The soft "shk" at the start and end of each line is gone, and
     the pauses between words are now silent (no faint ticking).
1.0  First release.


Public domain (Unlicense). Source and details:
https://github.com/phiber1/proj-speech
The voice's parameters come from GmEsoft's SP0256 / CTS256A-AL2
emulator. Tested in the VMC10 emulator; reports from real hardware
are welcome.
