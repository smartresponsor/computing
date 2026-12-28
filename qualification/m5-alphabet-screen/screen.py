"""Held-out weight-only alternate-model quality screen, CPU-only."""
import hashlib
import json
import math
import os
from pathlib import Path
import resource
import sys
import time

import numpy as np
import pyarrow.parquet as pq
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

G = 64
FACTORS = (1.0, .875, .75, .625, .5, .375, .25)
N, T = 16, 256
sha = lambda b: hashlib.sha256(b).hexdigest()


def quantize(w, level):
    assert w.dtype == torch.float32 and w.ndim == 2 and w.shape[-1] % G == 0
    f = w.reshape(-1, G).double()
    assert torch.isfinite(f).all()
    mx = f.abs().amax(dim=1, keepdim=True)
    best = torch.full_like(mx, float("inf"))
    qbest = torch.zeros_like(f)
    sbest = torch.ones_like(mx)
    for factor in FACTORS:
        s = torch.where(mx == 0, 1., mx * (factor / level))
        ratio = f / s
        q = (ratio.sign() * torch.floor(ratio.abs() + .5)).clamp(-level, level)
        err = ((f - q * s) ** 2).sum(dim=1, keepdim=True)
        win = err < best
        best = torch.where(win, err, best)
        sbest = torch.where(win, s, sbest)
        qbest = torch.where(win, q, qbest)
    ratio = f / sbest
    preclamp = ratio.sign() * torch.floor(ratio.abs() + .5)
    clamp = int((preclamp.abs() > level).sum())
    q = qbest.numpy().astype(np.int8)
    assert q.min() >= -level and q.max() <= level
    base, digits = 2 * level + 1, (5 if level == 1 else 3)
    pad = (-G) % digits
    codes = np.pad(q + level, ((0, 0), (0, pad)), constant_values=level)
    grouped = codes.reshape(len(q), -1, digits)
    packed = (grouped.astype(np.uint16) * np.array([base ** j for j in range(digits)], dtype=np.uint16)).sum(axis=2).astype(np.uint8)
    assert np.all(packed < base ** digits)
    unpacked = np.stack([(packed // base ** j) % base for j in range(digits)], axis=2).reshape(len(q), -1).astype(np.int8) - level
    assert np.array_equal(unpacked[:, :G], q) and np.all(unpacked[:, G:] == 0)
    recon = (qbest * sbest).to(torch.float32).reshape_as(w)
    assert torch.isfinite(recon).all()
    return recon, dict(elements=q.size, groups=len(q), packed_bytes=packed.nbytes,
                       scale_bytes=sbest.numel()*8, packed_sha256=sha(packed.tobytes()),
                       scale_sha256=sha(sbest.numpy().astype("<f8").tobytes()),
                       sse=float(best.sum()), energy=float((f*f).sum()),
                       max_abs_error=float((f-qbest*sbest).abs().max()),
                       zeros=int((q==0).sum()), clamped=clamp)


def test_quantizer():
    w=torch.zeros((2,G),dtype=torch.float32)
    w[1,:8]=torch.tensor([-2.,-1.5,-1.,-.5,0.,.5,1.,2.])
    for level in (1,2):
        out,m=quantize(w,level)
        assert not out[0].any() and m["groups"]==2 and m["scale_bytes"]==16
        assert m["packed_bytes"] == (26 if level==1 else 44)
        assert torch.equal(out,quantize(w,level)[0])
    assert quantize(w,2)[1]["sse"] <= quantize(w,1)[1]["sse"]
    print("QUANTIZER_FIXTURES_PASS")


def main():
    if sys.argv[1:]==["--self-test"]:
        test_quantizer()
        return
    assert len(sys.argv)==3 and sys.argv[2] in ("reference","ternary","pentary")
    root=Path(sys.argv[1]).resolve()
    mode=sys.argv[2]
    assert torch.version.cuda is None
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    start=time.monotonic()
    tok=AutoTokenizer.from_pretrained(root/"model", local_files_only=True, trust_remote_code=False)
    corpus="\n".join(pq.read_table(root/"data/test-00000-of-00001.parquet", columns=["text"])["text"].to_pylist())
    ids=tok(corpus,add_special_tokens=False,verbose=False)["input_ids"]
    del corpus
    assert len(ids)>=N*T
    starts=np.linspace(0,len(ids)-T,N,dtype=np.int64).tolist()
    assert all(b-a>=T for a,b in zip(starts,starts[1:]))
    blocks=np.array([ids[i:i+T] for i in starts],dtype="<i8")
    del ids
    model=AutoModelForCausalLM.from_pretrained(root/"model",torch_dtype=torch.float32,
             local_files_only=True,trust_remote_code=False,use_safetensors=True,attn_implementation="eager").eval()
    assert all(p.device.type=="cpu" and p.dtype==torch.float32 for p in model.parameters())
    eligible=[(name,mod) for name,mod in model.named_modules()
              if name.startswith("model.layers.") and isinstance(mod,torch.nn.Linear)]
    assert len(eligible)==210
    count=sum(p.numel() for p in model.parameters())
    eligible_count=sum(m.weight.numel() for _,m in eligible)
    stats=[]
    phase=time.monotonic()
    if mode!="reference":
        level=1 if mode=="ternary" else 2
        with torch.no_grad():
            for name,mod in eligible:
                recon,m=quantize(mod.weight.detach(),level)
                mod.weight.copy_(recon)
                m["name"]=name
                stats.append(m)
    prep=time.monotonic()-phase
    rows=[]
    # Same fixed independent windows, no cache or generated samples.
    with torch.inference_mode():
        for i,block in enumerate(blocks):
            inp=torch.from_numpy(block.copy()).view(1,-1)
            t0=time.monotonic()
            logits=model(input_ids=inp,use_cache=False).logits[0,:-1]
            target=inp[0,1:]
            losses=torch.nn.functional.cross_entropy(logits,target,reduction="none")
            assert torch.isfinite(losses).all()
            rows.append(dict(index=i,start=starts[i],count=T-1,nll=float(losses.double().sum()),
                             top1=int((logits.argmax(-1)==target).sum()),elapsed_s=time.monotonic()-t0))
            print(mode,i,rows[-1]["nll"],flush=True)
    total=sum(r["count"] for r in rows)
    nll=sum(r["nll"] for r in rows)/total
    receipt=dict(mode=mode,torch=torch.__version__,threads=4,block_sha256=sha(blocks.tobytes()),
                 tokens=total,mean_nll=nll,perplexity=math.exp(nll),top1=sum(r["top1"] for r in rows)/total,
                 eligible_matrices=len(eligible),total_parameters=count,eligible_parameters=eligible_count,
                 unchanged_parameters=count-eligible_count,prepare_seconds=prep,
                 dense_evaluation_seconds=sum(r["elapsed_s"] for r in rows),
                 process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                 wall_seconds=time.monotonic()-start,rows=rows,matrix_stats=stats)
    p=root/(mode+".json"); assert not p.exists()
    p.write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print("SCREEN_ARM_COMPLETE",mode,receipt["perplexity"],receipt["top1"],total,sha(p.read_bytes()))


if __name__=="__main__":
    main()
