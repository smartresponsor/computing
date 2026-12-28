#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <inttypes.h>
#include <errno.h>
#define G 64u
#define OLD 22u
#define NEW 19u
#define P27 UINT64_C(7450580596923828125)
#define P10 UINT64_C(9765625)
static int dec_old(const uint8_t *p, uint8_t *o) {
    for (size_t i=0;i<21;i++) {
        unsigned v=p[i];if(v>=125)return 0;
        o[3*i]=(uint8_t)(v%5);v/=5;o[3*i+1]=(uint8_t)(v%5);o[3*i+2]=(uint8_t)(v/5);
    }
    if(p[21]<60||p[21]>64)return 0;
    o[63]=(uint8_t)(p[21]-60);return 1;
}
static uint64_t getle(const uint8_t *p, size_t n) {
    uint64_t v=0;for(size_t i=0;i<n;i++)v|=((uint64_t)p[i])<<(8*i);return v;
}
static void putle(uint8_t *p,uint64_t v,size_t n) {
    for(size_t i=0;i<n;i++){p[i]=(uint8_t)(v&255);v>>=8;}
}
static int dec_new(const uint8_t *p,uint8_t *o) {
    uint64_t x=getle(p,8),y=getle(p+8,8),z=getle(p+16,3);
    if(x>=P27||y>=P27||z>=P10)return 0;
    for(size_t i=0;i<27;i++){o[i]=(uint8_t)(x%5);x/=5;o[i+27]=(uint8_t)(y%5);y/=5;}
    for(size_t i=0;i<10;i++){o[i+54]=(uint8_t)(z%5);z/=5;}
    return (x|y|z)==0;
}
static void enc_old(const uint8_t *x,uint8_t *p) {
    for(size_t i=0;i<21;i++)p[i]=(uint8_t)(x[3*i]+5*x[3*i+1]+25*x[3*i+2]);
    p[21]=(uint8_t)(x[63]+60);
}
static void enc_new(const uint8_t *x,uint8_t *p) {
    uint64_t a=0,b=0,c=0;for(size_t i=27;i>0;i--){a=a*5+x[i-1];b=b*5+x[i+26];}
    for(size_t i=10;i>0;i--)c=c*5+x[i+53];
    putle(p,a,8);putle(p+8,b,8);putle(p+16,c,3);
}
static int fixture(const uint8_t *x) {
    uint8_t old[OLD],new[NEW],a[G],b[G];
    enc_old(x,old);enc_new(x,new);
    return dec_old(old,a)&&dec_new(new,b)&&memcmp(a,x,G)==0&&memcmp(b,x,G)==0;
}
static int fixtures(void) {
    uint8_t x[G],a[G],p[NEW],o[OLD];uint32_t s=20261228;
    for(unsigned v=0;v<5;v++){memset(x,(int)v,G);if(!fixture(x))return 0;}
    for(size_t j=0;j<G;j++)for(unsigned v=0;v<5;v++){memset(x,0,G);x[j]=(uint8_t)v;if(!fixture(x))return 0;}
    for(size_t k=0;k<4096;k++){for(size_t j=0;j<G;j++){s^=s<<13;s^=s>>17;s^=s<<5;x[j]=(uint8_t)(s%5);}if(!fixture(x))return 0;}
    memset(p,0,NEW);putle(p,P27,8);if(dec_new(p,a))return 0;
    memset(p,0,NEW);putle(p+8,P27,8);if(dec_new(p,a))return 0;
    memset(p,0,NEW);putle(p+16,P10,3);if(dec_new(p,a))return 0;
    memset(o,0,OLD);o[21]=59;if(dec_old(o,a))return 0;
    o[21]=65;if(dec_old(o,a))return 0;
    o[21]=60;o[0]=125;if(dec_old(o,a))return 0;
    return 1;
}
static uint8_t *load(const char *path,size_t expected) {
    FILE *f=fopen(path,"rb");if(!f)return NULL;uint8_t *buf=malloc(expected);
    if(!buf){fclose(f);return NULL;}
    if(fread(buf,1,expected,f)!=expected||fgetc(f)!=EOF||ferror(f)){free(buf);fclose(f);return NULL;}
    fclose(f);return buf;
}
static int all(const uint8_t *p,uint8_t *o,size_t n,int dense) {
    for(size_t i=0;i<n;i++){
        if(!(dense?dec_new(p+NEW*i,o+G*i):dec_old(p+OLD*i,o+G*i)))return 0;
    }return 1;
}
static uint64_t ns(void) {
    struct timespec t;if(clock_gettime(CLOCK_MONOTONIC_RAW,&t)!=0)return 0;
    return (uint64_t)t.tv_sec*UINT64_C(1000000000)+(uint64_t)t.tv_nsec;
}
int main(int argc,char **argv) {
    if(argc!=4||!fixtures()){fputs("FIXTURE_OR_ARGUMENT_FAILURE\n",stderr);return 1;}
    char *end=NULL;errno=0;unsigned long long n0=strtoull(argv[3],&end,10);
    if(errno||!end||*end||n0!=1658880ull||n0>SIZE_MAX/G)return 2;
    size_t n=(size_t)n0;uint8_t *old=load(argv[1],n*OLD),*dense=load(argv[2],n*NEW);
    uint8_t *ref=malloc(n*G),*out=malloc(n*G);
    if(!old||!dense||!ref||!out){free(old);free(dense);free(ref);free(out);return 3;}
    if(!all(old,ref,n,0)||!all(dense,out,n,1)||memcmp(ref,out,n*G)!=0){fputs("DECODE_PARITY_FAILURE\n",stderr);return 4;}
    printf("C_PARITY_PASS groups=%zu digits=%zu fixtures=4421\n",n,n*G);
    for(size_t i=0;i<7;i++){
        uint64_t dt[2]={0,0};
        for(int j=0;j<2;j++){
            int k=((i&1u)!=0)?1-j:j;const uint8_t *p=k?dense:old;
            uint64_t a=ns();if(!a||!all(p,out,n,k))return 5;
            uint64_t b=ns();if(b<=a||memcmp(ref,out,n*G)!=0)return 6;dt[k]=b-a;
        }
        printf("CODEC_PAIR %zu %" PRIu64 " %" PRIu64 "\n",i,dt[0],dt[1]);
    }
    free(old);free(dense);free(ref);free(out);return 0;
}

