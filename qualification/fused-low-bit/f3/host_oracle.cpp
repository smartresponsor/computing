#include "layout.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <limits>
#include <fstream>
#include <stdexcept>
using V=std::vector<u8>;
static V read(const char* p,size_t n){
    std::ifstream f(p,std::ios::binary);V v(n);
    if(!f.read(reinterpret_cast<char*>(v.data()),n)||f.peek()!=EOF)throw std::runtime_error("input length");
    return v;
}
static bool old_oracle(const u8* p,u8* d){
    for(size_t i=0;i<21;i++){
        unsigned n=p[i];if(n>=125)return false;
        for(size_t j=0;j<3;j++){d[3*i+j]=n%5;n/=5;}
    }
    if(p[21]<60||p[21]>64)return false;
    d[63]=p[21]-60;return true;
}
template<int F> static bool group_match(const u8* p,const u8* d){
    if(!canonical<F>(p))return false;
    for(u32 j=0;j<8;j++){u8 a[8];lane_digits<F>(p,j,a);if(std::memcmp(a,d+8*j,8))return false;}
    return true;
}
static void set_bits(u8* p,u32 j,u32 v){
    for(u32 k=0;k<19;k++){
        u32 bit=19*j+k;
        if((v>>k)&1U)p[bit/8]|=1U<<(bit%8);
        else p[bit/8]&=(u8)~(1U<<(bit%8));
    }
}
static void putle(u8* p,u64 n,u32 bytes){for(u32 i=0;i<bytes;i++){p[i]=(u8)n;n>>=8;}}
static bool invalid(){
    u8 a[22]={0};a[21]=60;a[0]=125;if(canonical<0>(a))return false;
    a[0]=0;a[21]=59;if(canonical<0>(a))return false;
    a[21]=65;if(canonical<0>(a))return false;
    u8 b[19]={0};putle(b,7450580596923828125ULL,8);if(canonical<1>(b))return false;
    std::memset(b,0,19);putle(b+8,7450580596923828125ULL,8);if(canonical<1>(b))return false;
    std::memset(b,0,19);putle(b+16,9765625ULL,3);if(canonical<1>(b))return false;
    for(u32 i=0;i<8;i++){std::memset(b,0,19);set_bits(b,i,390625);if(canonical<2>(b))return false;set_bits(b,i,524287);if(canonical<2>(b))return false;}
    u8 d[64]={0};d[63]=5;return !canonical<3>(d);
}
static i64 scale(const u8* p){
    unsigned h=(unsigned)p[0]|(unsigned)p[1]<<8,e=(h>>10)&31,m=h&1023;
    if((h&32768)||e==31)throw std::runtime_error("invalid scale");
    i64 v=e?(i64)(1024+m)<<(e-1):m;
    if(v<=0)throw std::runtime_error("nonpositive scale");
    return v;
}
template<int F> static i64 mirror(const u8* w,const i64* s,const i8* x,u32 m,u32 K){
    i64 sums[32]={};u32 kg=K/64;
    for(u32 t=0;t<32;t++){
        for(u32 g=t/8;g<kg;g+=4){
            u64 i=(u64)m*kg+g;
            sums[t]+=(i64)lane_dot<F>(w+i*stride<F>(),t%8,x+(u64)g*64)*s[i];
        }
    }
    // Exact mathematical reduction of the 32 lane partials. Hardware shuffle
    // behavior itself is not exercised by this mirror.
    i64 sum=0;for(i64 v:sums)sum+=v;return sum;
}
int main(int argc,char** argv){
    if(argc!=5||!invalid())return 1;
    constexpr size_t n=1658880;
    V a=read(argv[1],n*22),b=read(argv[2],n*19),c=read(argv[3],n*19),sc=read(argv[4],n*2);
    V ref(n*64);
    for(size_t i=0;i<n;i++){
        u8* d=ref.data()+64*i;
        if(!old_oracle(a.data()+22*i,d)||!group_match<0>(a.data()+22*i,d)||!group_match<1>(b.data()+19*i,d)||!group_match<2>(c.data()+19*i,d)||!group_match<3>(d,d))return 2;
    }
    std::puts("F3_LAYOUT_MIRROR_PASS groups=1658880 digits=106168320 invalid=23");
    size_t outputs=0;
    for(u32 mat=0;mat<2;mat++){
        u32 M=mat?1536:576,K=mat?576:1536,ng=M*K/64,off=mat*13824;
        std::vector<i64> s(ng);
        for(u32 i=0;i<ng;i++){
            s[i]=scale(sc.data()+2*(off+i));
            if(s[i]>std::numeric_limits<i64>::max()/(256LL*K))return 3;
        }
        for(u32 B=1;B<=4;B*=4){
            std::vector<i8> x(B*K);u32 seed=20261228;
            for(i8& v:x){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;v=(i8)((int)(seed%256)-128);}
            for(u32 batch=0;batch<B;batch++)for(u32 m=0;m<M;m++){
                const u8* d=ref.data()+off*64;
                const i8* act=x.data()+batch*K;i64 expected=0;
                for(u32 k=0;k<K;k++)expected+=((i64)d[(u64)m*K+k]-2)*act[k]*s[(u64)m*(K/64)+k/64];
                if(mirror<0>(a.data()+off*22,s.data(),act,m,K)!=expected||
                   mirror<1>(b.data()+off*19,s.data(),act,m,K)!=expected||
                   mirror<2>(c.data()+off*19,s.data(),act,m,K)!=expected||
                   mirror<3>(d,s.data(),act,m,K)!=expected)return 4;
                outputs+=4;
            }
            std::printf("CELL %u %u %u PASS\n",M,K,B);
        }
    }
    std::printf("F3_HOST_ORACLE_PASS scalar_outputs=%zu NO_GPU\n",outputs);
}
