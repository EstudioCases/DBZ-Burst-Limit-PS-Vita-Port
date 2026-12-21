#ifndef BL_CONVERTER_WINFILE
#define BL_CONVERTER_WINFILE
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
static FILE *bl_open_utf8(const char *path, const wchar_t *mode) {
    FILE *f = NULL;
    int nchars = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, NULL, 0);
    if (nchars > 0) {
        wchar_t *wide = (wchar_t*)malloc(sizeof(wchar_t) * (size_t)nchars);
        if (wide) {
            if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, nchars))
                f = _wfopen(wide, mode);
            free(wide);
        }
    }
    return f;
}
#define BL_OPEN_RB(path) bl_open_utf8((path), L"rb")
#else
#define BL_OPEN_RB(path) fopen((path), "rb")
#endif
#endif
