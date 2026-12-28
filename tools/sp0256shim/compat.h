/* the Microsoft "secure" CRT calls this program uses, on a POSIX libc */
#pragma once
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <errno.h>
#define _strcmpi strcasecmp
#define sscanf_s sscanf
#define strerror_s(buf, e) (strncpy((buf), strerror(e), sizeof (buf) - 1), (buf)[sizeof (buf) - 1] = 0)
#define _flushall() fflush(NULL)
#define fopen_s(pf, name, mode) ((*(pf) = fopen((name), (mode))) ? 0 : errno)
#define strncat_s(d, n, s, c) strncat((d), (s), (c))
#ifndef SIGBREAK
#define SIGBREAK SIGQUIT
#endif
