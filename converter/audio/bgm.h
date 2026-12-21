#ifndef BL_BGM_H
#define BL_BGM_H
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum { BL_BGM_RATE = 48000, BL_BGM_STEREO = 2, BL_BGM_RAW = 6 };
typedef struct BlBgm BlBgm;
typedef struct BlBgmInfo {
    unsigned tracks, segments;
    uint32_t samples[3]; /* Frames per segment. 1 = one shot, 3 = intro/body/end. */
} BlBgmInfo;

/* Stream directly from the PAL BGM.AFS. Track is zero based. NULL on failure. */
BlBgm *bl_bgm_open(const char *path, unsigned track, int loop);
/* Also used for the AIX stream inside PAL full-motion videos. */
BlBgm *bl_bgm_open_aix(const char *path);
const BlBgmInfo *bl_bgm_info(const BlBgm *stream);
void bl_bgm_loop(BlBgm *stream, int enable);
/* S16 interleaved at 48 kHz. Choose BL_BGM_RAW for the three original pairs
 * or BL_BGM_STEREO for the handheld mix. Returns frames, 0 at EOF or -1. */
int bl_bgm_read(BlBgm *stream, int16_t *out, int frames, int channels);
void bl_bgm_close(BlBgm *stream);

#ifdef __cplusplus
}
#endif
#endif
