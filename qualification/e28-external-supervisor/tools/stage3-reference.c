/* Independent scalar Stage 3 fixture generator and i64 oracle, CPU only.
 * E04 xorshift64 continuity; no CUDA, no model weights, no timing claim. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>

static void require(int ok, const char *why) { if (!ok) { fprintf(stderr,"%s\n",why); exit(1); } }
static uint8_t sample(uint64_t *s) {
    *s ^= *s << 13; *s ^= *s >> 7; *s ^= *s << 17;
    return (uint8_t)*s;
}
static int8_t signed_byte(uint8_t v) {
    return (int8_t)(v < 128 ? (int)v : (int)v - 256);
}
static void save(const char *dir, const char *tag, const char *suffix, const void *data, size_t count) {
    char path[4096];
    int len=snprintf(path,sizeof path,"%s/%s.%s",dir,tag,suffix);
    require(len>0 && (size_t)len<sizeof path,"PATH");
    FILE *f=fopen(path,"wbx");require(f!=NULL,"OPEN");
    require(fwrite(data,1,count,f)==count && fclose(f)==0,"WRITE");
}
int main(int argc, char **argv) {
    require(argc==2,"OUTPUT_DIRECTORY_REQUIRED");
    const size_t dims[4][2]={{1024,1024},{2560,2560},{6912,2560},{2560,6912}};
    for (size_t d=0;d<4;d++) for (int base=3;base<=5;base+=2) {
        size_t m=dims[d][0],k=dims[d][1],g=base==3?5:3,stride=(k+g-1)/g;
        int off=base/2;uint64_t seed=20261220;
        int8_t *w=malloc(m*k),*x=malloc(4*k);
        uint8_t *packed=malloc(m*stride),*y=malloc(4*m*8);
        require(w&&x&&packed&&y,"ALLOC");
        for(size_t i=0;i<m*k;i++)w[i]=(int8_t)((int)(sample(&seed)%(unsigned)base)-off);
        for(size_t i=0;i<4*k;i++)x[i]=signed_byte(sample(&seed));
        for(size_t r=0;r<m;r++)for(size_t c=0;c<stride;c++){
            unsigned code=0,pow=1;
            for(size_t j=0;j<g;j++){
                size_t col=c*g+j;
                code+=(unsigned)((col<k?w[r*k+col]:0)+off)*pow;
                pow*=(unsigned)base;
            }
            require(code<256,"PACK");packed[r*stride+c]=(uint8_t)code;
        }
        for(size_t b=0;b<4;b++)for(size_t r=0;r<m;r++){
            int64_t sum=0;
            for(size_t c=0;c<k;c++)sum+=(int64_t)x[b*k+c]*(int64_t)w[r*k+c];
            uint64_t bits=(uint64_t)sum;
            for(size_t j=0;j<8;j++) y[(b*m+r)*8+j]=(uint8_t)(bits>>(8*j));
        }
        char tag[128];int len=snprintf(tag,sizeof tag,"s3-%s-%zux%zu",base==3?"ternary":"pentary",m,k);
        require(len>0&&(size_t)len<sizeof tag,"TAG");
        save(argv[1],tag,"w.i8",w,m*k);save(argv[1],tag,"x.i8",x,4*k);
        save(argv[1],tag,"packed.u8",packed,m*stride);save(argv[1],tag,"y.i64le",y,4*m*8);
        printf("%s %zu %zu %zu\n",tag,m*k,m*stride,4*m*8);
        free(w);free(x);free(packed);free(y);
    }
    return 0;
}
