#include "winfile.h"
#include "voice.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct BlVoice {
    FILE *file;
    uint32_t rate, count, next;
    uint32_t start[2],samples[2];
    int history[2][2];
    unsigned segment,segments,loopable,loop;
    int a, b, last, prev, step;
    unsigned char frame[18];
    int mode, phase, sample, following, last_sample, finished;
};

static unsigned be16(const unsigned char *p) { return p[0]*256u+p[1]; }
static uint32_t be32(const unsigned char *p) { return (be16(p)<<16)|be16(p+2); }
static int clamp(int x) { return x<-32768 ? -32768 : x>32767 ? 32767 : x; }

static int voice_segment(BlVoice *v,unsigned i) {
    if (fseek(v->file,(long)v->start[i],SEEK_SET)) return -1;
    v->segment=i;
    v->next=0;
    v->last=v->history[i][0];
    v->prev=v->history[i][1];
    return 0;
}

BlVoice *bl_voice_open(const char *path, uint32_t offset, uint32_t size) {
    unsigned char h[88],adx[40];
    BlVoice *v;
    long total;
    uint32_t data,previous=0;
    unsigned i;
    if (!path || size<156 || size>0x400000u || offset>0x7fffffffu-size) return NULL;
    v=(BlVoice *)calloc(1,sizeof *v);
    if (!v) return NULL;
    v->file=BL_OPEN_RB(path);
    if (!v->file || fseek(v->file,0,SEEK_END) || (total=ftell(v->file))<0 ||
        offset+size>(uint32_t)total || fseek(v->file,(long)offset,SEEK_SET) ||
        fread(h,1,sizeof h,v->file)!=sizeof h) goto fail;
    /* AAX schema in the PAL banks: up to two rows of data offset, length
     * and lpflg. A two-row cue has an intro and a repeating ambience. */
    v->segments=be32(h+28);
    if (memcmp(h,"@UTF",4) || be32(h+4)!=size-8 || be32(h+8)!=34 ||
        !v->segments || v->segments>2 || be16(h+24)!=2 || be16(h+26)!=9 ||
        be32(h+12)!=34+9*v->segments || be32(h+16)!=64+8*v->segments ||
        memcmp(h+49+9*v->segments,"AAX",3)) goto fail;
    data=8+be32(h+16);
    for (i=0;i<v->segments;i++) {
        const unsigned char *row=h+42+9*i;
        uint32_t pos=be32(row),bytes=be32(row+4);
        if (pos<previous || (!i && pos) || pos>size-data || bytes>size-data-pos ||
            bytes<76 || row[8]>1 || (v->segments==2 && row[8]!=i)) goto fail;
        previous=pos+bytes;
        if (fseek(v->file,(long)(offset+data+pos),SEEK_SET) ||
            fread(adx,1,sizeof adx,v->file)!=sizeof adx ||
            be32(adx)!=0x80000024u || be32(adx+4)!=0x03120401u ||
            be32(adx+16)!=0x01f40400u || memcmp(adx+34,"(c)CRI",6)) goto fail;
        if (i && v->rate!=be32(adx+8)) goto fail;
        v->rate=be32(adx+8);
        v->samples[i]=be32(adx+12);
        if (!v->samples[i] || v->samples[i]>((bytes-58)/18)*32) goto fail;
        v->count+=v->samples[i];
        v->start[i]=offset+data+pos+40;
        v->history[i][0]=(int)(be16(adx+24)^32768u)-32768;
        v->history[i][1]=(int)(be16(adx+26)^32768u)-32768;
        v->loopable=row[8];
    }
    switch (v->rate) {
        case 8000: v->a=4507; v->b=-1240; break;
        case 22050: v->a=6569; v->b=-2634; break;
        case 24000: v->a=6687; v->b=-2729; break;
        case 44100: v->a=7334; v->b=-3283; break;
        case 48000: v->a=7400; v->b=-3342; break;
        default: goto fail;
    }
    if (voice_segment(v,0)) goto fail;
    return v;
fail:
    bl_voice_close(v);
    return NULL;
}

void bl_voice_close(BlVoice *v) {
    if (v && v->file) fclose(v->file);
    free(v);
}
unsigned bl_voice_rate(const BlVoice *v) { return v ? v->rate : 0; }
unsigned bl_voice_samples(const BlVoice *v) { return v ? v->count : 0; }
void bl_voice_loop(BlVoice *v,int enable) {
    if (v) v->loop=v->loopable && enable;
}

static int decode(BlVoice *v, int *out) {
    unsigned k;
    int d,p;
    if (v->next>=v->samples[v->segment]) {
        unsigned i=v->segment+1;
        if (i==v->segments) {
            if (!v->loop) return 0;
            i=v->segment;
        }
        if (voice_segment(v,i)) return -1;
    }
    k=v->next%32;
    if (!k) {
        if (fread(v->frame,1,18,v->file)!=18 || (v->frame[0]&128)) return -1;
        v->step=(int)be16(v->frame)+1;
    }
    d=(v->frame[2+k/2]>>(k%2 ? 0 : 4)) & 15;
    if (d>=8) d-=16;
    p=(int)((unsigned)(v->a*v->last + v->b*v->prev + 0x20000000)>>12)-131072;
    v->prev=v->last;
    v->last=clamp(p+v->step*d);
    *out=v->last;
    v->next++;
    return 1;
}

int bl_voice_read(BlVoice *v, int16_t *mono, int count) {
    int i;
    if (!v || !mono || count<0 || (v->mode && v->mode!=1)) return -1;
    v->mode=1;
    for (i=0;i<count;i++) {
        int value, rc=decode(v,&value);
        if (rc<0) { v->mode=-1; return -1; }
        if (!rc) break;
        mono[i]=(int16_t)value;
    }
    return i;
}

int bl_voice_mix(BlVoice *v, int16_t *dst, int count, unsigned gain) {
    int i,rc;
    if (!v || !dst || count<0 || gain>32768 || (v->mode && v->mode!=2)) return -1;
    if (!v->mode) {
        v->mode=2;
        if (decode(v,&v->sample)!=1) goto failed;
        rc=decode(v,&v->following);
        if (rc<0) goto failed;
        if (!rc) { v->following=v->sample; v->last_sample=1; }
    }
    for (i=0;i<count && !v->finished;i++) {
        int value=(v->sample*(48000-v->phase)+v->following*v->phase)/48000;
        value=(value*(int)gain)/32768;
        dst[0]=(int16_t)clamp(dst[0]+value);
        dst[1]=(int16_t)clamp(dst[1]+value);
        dst+=2;
        v->phase+=(int)v->rate;
        if (v->phase>=48000) {
            v->phase-=48000;
            if (v->last_sample) { v->finished=1; continue; }
            v->sample=v->following;
            rc=decode(v,&v->following);
            if (rc<0) goto failed;
            if (!rc) v->last_sample=1;
        }
    }
    return i;
failed:
    v->mode=-1;
    return -1;
}
