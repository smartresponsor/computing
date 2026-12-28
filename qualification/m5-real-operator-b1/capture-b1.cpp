// Read-only capture of one real BitNet graph operator via public eval callback.
// No graph or weight mutation, GPU, generation, or network.
#include "llama.h"
#include "ggml.h"
#include "ggml-backend.h"
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
struct Capture {std::string dir; int captures=0; bool ok=true; bool armed=false;};
static bool save(Capture & c,const char *name,const ggml_tensor * t,size_t bytes) {
    if (!t || !t->buffer || bytes!=ggml_nbytes(t) || bytes>6*1024*1024) return false;
    std::vector<unsigned char> raw(bytes);
    ggml_backend_tensor_get(t,raw.data(),0,raw.size());
    std::string path=c.dir+"/"+name;
    FILE *f=std::fopen(path.c_str(),"wbx");
    if (!f) return false;
    bool ok=std::fwrite(raw.data(),1,raw.size(),f)==raw.size();
    return std::fclose(f)==0 && ok;
}
static bool hook(ggml_tensor *t,bool ask,void *user) {
    auto &c=*static_cast<Capture*>(user);
    const bool target=c.armed && std::strcmp(t->name,"ffn_up-0")==0 && t->op==GGML_OP_MUL_MAT;
    if(ask)return target;
    if(!target)return true;
    if(++c.captures!=1){c.ok=false;return false;}
    const ggml_tensor * w=t->src[0],*x=t->src[1];
    if(!w||!x || std::strcmp(w->name,"blk.0.ffn_up.weight")!=0 ||
       w->type!=GGML_TYPE_I2_S || x->type!=GGML_TYPE_F32 || t->type!=GGML_TYPE_F32 ||
       w->ne[0]!=2560 || w->ne[1]!=6912 || w->ne[2]!=1 || w->ne[3]!=1 ||
       x->ne[0]!=2560 || x->ne[1]!=1 || x->ne[2]!=1 || x->ne[3]!=1 ||
       t->ne[0]!=6912 || t->ne[1]!=1 || t->ne[2]!=1 || t->ne[3]!=1 ||
       !ggml_is_contiguous(w)||!ggml_is_contiguous(x)||!ggml_is_contiguous(t)) {
        std::fprintf(stderr,"CAPTURE_BIND_FAIL name=%s weight=%s x=%lld,%lld output=%lld,%lld\n",t->name,w?w->name:"null",x?(long long)x->ne[0]:0,x?(long long)x->ne[1]:0,(long long)t->ne[0],(long long)t->ne[1]);
        c.ok=false;return false;
    }
    c.ok=save(c,"weight.i2s",w,4423680+32)&&save(c,"input.f32le",x,2560*4)&&save(c,"upstream.f32le",t,6912*4);
    std::fprintf(stderr,"REAL_OPERATOR_CAPTURE %s %s %s B=1 M=6912 K=2560 ok=%d\n",t->name,w->name,x->name,c.ok);
    return c.ok;
}
int main(int argc,char **argv) {
    if(argc!=3)return 2;
    Capture c{argv[2]};llama_backend_init();
    auto mp=llama_model_default_params();mp.n_gpu_layers=0;
    llama_model * model=llama_load_model_from_file(argv[1],mp);
    if(!model){llama_backend_free();return 3;}
    auto cp=llama_context_default_params();cp.n_ctx=128;cp.n_batch=16;cp.n_ubatch=16;cp.n_threads=2;cp.n_threads_batch=2;cp.cb_eval=hook;cp.cb_eval_user_data=&c;
    llama_context *ctx=llama_new_context_with_model(model,cp);
    if(!ctx){llama_free_model(model);llama_backend_free();return 4;}
    const char * prompt="The capital of France is";
    std::array<llama_token,32> tokens{};
    const int n=llama_tokenize(model,prompt,std::strlen(prompt),tokens.data(),tokens.size(),true,false);
    if(n!=6){std::fprintf(stderr,"TOKEN_COUNT=%d\n",n);llama_free(ctx);llama_free_model(model);llama_backend_free();return 5;}
    int rc=llama_decode(ctx,llama_batch_get_one(tokens.data(),n,0,0));
    if(rc!=0||c.captures!=0){llama_free(ctx);llama_free_model(model);llama_backend_free();return 7;}
    llama_synchronize(ctx);
    const float *logits=llama_get_logits_ith(ctx,-1);
    if(!logits){llama_free(ctx);llama_free_model(model);llama_backend_free();return 8;}
    const int vocab=llama_n_vocab(model);
    llama_token next=0;
    for(int i=0;i<vocab;i++){if(!std::isfinite(logits[i])){llama_free(ctx);llama_free_model(model);llama_backend_free();return 9;}if(logits[i]>logits[next])next=i;}
    char piece[128];const int len=llama_token_to_piece(model,next,piece,sizeof(piece),0,false);
    if(len<0||len>127){llama_free(ctx);llama_free_model(model);llama_backend_free();return 10;}
    std::printf("PREFILL_GREEDY_TOKEN=%d text=%.*s\n",next,len,piece);
    c.armed=true;
    rc=llama_decode(ctx,llama_batch_get_one(&next,1,n,0));
    if(rc==0)llama_synchronize(ctx);
    std::printf("CAPTURE_RESULT decode=%d captured=%d ok=%d tokens=",rc,c.captures,c.ok);
    for(int i=0;i<n;i++)std::printf("%d%s",tokens[i],i+1<n?",":"\n");
    llama_free(ctx);llama_free_model(model);llama_backend_free();
    return rc==0&&c.captures==1&&c.ok?0:6;
}

