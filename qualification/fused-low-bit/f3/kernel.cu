#include "layout.h"
// Host MUST validate exact input lengths, canonical encoding, scales and grid
// before launch; kernels do not accept untrusted admission descriptors.
template<int F> __device__ __forceinline__ void compute(const u8* w,const i64* scales,const i8* x,i64* y,u32 M,u32 K,u32 B){
    if(blockDim.x!=32||blockDim.y!=1||blockDim.z!=1||blockIdx.x>=M||blockIdx.y>=B||blockIdx.z!=0||K==0||K%64)return;
    u32 lane=threadIdx.x%8,group=threadIdx.x/8,kg=K/64;
    u32 m=blockIdx.x,b=blockIdx.y;
    i64 sum=0;
    for(u32 g=group;g<kg;g+=4){
        u64 idx=(u64)m*kg+g;
        sum+=(i64)lane_dot<F>(w+idx*stride<F>(),lane,x+(u64)b*K+(u64)g*64)*scales[idx];
    }
    for(int delta=16;delta>0;delta/=2){
        i64 next=__shfl_down_sync(0xffffffffU,sum,delta);
        if(threadIdx.x<(u32)delta)sum+=next;
    }
    if(threadIdx.x==0)y[(u64)b*M+m]=sum;
}
#define ENTRY(NAME,F) extern "C" __global__ void NAME(const u8* w,const i64* scales,const i8* x,i64* y,u32 M,u32 K,u32 B){compute<F>(w,scales,x,y,M,K,B);}
ENTRY(f3_group22,0)
ENTRY(f3_group19,1)
ENTRY(f3_blocks8,2)
ENTRY(f3_predecoded,3)
