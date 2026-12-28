// Standalone same-tensor upstream GGML benchmark (not entire-model timing).
#include "ggml.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
static std::vector<unsigned char> read(const std::string &p,size_t n){
 std::ifstream f(p,std::ios::binary|std::ios::ate);if(!f||f.tellg()!=std::streamoff(n))std::exit(2);std::vector<unsigned char>v(n);
 f.seekg(0);if(!f.read(reinterpret_cast<char*>(v.data()),std::streamsize(n)))std::exit(2);return v;
}
int main(int argc,char**argv){
 if(argc!=2)return 2;const std::string d=argv[1];constexpr size_t B=6,M=6912,K=2560;
 auto w=read(d+"/weight.i2s",M*K/4+32),x=read(d+"/input.f32le",B*K*4),y=read(d+"/upstream.f32le",B*M*4);
 ggml_init_params params{32*1024*1024,nullptr,false};ggml_context*ctx=ggml_init(params);if(!ctx)return 3;
 auto *a=ggml_new_tensor_2d(ctx,GGML_TYPE_I2_S,K,M),*b=ggml_new_tensor_2d(ctx,GGML_TYPE_F32,K,B);
 if(!a||!b||ggml_nbytes(a)!=w.size()||ggml_nbytes(b)!=x.size())return 3;
 std::memcpy(a->data,w.data(),w.size());std::memcpy(b->data,x.data(),x.size());
 auto *out=ggml_mul_mat(ctx,a,b);if(!out||ggml_nbytes(out)!=y.size())return 3;
 ggml_cgraph *g=ggml_new_graph(ctx);ggml_build_forward_expand(g,out);
 for(int i=0;i<5;i++){
   auto start=std::chrono::steady_clock::now();auto status=ggml_graph_compute_with_ctx(ctx,g,1);
   auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
   if(status!=GGML_STATUS_SUCCESS||std::memcmp(out->data,y.data(),y.size())!=0){std::fprintf(stderr,"REAL_UPSTREAM_GRAPH_MISMATCH repeat=%d status=%d\n",i,int(status));ggml_free(ctx);return 5;}
   std::printf("REAL_UPSTREAM_GRAPH_PASS repeat=%d B=6 threads=1 elements=41472 elapsed_ns=%lld\n",i,(long long)ns);
 }
 ggml_free(ctx);return 0;
}

