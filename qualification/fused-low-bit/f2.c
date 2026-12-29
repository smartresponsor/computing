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
static int simd_matrix(const uint8_t *old,const uint8_t *dense,const uint8_t *sc,const uint8_t *ref,uint8_t *tmp,size_t M,size_t K,size_t B){
    size_t n=M*K/64;int64_t *s=malloc(n*sizeof(*s)),*want=malloc(B*M*sizeof(*want)),*got=malloc(B*M*sizeof(*got));
    int8_t *x=malloc(B*K);if(!s||!want||!got||!x)return 0;
    for(size_t i=0;i<n;i++)if(!scale_units(sc+2*i,&s[i])||s[i]>INT64_MAX/(256*(int64_t)K))return 0;
    uint32_t seed=20261228;for(size_t i=0;i<B*K;i++){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;x[i]=(int8_t)((int)(seed%256)-128);}
    oracle(ref,s,x,want,M,K,B);
    /* Warm each exact arm before the 7 timed rotating rounds. */
    for(size_t rep=0;rep<8;rep++){
        uint64_t dur[5]={0},prep[2]={0};
        for(size_t j=0;j<5;j++){
            size_t a=(rep+j)%5;uint64_t start=ns();int ok=0;
            if(a<2){decoder f=a?fast19:fast22;const uint8_t *p=a?dense:old;size_t stride=a?19:22;
                if(!unpack(f,p,tmp,n,stride))return 0;
                uint64_t mid=ns();if(mid<=start)return 0;prep[a]=mid-start;
                ok=simd_op(NULL,NULL,0,tmp,s,x,got,M,K,B);
            }else if(a==2)ok=simd_op(NULL,NULL,0,ref,s,x,got,M,K,B);
            else ok=simd_op(a==3?fast22:fast19,a==3?old:dense,a==3?22:19,NULL,s,x,got,M,K,B);
            uint64_t end=ns();if(!ok||end<=start||memcmp(want,got,B*M*sizeof(*got)))return 0;
            dur[a]=end-start;
        }
        printf("%s %zu %zu %zu %zu",rep?"OP":"WARMUP",M,K,B,rep?rep-1:0);
        for(size_t j=0;j<5;j++)printf(" %" PRIu64,dur[j]);
        printf(" %" PRIu64 " %" PRIu64 "\n",prep[0],prep[1]);
    }
    free(s);free(want);free(got);free(x);return 1;
}
int main(int argc,char **argv){
    size_t n=1658880;tables();
    if(argc!=4||!fixtures()||!fixture_fast()||!simd_fixtures())return 1;
    uint8_t *old=load(argv[1],n*22),*dense=load(argv[2],n*19),*sc=load(argv[3],n*2),*ref=malloc(n*64),*out=malloc(n*64);
    if(!old||!dense||!sc||!ref||!out)return 2;
    if(!unpack(dec_old,old,ref,n,22)||!unpack(fast19,dense,out,n,19)||memcmp(ref,out,n*64)||!unpack(fast22,old,out,n,22)||memcmp(ref,out,n*64))return 3;
    puts("F2_AVX2_DOT_FIXTURES_PASS 5376 full_stream_exact");
    for(size_t matrix_id=0;matrix_id<2;matrix_id++){
        size_t offset=matrix_id*13824,M=matrix_id?1536:576,K=matrix_id?576:1536;
        for(size_t B=1;B<=4;B*=4)if(!simd_matrix(old+offset*22,dense+offset*19,sc+offset*2,ref+offset*64,out,M,K,B))return 7;
    }
    free(old);free(dense);free(sc);free(ref);free(out);puts("F2_AVX2_EXACT_PASS_NO_GPU");return 0;
}
