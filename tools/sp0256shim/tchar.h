/* tchar.h shim for a native (non-Windows) build */
#pragma once
typedef char _TCHAR;
#define _tmain main
#define _T(x) x
