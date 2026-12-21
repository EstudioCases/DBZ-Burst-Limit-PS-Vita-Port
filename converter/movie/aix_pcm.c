/* Desktop utility for the PAL movie converter. Little endian hosts only. */
#include "../audio/bgm.h"
#include <stdio.h>
#include <stdlib.h>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
int wmain(int argc, wchar_t **argv) {
    char input[32768];
    if (argc != 3 || !WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, argv[1], -1, input, sizeof(input), NULL, NULL)) return 1;
#else
int main(int argc, char **argv) {
    const char *input = argc == 3 ? argv[1] : NULL;
#endif
    BlBgm *stream;
    FILE *pcm;
    int16_t block[4096*2];
    int count, rc=0;
    uint16_t endian=1;
    if (argc!=3 || *(const unsigned char *)&endian!=1) return 1;
    stream=bl_bgm_open_aix(input);
    if (!stream) { fputs("Invalid AIX audio stream\n",stderr); return 2; }
#if defined(_WIN32)
    pcm=_wfopen(argv[2], L"wb");
#else
    pcm=fopen(argv[2],"wb");
#endif
    if (!pcm) { bl_bgm_close(stream); return 3; }
    while ((count=bl_bgm_read(stream,block,4096,2))>0) {
        if (fwrite(block,4,count,pcm)!=(size_t)count) { rc=4; break; }
    }
    if (fclose(pcm) || count<0) rc=5;
    bl_bgm_close(stream);
    return rc;
}
