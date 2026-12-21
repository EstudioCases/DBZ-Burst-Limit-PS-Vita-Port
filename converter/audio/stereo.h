#ifndef BL_STEREO_H
#define BL_STEREO_H
#include <stdint.h>

/* Lo/Ro for one side of the handheld output. Inputs are normalized PCM.
 * Keep the same headroom and omit the LFE channel in both playback paths. */
static int16_t bl_stereo_side(float front,float center,float surround) {
    float x=(front+0.70710678f*(center+surround))*0.58578644f;
    if (x>=1.0f) return 32767;
    if (x<=-1.0f) return -32768;
    return (int16_t)(x*32768.0f);
}
#endif
