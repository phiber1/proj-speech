/* windows.h shim: only Sleep() is used */
#pragma once
#include <unistd.h>
static inline void Sleep(unsigned long ms) { usleep(ms * 1000); }
