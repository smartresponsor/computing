#pragma once
// Shared host/device layout arithmetic, qualification-only.
#ifdef __CUDACC_RTC__
#define F3_INLINE __device__ __forceinline__
#define F3_CONST __device__ __constant__
#else
#define F3_INLINE inline
#define F3_CONST static constexpr
#endif
using u8 = unsigned char;
using u32 = unsigned int;
using u64 = unsigned long long;
using i8 = signed char;
using i64 = long long;
static_assert(sizeof(u8)==1 && sizeof(u32)==4 && sizeof(u64)==8 && sizeof(i64)==8,"width");
F3_CONST u64 powers5[27] = {1ULL,5ULL,25ULL,125ULL,625ULL,3125ULL,15625ULL,78125ULL,390625ULL,1953125ULL,9765625ULL,48828125ULL,244140625ULL,1220703125ULL,6103515625ULL,30517578125ULL,152587890625ULL,762939453125ULL,3814697265625ULL,19073486328125ULL,95367431640625ULL,476837158203125ULL,2384185791015625ULL,11920928955078125ULL,59604644775390625ULL,298023223876953125ULL,1490116119384765625ULL};
F3_INLINE u64 le(const u8* p,u32 n){
    u64 v=0;
    for(u32 i=0;i<n;i++)v|=(u64)p[i]<<(8*i);
    return v;
}
F3_INLINE u32 field8(const u8* p,u32 lane){
    u32 bit=lane*19,offset=bit/8,sh=bit%8;
    u32 v=(u32)p[offset]|(u32)p[offset+1]<<8|(u32)p[offset+2]<<16;
    if(sh>5)v|=(u32)p[offset+3]<<24;
    return (v>>sh)&524287U;
}
template<int F> F3_INLINE void lane_digits(const u8* p,u32 lane,u8* d){
    u32 pos=lane*8;
    if constexpr(F==0){
        for(u32 i=0;i<8;){
            u32 k=pos+i;
            if(k==63){d[i++]=p[21]-60;continue;}
            u32 slot=k%3;
            u32 v=p[k/3]/(slot==0?1U:slot==1?5U:25U);
            for(;slot<3&&i<8;slot++) {d[i++]=(u8)(v%5);v/=5;}
        }
    }else if constexpr(F==1){
        for(u32 i=0;i<8;){
            u32 k=pos+i,base=k<27?0:k<54?27:54;
            u32 n=base==54?10:27,off=base==0?0:base==27?8:16;
            u32 local=k-base;
            u64 v=le(p+off,base==54?3:8)/powers5[local];
            for(;local<n&&i<8;local++){d[i++]=(u8)(v%5);v/=5;}
        }
    }else if constexpr(F==2){
        u32 v=field8(p,lane);
        for(u32 i=0;i<8;i++){d[i]=(u8)(v%5);v/=5;}
    }else{
        for(u32 i=0;i<8;i++)d[i]=p[pos+i];
    }
}
template<int F> F3_INLINE int lane_dot(const u8* p,u32 lane,const i8* x){
    u8 d[8];lane_digits<F>(p,lane,d);
    int sum=0;for(u32 i=0;i<8;i++)sum+=((int)d[i]-2)*(int)x[lane*8+i];
    return sum;
}
template<int F> F3_INLINE constexpr u32 stride(){return F==0?22:F==3?64:19;}
template<int F> F3_INLINE bool canonical(const u8* p){
    if constexpr(F==0){for(u32 i=0;i<21;i++)if(p[i]>=125)return false;return p[21]>=60&&p[21]<=64;}
    else if constexpr(F==1)return le(p,8)<7450580596923828125ULL&&le(p+8,8)<7450580596923828125ULL&&le(p+16,3)<9765625ULL;
    else if constexpr(F==2){for(u32 j=0;j<8;j++)if(field8(p,j)>=390625U)return false;return true;}
    else{for(u32 j=0;j<64;j++)if(p[j]>=5)return false;return true;}
}
