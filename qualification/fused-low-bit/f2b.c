/* All decoders, fixtures, independent oracle and inputs inherited from F1. */
#define FUSED_F1_ENTRY f1_benchmark_main
#include "f1.c"
#include <immintrin.h>
static int32_t simd_dot(const uint8_t *w,const int8_t *x){
    __m256i ones=_mm256_set1_epi16(1),twos=_mm256_set1_epi8(2),s=_mm256_setzero_si256();
    for(size_t k=0;k<64;k+=32){
        __m256i ww=_mm256_loadu_si256((const __m256i *)(const void *)(w+k));
        __m256i xx=_mm256_loadu_si256((const __m256i *)(const void *)(x+k));
        /* digits 0..4, activations -128..127; pair magnitude <=1024,
           no signed-int16 saturation in maddubs or the correction. */
        __m256i p=_mm256_sub_epi16(_mm256_maddubs_epi16(ww,xx),_mm256_maddubs_epi16(twos,xx));
        s=_mm256_add_epi32(s,_mm256_madd_epi16(p,ones));
    }
    int32_t a[8],n=0;_mm256_storeu_si256((__m256i *)(void *)a,s);
    for(size_t i=0;i<8;i++)n+=a[i];
    return n;
}
static int simd_fixtures(void){
    uint8_t w[64];int8_t x[64];uint32_t seed=20261228;
    for(unsigned v=0;v<5;v++)for(int a=-128;a<=127;a++){
        memset(w,(int)v,64);for(size_t k=0;k<64;k++)x[k]=(int8_t)a;
        if(simd_dot(w,x)!=dot(w,x))return 0;
    }
    for(size_t rep=0;rep<4096;rep++){
        for(size_t k=0;k<64;k++){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;w[k]=(uint8_t)(seed%5);
            seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;x[k]=(int8_t)((int)(seed%256)-128);}
        if(simd_dot(w,x)!=dot(w,x))return 0;
    }
    return 1;
}
static int simd_op(decoder f,const uint8_t *p,size_t stride,const uint8_t *pre,const int64_t *s,const int8_t *x,int64_t *out,size_t M,size_t K,size_t B){
    size_t kg=K/64;
    for(size_t m=0;m<M;m++){
        int64_t acc[4]={0};
        for(size_t g=0;g<kg;g++){
            size_t i=m*kg+g;uint8_t buf[64];const uint8_t *w;
            if(f){if(!f(p+i*stride,buf))return 0;w=buf;}else w=pre+i*64;
            for(size_t b=0;b<B;b++)acc[b]+=(int64_t)simd_dot(w,x+b*K+g*64)*s[i];
        }
        for(size_t b=0;b<B;b++)out[b*M+m]=acc[b];
    }
    return 1;
}

/* F2b: eight independent 19-bit fields, same 19-byte footprint. */
static uint32_t field8(const uint8_t *p,size_t j){
    size_t bit=j*19,byte=bit/8,sh=bit%8;
    uint32_t v=(uint32_t)p[byte]|(uint32_t)p[byte+1]<<8|(uint32_t)p[byte+2]<<16;
    if(sh>5)v|=(uint32_t)p[byte+3]<<24;
    return (v>>sh)&524287U;
}
static void setfield8(uint8_t *p,size_t j,uint32_t v){
    for(size_t k=0;k<19;k++){
        size_t bit=19*j+k;
        uint8_t mask=(uint8_t)(1U<<(bit%8));
        if((v>>k)&1U)p[bit/8]|=mask;
        else p[bit/8]&=(uint8_t)~mask;
    }
}
static int block8(uint32_t v,uint8_t *o){
    if(v>=390625U)return 0;
    uint32_t q=v/3125U;
    memcpy(o,lut5[v-q*3125U],5);
    memcpy(o+5,lut3[q],3);
    return 1;
}
static int decode8(const uint8_t *p,uint8_t *o){
    for(size_t j=0;j<8;j++)if(!block8(field8(p,j),o+8*j))return 0;
    return 1;
}
static void encode8(const uint8_t *w,uint8_t *p){
    memset(p,0,19);
    for(size_t j=0;j<8;j++){
        uint32_t v=0;for(size_t k=8;k>0;k--)v=v*5+w[8*j+k-1];
        setfield8(p,j,v);
    }
}
static int block_fixtures(void){
    uint8_t p[19]={0},out[64],digits[8];
    for(uint32_t v=0;v<390625U;v++){
        uint32_t q=v;
        for(size_t k=0;k<8;k++){digits[k]=(uint8_t)(q%5);q/=5;}
        if(!block8(v,out)||memcmp(out,digits,8))return 0;
        size_t j=v%8;setfield8(p,j,v);
        if(field8(p,j)!=v||!decode8(p,out)||memcmp(out+j*8,digits,8))return 0;
    }
    for(size_t j=0;j<8;j++){
        memset(p,0,19);setfield8(p,j,390625U);if(decode8(p,out))return 0;
        setfield8(p,j,524287U);if(decode8(p,out))return 0;
    }
    return 1;
}
static int matrix8(const uint8_t *old,const uint8_t *dense,const uint8_t *blocks,const uint8_t *sc,const uint8_t *ref,uint8_t *tmp,size_t M,size_t K,size_t B){
    size_t n=M*K/64;
    int64_t *s=malloc(n*sizeof(*s)),*want=malloc(B*M*sizeof(*want)),*got=malloc(B*M*sizeof(*got));
    int8_t *x=malloc(B*K);if(!s||!want||!got||!x)return 0;
    for(size_t i=0;i<n;i++)if(!scale_units(sc+2*i,&s[i])||s[i]>INT64_MAX/(256*(int64_t)K))return 0;
    uint32_t seed=20261228;
    for(size_t i=0;i<B*K;i++){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;x[i]=(int8_t)((int)(seed%256)-128);}
    oracle(ref,s,x,want,M,K,B);
    for(size_t rep=0;rep<8;rep++){
        uint64_t dur[6]={0},prep[2]={0};
        for(size_t j=0;j<6;j++){
            size_t a=(rep+j)%6;uint64_t start=ns();int ok=0;
            if(a<2){
                decoder f=a?decode8:fast22;const uint8_t *p=a?blocks:old;size_t stride=a?19:22;
                if(!unpack(f,p,tmp,n,stride))return 0;
                uint64_t mid=ns();if(mid<=start)return 0;prep[a]=mid-start;
                ok=simd_op(NULL,NULL,0,tmp,s,x,got,M,K,B);
            }else if(a==2)ok=simd_op(NULL,NULL,0,ref,s,x,got,M,K,B);
            else {
                decoder f=a==3?fast22:a==4?fast19:decode8;
                const uint8_t *p=a==3?old:a==4?dense:blocks;
                ok=simd_op(f,p,a==3?22:19,NULL,s,x,got,M,K,B);
            }
            uint64_t end=ns();if(!ok||end<=start||memcmp(want,got,B*M*sizeof(*got)))return 0;
            dur[a]=end-start;
        }
        printf("%s %zu %zu %zu %zu",rep?"OP":"WARMUP",M,K,B,rep?rep-1:0);
        for(size_t j=0;j<6;j++)printf(" %" PRIu64,dur[j]);
        printf(" %" PRIu64 " %" PRIu64 "\n",prep[0],prep[1]);
    }
    free(s);free(want);free(got);free(x);return 1;
}
int main(int argc,char **argv){
    size_t n=1658880;tables();
    if(argc!=5||!fixtures()||!fixture_fast()||!simd_fixtures()||!block_fixtures())return 1;
    uint8_t *old=load(argv[1],n*22),*dense=load(argv[2],n*19),*sc=load(argv[3],n*2),*ref=malloc(n*64),*blocks=malloc(n*19),*tmp=malloc(13824*64);
    if(!old||!dense||!sc||!ref||!blocks||!tmp)return 2;
    if(!unpack(dec_old,old,ref,n,22))return 3;
    for(size_t i=0;i<n;i++){
        uint8_t r[64];const uint8_t *w=ref+64*i;
        if(!dec_new(dense+19*i,r)||memcmp(w,r,64))return 4;
        encode8(w,blocks+19*i);
        if(!decode8(blocks+19*i,r)||memcmp(w,r,64))return 5;
    }
    FILE *f=fopen(argv[4],"wb");
    if(!f||fwrite(blocks,19,n,f)!=n||fclose(f))return 6;
    puts("F2B_LAYOUT_EXACT_PASS groups=1658880 digits=106168320 blocks=390625 invalid=16");
    for(size_t m=0;m<2;m++){
        size_t offset=m*13824,M=m?1536:576,K=m?576:1536;
        for(size_t B=1;B<=4;B*=4)if(!matrix8(old+offset*22,dense+offset*19,blocks+offset*19,sc+offset*2,ref+offset*64,tmp,M,K,B))return 7;
    }
    free(old);free(dense);free(sc);free(ref);free(blocks);free(tmp);
    puts("F2B_EXACT_PASS_NO_GPU");return 0;
}

