/* Qualification-only CPU scalar pilot. Prior independent decoder unchanged. */
#define main historical_verify_main
#include "../m5-pentary19/verify.c"
#undef main
static uint8_t lut3[125][3], lut5[3125][5];
static void tables(void) {
    for (unsigned x=0;x<125;x++){unsigned v=x;for(unsigned j=0;j<3;j++){lut3[x][j]=(uint8_t)(v%5);v/=5;}}
    for (unsigned x=0;x<3125;x++){unsigned v=x;for(unsigned j=0;j<5;j++){lut5[x][j]=(uint8_t)(v%5);v/=5;}}
}
static int fast22(const uint8_t *p,uint8_t *o) {
    for(size_t i=0;i<21;i++){if(p[i]>=125)return 0;memcpy(o+i*3,lut3[p[i]],3);}
    if(p[21]<60||p[21]>64)return 0;
    o[63]=(uint8_t)(p[21]-60);return 1;
}
static void chunk27(uint64_t v,uint8_t *o) {
    for(size_t i=0;i<5;i++){uint64_t q=v/3125;memcpy(o+i*5,lut5[v-q*3125],5);v=q;}
    o[25]=(uint8_t)(v%5);o[26]=(uint8_t)(v/5);
}
static int fast19(const uint8_t *p,uint8_t *o) {
    uint64_t a=getle(p,8),b=getle(p+8,8),c=getle(p+16,3);
    if(a>=P27||b>=P27||c>=P10)return 0;
    chunk27(a,o);chunk27(b,o+27);
    uint64_t q=c/3125;
    memcpy(o+54,lut5[c-q*3125],5);memcpy(o+59,lut5[q],5);return 1;
}
typedef int (*decoder)(const uint8_t *,uint8_t *);
static int checked_fixture(const uint8_t *x){
    uint8_t a[22],b[19],r[64];enc_old(x,a);enc_new(x,b);
    return fast22(a,r)&&memcmp(r,x,64)==0&&fast19(b,r)&&memcmp(r,x,64)==0;
}
static int fixture_fast(void){
    uint8_t x[64],r[64],a[22]={0},b[19]={0};uint32_t s=20261228;
    for(unsigned v=0;v<5;v++){memset(x,(int)v,64);if(!checked_fixture(x))return 0;}
    for(size_t j=0;j<64;j++)for(unsigned v=0;v<5;v++){memset(x,0,64);x[j]=(uint8_t)v;if(!checked_fixture(x))return 0;}
    for(size_t k=0;k<4096;k++){for(size_t j=0;j<64;j++){s^=s<<13;s^=s>>17;s^=s<<5;x[j]=(uint8_t)(s%5);}if(!checked_fixture(x))return 0;}
    a[21]=59;if(fast22(a,r))return 0;a[21]=65;if(fast22(a,r))return 0;a[21]=60;a[0]=125;if(fast22(a,r))return 0;
    putle(b,P27,8);if(fast19(b,r))return 0;memset(b,0,19);putle(b+8,P27,8);if(fast19(b,r))return 0;
    memset(b,0,19);putle(b+16,P10,3);return !fast19(b,r);
}
static int unpack(decoder f,const uint8_t *p,uint8_t *o,size_t n,size_t stride){
    for(size_t i=0;i<n;i++)if(!f(p+i*stride,o+i*64))return 0;
    return 1;
}
/* FP16 exact positive scale as integer multiples of 2^-24. */
static int scale_units(const uint8_t *p,int64_t *s){
    unsigned h=(unsigned)p[0]|(unsigned)p[1]<<8,e=(h>>10)&31,m=h&1023;
    if((h&32768)||e==31)return 0;
    *s=e?(int64_t)(1024+m)<<(e-1):m;
    return *s>0;
}
static int32_t dot(const uint8_t *w,const int8_t *x){
    int32_t n=0;for(size_t k=0;k<64;k++)n+=((int32_t)w[k]-2)*(int32_t)x[k];return n;
}
static int op(decoder f,const uint8_t *p,size_t stride,const uint8_t *pre,const int64_t *s,const int8_t *x,int64_t *out,size_t M,size_t K,size_t B){
    size_t Kgroups=K/64;
    for(size_t m=0;m<M;m++){
        int64_t acc[4]={0};
        for(size_t g=0;g<Kgroups;g++){
            size_t i=m*Kgroups+g;uint8_t buf[64];const uint8_t *w;
            if(f){if(!f(p+i*stride,buf))return 0;w=buf;}else w=pre+i*64;
            for(size_t b=0;b<B;b++)acc[b]+=(int64_t)dot(w,x+b*K+g*64)*s[i];
        }
        for(size_t b=0;b<B;b++)out[b*M+m]=acc[b];
    }
    return 1;
}
static void oracle(const uint8_t *w,const int64_t *s,const int8_t *x,int64_t *out,size_t M,size_t K,size_t B){
    for(size_t b=0;b<B;b++)for(size_t m=0;m<M;m++){
        int64_t sum=0;
        for(size_t k=0;k<K;k++)sum+=((int64_t)w[m*K+k]-2)*x[b*K+k]*s[m*(K/64)+k/64];
        out[b*M+m]=sum;
    }
}
static int matrix(const uint8_t *old,const uint8_t *dense,const uint8_t *sc,const uint8_t *ref,uint8_t *tmp,size_t M,size_t K,size_t B){
    size_t n=M*K/64;int64_t *s=malloc(n*sizeof(*s)),*want=malloc(B*M*sizeof(*want)),*got=malloc(B*M*sizeof(*got));
    int8_t *x=malloc(B*K);if(!s||!want||!got||!x)return 0;
    for(size_t i=0;i<n;i++)if(!scale_units(sc+2*i,&s[i])||s[i]>INT64_MAX/(256*(int64_t)K))return 0;
    uint32_t seed=20261228;for(size_t i=0;i<B*K;i++){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;x[i]=(int8_t)((int)(seed%256)-128);}
    oracle(ref,s,x,want,M,K,B);
    /* preparation separately, including strict decode; repeat all, rotate arms */
    for(size_t rep=0;rep<7;rep++){
        uint64_t dur[5]={0},prep[2]={0};
        for(size_t j=0;j<5;j++){
            size_t a=(rep+j)%5;uint64_t start=ns();int ok=0;
            if(a<2){decoder f=a?fast19:fast22;const uint8_t *p=a?dense:old;size_t stride=a?19:22;
                if(!unpack(f,p,tmp,n,stride))return 0;
                uint64_t mid=ns();if(mid<=start)return 0;prep[a]=mid-start;
                ok=op(NULL,NULL,0,tmp,s,x,got,M,K,B);
            }else if(a==2)ok=op(NULL,NULL,0,ref,s,x,got,M,K,B);
            else ok=op(a==3?fast22:fast19,a==3?old:dense,a==3?22:19,NULL,s,x,got,M,K,B);
            uint64_t end=ns();if(!ok||end<=start||memcmp(want,got,B*M*sizeof(*got)))return 0;
            dur[a]=end-start;
        }
        printf("OP %zu %zu %zu %zu",M,K,B,rep);
        for(size_t j=0;j<5;j++)printf(" %" PRIu64,dur[j]);
        printf(" %" PRIu64 " %" PRIu64 "\n",prep[0],prep[1]);
    }
    free(s);free(want);free(got);free(x);return 1;
}
#ifndef FUSED_F1_ENTRY
#define FUSED_F1_ENTRY main
#endif
int FUSED_F1_ENTRY(int argc,char **argv){
    const size_t n=1658880;tables();
    if(argc!=4||!fixtures()||!fixture_fast())return 1;
    uint8_t *old=load(argv[1],n*22),*dense=load(argv[2],n*19),*sc=load(argv[3],n*2),*ref=malloc(n*64),*out=malloc(n*64);
    if(!old||!dense||!sc||!ref||!out)return 2;
    if(!unpack(dec_old,old,ref,n,22))return 3;
    decoder fs[4]={dec_old,dec_new,fast22,fast19};
    for(size_t a=0;a<4;a++){if(!unpack(fs[a],a%2?dense:old,out,n,a%2?19:22)||memcmp(ref,out,n*64))return 4;}
    puts("EXACT_FULL_STREAM_PASS groups=1658880 digits=106168320 optimized_fixtures=4421 invalid=6");
    for(size_t rep=0;rep<7;rep++){
        uint64_t dt[4]={0};
        for(size_t j=0;j<4;j++){size_t a=(rep+j)%4;uint64_t t=ns();if(!unpack(fs[a],a%2?dense:old,out,n,a%2?19:22))return 5;uint64_t e=ns();if(e<=t||memcmp(ref,out,n*64))return 6;dt[a]=e-t;}
        printf("CODEC %zu",rep);for(size_t a=0;a<4;a++)printf(" %" PRIu64,dt[a]);puts("");
    }
    for(size_t matrix_id=0;matrix_id<2;matrix_id++){
        size_t offset=matrix_id*13824,M=matrix_id?1536:576,K=matrix_id?576:1536;
        for(size_t B=1;B<=4;B*=4)if(!matrix(old+offset*22,dense+offset*19,sc+offset*2,ref+offset*64,out,M,K,B))return 7;
    }
    free(old);free(dense);free(sc);free(ref);free(out);puts("F1_SCALAR_EXACT_PASS_NO_GPU");return 0;
}
