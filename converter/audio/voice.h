#ifndef BL_VOICE_H
#define BL_VOICE_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct BlVoice BlVoice;
/* Offset and length refer to one uncompressed AAX, either its own Synth
 * entry or the SOUND_ELEMENT data inside an uncompressed PAL CSB. */
BlVoice *bl_voice_open(const char *cpk_path, uint32_t offset, uint32_t length);
void bl_voice_close(BlVoice *v);
unsigned bl_voice_rate(const BlVoice *v);
/* Samples in one complete pass. Loop playback is off until explicitly
 * enabled and repeats only the ADX row marked by the original lpflg. */
unsigned bl_voice_samples(const BlVoice *v);
void bl_voice_loop(BlVoice *v, int enable);
/* Choose one output mode per instance. Count is in sample frames.
 * Return number written, 0 at EOF, -1 if invalid or truncated. */
int bl_voice_read(BlVoice *v, int16_t *mono, int count);
int bl_voice_mix(BlVoice *v, int16_t *stereo48k, int count, unsigned gain_q15);

#ifdef __cplusplus
}
#endif
#endif
