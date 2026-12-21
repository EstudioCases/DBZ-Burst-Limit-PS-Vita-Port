#include "winfile.h"
/* CRI AFS -> AIX -> ADX v4. This reader deliberately checks the PAL profile
 * instead of silently interpreting other CRI game formats as this one. */
#include "bgm.h"
#include "stereo.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { PACKET = 2700, FRAME = 32, PAIR_BYTES = 36 };
struct BlBgm {
    FILE *file;
    BlBgmInfo info;
    uint32_t start[3], bytes[3], remaining, frames_left;
    unsigned segment;
    int loop, failed;
    int history[6][2];
    unsigned offset, limit, pos, count;
    unsigned char layer[3][PACKET];
    int16_t pcm[FRAME][6];
};

static uint32_t le(const unsigned char *p) {
    return p[0] | p[1]<<8 | p[2]<<16 | (uint32_t)p[3]<<24;
}
static unsigned be16(const unsigned char *p) { return p[0]*256u + p[1]; }
static uint32_t be(const unsigned char *p) { return (be16(p)<<16) | be16(p+2); }
static int signed16(const unsigned char *p) { return (int)(be16(p)^32768u)-32768; }
static int read_at(FILE *fp, uint32_t off, void *out, size_t n) {
    return fseek(fp, (long)off, SEEK_SET)==0 && fread(out,1,n,fp)==n;
}

/* Data for a single time span is stored as three adjacent AIX packets.
 * Verify matching sequence numbers and payload sizes before decoding. */
static int packet(BlBgm *s, int header) {
    unsigned char tag[16];
    uint32_t seq=0;
    unsigned i, len;
    for (i=0;i<3;i++) {
        if (s->remaining<16 || fread(tag,1,16,s->file)!=16) return 0;
        len=be16(tag+10);
        if (memcmp(tag,"AIXP",4) || tag[8]!=i || tag[9]!=3 ||
            be(tag+4)!=len+8 || len+16>s->remaining || !len || len>PACKET)
            return 0;
        if (i==0) { seq=be(tag+12); s->limit=len; }
        else if (be(tag+12)!=seq || len!=s->limit) return 0;
        if (header ? (len!=40 || seq!=0xffffffffu) :
                     (len%PAIR_BYTES!=0 || seq>=0xfffffffeu)) return 0;
        if (fread(s->layer[i],1,len,s->file)!=len) return 0;
        s->remaining-=len+16;
    }
    s->offset=0;
    return 1;
}

static int enter(BlBgm *s, unsigned id) {
    unsigned i;
    if (fseek(s->file,(long)s->start[id],SEEK_SET)) return 0;
    s->segment=id;
    s->remaining=s->bytes[id];
    s->frames_left=s->info.samples[id];
    if (!packet(s,1)) return 0;
    for (i=0;i<3;i++) {
        const unsigned char *a=s->layer[i];
        if (be(a)!=0x80000024u || be(a+4)!=0x03120402u ||
            be(a+8)!=BL_BGM_RATE || be(a+12)!=s->frames_left ||
            be(a+16)!=0x01f40400u || memcmp(a+34,"(c)CRI",6)) return 0;
        /* ADX v4 stores the two preceding samples of each channel. */
        s->history[2*i][0]=signed16(a+24);
        s->history[2*i][1]=signed16(a+26);
        s->history[2*i+1][0]=signed16(a+28);
        s->history[2*i+1][1]=signed16(a+30);
    }
    s->offset=s->limit;
    s->pos=s->count=0;
    return 1;
}

static int parse(BlBgm *s, unsigned track, int aix) {
    unsigned char buf[128];
    unsigned n,i;
    uint32_t base, size, last, layer_pos;
    long total;
    FILE *f=s->file;
    if (fseek(f,0,SEEK_END) || (total=ftell(f))<16 || total>0x7fffffffL) return 0;
    if (aix) {
        s->info.tracks=1;
        base=0;
        size=(uint32_t)total;
    } else {
        if (!read_at(f,0,buf,8) || memcmp(buf,"AFS\0",4)) return 0;
        s->info.tracks=le(buf+4);
        if (track>=s->info.tracks || s->info.tracks>((uint32_t)total-8)/8 ||
            !read_at(f,8+track*8,buf,8)) return 0;
        base=le(buf);
        size=le(buf+4);
        if (base<8+s->info.tracks*8) return 0;
    }
    if (base>(uint32_t)total || size>(uint32_t)total-base ||
        size<sizeof buf || !read_at(f,base,buf,sizeof buf) ||
        memcmp(buf,"AIXF",4) || be(buf+8)!=0x01000014u || be(buf+12)!=2048)
        return 0;
    n=be16(buf+24);
    if (n!=1 && n!=3) return 0;
    s->info.segments=n;
    layer_pos=48+16*n;
    if (buf[layer_pos]!=3) return 0;
    for (i=0;i<3;i++)
        if (be(buf+layer_pos+8+i*8)!=BL_BGM_RATE || buf[layer_pos+12+i*8]!=2)
            return 0;
    if (be(buf+4)>size-8) return 0;
    last=be(buf+4)+8;
    for (i=0;i<n;i++) {
        const unsigned char *seg=buf+32+i*16;
        uint32_t off=be(seg), len=be(seg+4), samples=be(seg+8);
        if (off<sizeof buf || off!=last || off>size || len>size-off ||
            !samples || samples>len || be(seg+12)!=BL_BGM_RATE) return 0;
        s->start[i]=base+off;
        s->bytes[i]=len;
        s->info.samples[i]=samples;
        last=off+len;
    }
    return enter(s,0);
}

static BlBgm *open_stream(const char *path, unsigned track, int loop, int aix) {
    BlBgm *s;
    if (!path) return NULL;
    s=(BlBgm *)calloc(1,sizeof *s);
    if (!s) return NULL;
    s->file=BL_OPEN_RB(path);
    s->loop=loop;
    if (!s->file || !parse(s,track,aix)) {
        bl_bgm_close(s);
        return NULL;
    }
    return s;
}
BlBgm *bl_bgm_open(const char *path, unsigned track, int loop) {
    return open_stream(path,track,loop,0);
}
BlBgm *bl_bgm_open_aix(const char *path) { return open_stream(path,0,0,1); }

const BlBgmInfo *bl_bgm_info(const BlBgm *s) { return s ? &s->info : NULL; }
void bl_bgm_loop(BlBgm *s, int enable) { if (s) s->loop=enable; }
void bl_bgm_close(BlBgm *s) {
    if (s && s->file) fclose(s->file);
    free(s);
}

static int16_t clamp16(int v) {
    return (int16_t)(v<-32768 ? -32768 : v>32767 ? 32767 : v);
}

static int decode_frame(BlBgm *s) {
    unsigned ch,t;
    if (!s->frames_left) {
        unsigned next=s->segment+1;
        if (s->segment==1 && s->loop) next=1;
        if (next>=s->info.segments) return 0;
        if (!enter(s,next)) return -1;
    }
    if (s->offset==s->limit && !packet(s,0)) return -1;
    for (ch=0;ch<6;ch++) {
        const unsigned char *a=s->layer[ch/2]+s->offset+18*(ch%2);
        int x=s->history[ch][0], y=s->history[ch][1];
        int step=(int)be16(a)+1;
        if (step>32768) return -1;
        for (t=0;t<FRAME;t++) {
            int nibble=(a[2+t/2]>>((1-(t&1))*4)) & 15;
            /* Q12 coefficients for a 500 Hz cutoff at 48000 Hz, truncated.
             * Unsigned shift after bias gives floor even on non-ARM hosts. */
            int pred=(int)((unsigned)(7400*x-3342*y+0x20000000)>>12)-131072;
            if (nibble>=8) nibble-=16;
            y=x;
            x=clamp16(pred+nibble*step);
            s->pcm[t][ch]=(int16_t)x;
        }
        s->history[ch][0]=x;
        s->history[ch][1]=y;
    }
    s->offset+=PAIR_BYTES;
    s->pos=0;
    s->count=s->frames_left<FRAME ? s->frames_left : FRAME;
    s->frames_left-=s->count;
    return 1;
}

int bl_bgm_read(BlBgm *s, int16_t *out, int frames, int channels) {
    int done=0;
    if (!s || !out || frames<0 || (channels!=2 && channels!=6) || s->failed)
        return -1;
    while (done<frames) {
        int16_t *v;
        if (s->pos==s->count) {
            int rc=decode_frame(s);
            if (rc<0) { s->failed=1; return -1; }
            if (!rc) break;
        }
        v=s->pcm[s->pos++];
        if (channels==6) memcpy(out,v,6*sizeof *v);
        else {
            /* AIX pairs in PAL music and movies: FL/FR, SL/SR, FC/LFE. */
            const float scale=1.0f/32768.0f;
            out[0]=bl_stereo_side(v[0]*scale,v[4]*scale,v[2]*scale);
            out[1]=bl_stereo_side(v[1]*scale,v[4]*scale,v[3]*scale);
        }
        out+=channels;
        done++;
    }
    return done;
}
