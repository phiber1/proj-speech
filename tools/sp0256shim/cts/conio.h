/* conio.h shim: the CTS256A-AL2 emulator's console (used only by its
 * interactive debugger and keyboard checks; text comes in on stdin) */
#pragma once
#include <stdio.h>
static inline int _kbhit(void) { return 0; }
static inline int _getch(void) { return getchar(); }
static inline int _putch(int c) { return putchar(c); }
static inline int _cputs(const char *s) { return fputs(s, stdout); }
static inline int _ungetch(int c) { return ungetc(c, stdin); }
#include <stdarg.h>
static inline int _vcprintf(const char *f, va_list a) { return vprintf(f, a); }
