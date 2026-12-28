# A native build of the SP0256 emulator

For dumping the SP0256-AL2's 64 allophones as WAV files (`make allophones`),
from a clone of [SP0256_CTS256A-AL2](https://github.com/GmEsoft/SP0256_CTS256A-AL2)
in `SP0256_CTS256A-AL2/` (not part of this repository). The clone is built
unchanged: these files stand in for the Windows-only parts.

- `tchar.h`, `windows.h`: the two Windows headers it includes (only
  `_tmain`/`_TCHAR` and `Sleep` are used);
- `compat.h` (force-included): the Microsoft "secure" C library calls it
  uses, on a POSIX libc;
- `stub_audio.cpp`: the audio device, replaced by nothing (the WAV writer
  is all we use).

The CTS256A-AL2 emulator (`make` builds `build/cts256`) needs a few more:
`cts/conio.h`, `cts/io.h`, `cts/dos.h` and `cts/sys\stat.h` (its Windows
console and file headers; the backslash is in the file's name, as in its
`#include`), and `cts/Ram.h`, `cts/Rom.h`, `cts/disassembler.h`, which
include the real headers under their actual case.

`tools/sp0256frames/` (`make` builds `build/sp0256frames`) includes the
emulator core and prints every frame of every allophone.
