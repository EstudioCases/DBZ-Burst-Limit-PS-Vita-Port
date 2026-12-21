#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define npx (528u*232u)
/* Encoder only. A single packed add per changed pixel on the player.
 * The quantizer never allows a carry or borrow across colour channels. */
static unsigned char prev[4*npx];
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

static unsigned char quant[256][256];
static unsigned hist[32768], dct[256], map[32768];
EXPORT void tr_init(int step) {
 for(int x=0;x<256;x++)for(int y=0;y<256;y++){
  int mag=abs(y-x),q=(mag+step/2)/step;
  if((x+q*step>255&&y>x)||(x-q*step<0&&y<x))q--;
  quant[x][y]=(unsigned char)((q>=16||q<0)?255:(y<x?16-q:16+q));
 }
 memset(dct,0,sizeof dct);memset(hist,0,sizeof hist);memset(map,0,sizeof map);
}
EXPORT void tr_table(unsigned step,uint32_t *dst) {
 for(unsigned j=0;j<175;j++){
  unsigned k=0;
  for(unsigned i=1;i<32768;i++)if(hist[i]>hist[k])k=i;
  if(!hist[k])break;
  hist[k]=0;map[k]=j+81;
  unsigned r=(k&31)-16,g=((k>>5)&31)-16,b=(k>>10)-16;
  dct[j+81]=(r+256u*g+65536u*b)*step;
 }
 for(unsigned i=0;i<256;i++)dst[i]=dct[i];
}
EXPORT unsigned tr_encode(const unsigned char *cur,uint8_t *o,int first,int dry,unsigned q) {
 unsigned sk=0;
 uint8_t *orig=o;
 if(first){memcpy(prev,cur,sizeof prev);memcpy(o,cur,sizeof prev);return (unsigned)sizeof prev;}
 uint8_t *p=prev;
 for(unsigned i=0;i<npx;i++,p+=4,cur+=4) {
  unsigned d0=cur[0]-p[0],d1=cur[1]-p[1],d2=cur[2]-p[2];
  if(d0+q<=2*q && d1+q<=2*q && d2+q<=2*q){sk++;continue;}
  unsigned ri=quant[p[0]][cur[0]],gi=quant[p[1]][cur[1]],bi=quant[p[2]][cur[2]];
  unsigned ix=(ri|gi|bi)<32?(ri+(gi<<5)+(bi<<10)):0;
  unsigned tag=map[ix];
  if(dry){
    if(ix)hist[ix]++;
    memcpy(p,cur,4);sk=0;continue;
  }
  if(sk && sk<=5 && tag>=81 && tag<89){*o++= (uint8_t)((sk-1)*8+tag-81+41);sk=0;}
  else{
   if(sk){ if(sk<=37)*o++=(uint8_t)sk; else if(sk<=65535){*o++=38;*o++=(uint8_t)sk;*o++=(uint8_t)(sk>>8);}else{*o++=39;*o++=(uint8_t)sk;*o++=(uint8_t)(sk>>8);*o++=(uint8_t)(sk>>16);}sk=0;}
   *o++=(uint8_t)(tag?tag:40);
  }
  if(tag){uint32_t val;memcpy(&val,p,4);val+=dct[tag];memcpy(p,&val,4);}
  else{*o++=*p=cur[0];*o++=p[1]=cur[1];*o++=p[2]=cur[2];}
 }
 return (unsigned)(o-orig);
}
EXPORT const uint8_t *tr_pixels(void){return prev;}
