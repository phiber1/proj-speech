/* no audio device: the wave file writer is all we use */
#include "Win32Audio.h"
CFUNC void queueWaveBuffer(unsigned char *, unsigned long) {}
CFUNC void initWaveOutDevice(unsigned long) {}
CFUNC void closeWaveOutDevice() {}
static long n_;
CFUNC long getWaveBuffersCounter() { return 0; }
CFUNC void setWaveBuffersCounter(long n) { n_ = n; }
