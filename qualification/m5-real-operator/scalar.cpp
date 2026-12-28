// Independent scalar integer reference for one captured real operator.
// Exact i64 sum; separate float epilogue matching the observed upstream operation order.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
constexpr size_t B=6,M=6912,K=2560;
template<class T> std::vector<T> read(const std::string & path,size_t n){
 std::ifstream f(path,std::ios::binary|std::ios::ate);if(!f||f.tellg()!=std::streamoff(n*sizeof(T)))std::exit(2);
 std::vector<T> v(n);f.seekg(0);if(!f.read(reinterpret_cast<char*>(v.data()),std::streamsize(n*sizeof(T))))std::exit(2);return v;
}
template<class T> void save(const std::string & path,const std::vector<T>& v){
 FILE *f=std::fopen(path.c_str(),"wbx");if(!f)std::exit(2);if(std::fwrite(v.data(),sizeof(T),v.size(),f)!=v.size()||std::fclose(f)!=0)std::exit(2);
}
int main(int argc,char**argv){
 if(argc!=2)return 2;
 const std::string d=argv[1];
 auto w=read<int8_t>(d+"/weights.i8",M*K);auto x=read<int8_t>(d+"/activations.i8",B*K);
 auto s=read<float>(d+"/scales.f32le",B+1);auto native=read<float>(d+"/upstream.f32le",B*M);
 for(auto v:w)if(v<-1||v>1)return 3;
 for(float v:s)if(!std::isfinite(v)||v<=0)return 3;
 std::vector<int64_t> exact(B*M);std::vector<float> scaled(B*M);
 size_t bit_equal=0,tol_equal=0;float max_abs=0,max_rel=0;size_t first_bad=B*M;
 for(size_t b=0;b<B;b++)for(size_t m=0;m<M;m++){
   int64_t accum=0;for(size_t k=0;k<K;k++)accum+=int64_t(w[m*K+k])*x[b*K+k];
   auto at=b*M+m;exact[at]=accum;scaled[at]=(float(accum)/s[b+1])*s[0];
   if(!std::isfinite(native[at])||!std::isfinite(scaled[at]))return 4;
   float err=std::fabs(native[at]-scaled[at]);float norm=std::max(std::fabs(native[at]),std::fabs(scaled[at]));max_abs=std::max(err,max_abs);max_rel=std::max(max_rel,err/std::max(1.0f,norm));
   bit_equal+=std::memcmp(&native[at],&scaled[at],sizeof(float))==0;
   if(err<=1e-6f+1e-6f*norm)tol_equal++;else if(first_bad==B*M)first_bad=at;
 }
 save(d+"/oracle.i64le",exact);save(d+"/oracle-scaled.f32le",scaled);
 std::printf("REAL_OPERATOR_REFERENCE B=%zu M=%zu K=%zu elements=%zu bit_equal=%zu tolerance_equal=%zu max_abs=%.9g max_rel=%.9g first_bad=%zu\n",B,M,K,B*M,bit_equal,tol_equal,max_abs,max_rel,first_bad);
 return tol_equal==B*M?0:5;
}

