/* All decoders, fixtures, independent oracle and inputs inherited from F1. */
#define FUSED_F1_ENTRY f1_benchmark_main
#include "../f1.c"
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
/* F4: frozen F3 case bytes, one host-output contract. */
static uint8_t *read_arm(const char *root,size_t M,size_t K,size_t B,const char *arm,const char *leaf,size_t len){
    char path[4096];
    int z=snprintf(path,sizeof(path),"%s/f3-%zux%zu-b%zu-%s/%s.bin",root,M,K,B,arm,leaf);
    if(z<0||(size_t)z>=sizeof(path))return NULL;
    return load(path,len);
}
static int guarded_op(decoder f,const uint8_t *w,size_t stride,const uint8_t *decoded,const int64_t *s,const int8_t *x,int64_t *result,const int64_t *want,size_t M,size_t K,size_t B,uint64_t *elapsed){
    size_t y=B*M*sizeof(int64_t);uint64_t t=ns();
    uint8_t *guard=malloc(y+64);int8_t *xc=malloc(B*K);
    if(!guard||!xc){free(guard);free(xc);return 0;}
    memset(guard,0xa5,32);memset(guard+32+y,0x5a,32);memcpy(xc,x,B*K);
    int ok=simd_op(f,w,stride,decoded,s,xc,(int64_t *)(void *)(guard+32),M,K,B);
    for(size_t j=0;j<32;j++)if(guard[j]!=0xa5||guard[32+y+j]!=0x5a)ok=0;
    memcpy(result,guard+32,y);free(xc);free(guard);
    uint64_t end=ns();if(!t||end<=t||!ok||memcmp(result,want,y))return 0;
    *elapsed=end-t;return 1;
}
static int cell(const char *root,size_t M,size_t K,size_t B){
    const char *arms[]={"group22","group19","blocks8","predecoded"};size_t strides[]={22,19,19,64};
    decoder decoders[]={fast22,fast19,decode8,NULL};size_t n=M*K/64,y=B*M*8;
    uint8_t *w[4]={0};uint8_t *sc[4]={0};uint8_t *xx[4]={0};uint8_t *yy[4]={0};
    for(size_t a=0;a<4;a++){
        w[a]=read_arm(root,M,K,B,arms[a],"weight",n*strides[a]);sc[a]=read_arm(root,M,K,B,arms[a],"scale",n*8);
        xx[a]=read_arm(root,M,K,B,arms[a],"x",B*K);yy[a]=read_arm(root,M,K,B,arms[a],"expected",y);
        if(!w[a]||!sc[a]||!xx[a]||!yy[a])return 0;
        if(memcmp(sc[0],sc[a],n*8)||memcmp(xx[0],xx[a],B*K)||memcmp(yy[0],yy[a],y))return 0;
    }
    for(size_t rep=0;rep<8;rep++)for(size_t j=0;j<4;j++){
        size_t a=(rep+j)%4;uint64_t start=ns();
        int64_t *s=malloc(n*8),*want=malloc(y),*got=malloc(y);uint8_t *prepared=malloc(n*64);
        if(!s||!want||!got||!prepared)return 0;
        for(size_t i=0;i<n;i++){
            uint64_t v=getle(sc[a]+8*i,8);if(v==0||v>(uint64_t)(INT64_MAX/(256*(int64_t)K)))return 0;
            s[i]=(int64_t)v;
        }
        if(decoders[a]){if(!unpack(decoders[a],w[a],prepared,n,strides[a]))return 0;}
        else {for(size_t k=0;k<n*64;k++)if(w[a][k]>4)return 0;memcpy(prepared,w[a],n*64);}
        if(memcmp(prepared,w[3],n*64))return 0;
        uint64_t prep=ns()-start;
        start=ns();oracle(prepared,s,(const int8_t *)xx[a],want,M,K,B);if(memcmp(want,yy[a],y))return 0;uint64_t check=ns()-start;
        uint64_t loc[2],pre[2];
        /* Route order rotates independently; first is first call on this prepared fixture, not disk-cold. */
        for(size_t route=0;route<2;route++){
            int p=((rep+route)%2)==1;
            for(size_t mode=0;mode<2;mode++){
                if(!guarded_op(p?NULL:decoders[a],w[a],strides[a],prepared,s,(const int8_t *)xx[a],got,want,M,K,B,p?&pre[mode]:&loc[mode]))return 0;
            }
        }
        if(!prep||!check)return 0;
        printf("F4 %zu %zu %zu %s %zu %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",M,K,B,arms[a],rep,prep,check,loc[0],loc[1],pre[0],pre[1]);
        free(s);free(want);free(got);free(prepared);
    }
    for(size_t a=0;a<4;a++){free(w[a]);free(sc[a]);free(xx[a]);free(yy[a]);}
    return 1;
}
int main(int argc,char **argv){
    if(argc!=2)return 2;
    tables();if(!fixtures()||!fixture_fast()||!simd_fixtures()||!block_fixtures())return 3;
    for(size_t mat=0;mat<2;mat++)for(size_t B=1;B<=4;B*=4)if(!cell(argv[1],mat?1536:576,mat?576:1536,B))return 4;
    puts("F4_CPU_EXACT_HOST_OUTPUT_PASS_NO_GPU");return 0;
}
