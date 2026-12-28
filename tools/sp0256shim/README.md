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
