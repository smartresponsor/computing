"""Recheck aggregate and paired-bootstrap claims from the hash-only receipt."""
import hashlib,json,math
from pathlib import Path
import numpy as np

def main():
    d=Path(__file__).resolve().parent
    record=json.loads((d/"receipt.json").read_bytes());selection=json.loads((d/"selection.json").read_bytes())
    assert hashlib.sha256((d/"selection.json").read_bytes()).hexdigest()==record["selection_sha256"]
    arms=record["arms"];ref=arms["reference"]
    assert len(arms)==9 and len(selection["ablations"])==30 and record["gpu_launches"]==0
    assert selection["ranking"]==[r["layer"] for r in sorted(selection["ablations"],key=lambda r:(r["score"],r["layer"]))]
    for m,a in arms.items():
        assert a["eval_token_sha256"]==ref["eval_token_sha256"] and a["tokens"]==5173 and len(a["rows"])==64
        assert [(v["document"],v["count"],v["suffix_count"]) for v in a["rows"]]==[(v["document"],v["count"],v["suffix_count"]) for v in ref["rows"]]
        assert math.isclose(a["perplexity"],math.exp(sum(x["nll"] for x in a["rows"])/a["tokens"]))
        assert math.isclose(a["top1"],sum(x["top1"] for x in a["rows"])/a["tokens"])
        assert math.isclose(a["suffix_accuracy"],sum(x["suffix_exact"] for x in a["rows"])/64)
        t=selection["arms"][m];assert a["pentary_layers"]==t
        if t is not None:assert a["projected_tensor_bytes"]==56693376+sum(selection["storage"]["pentary" if i in t else "int4"][i] for i in range(30))
    idx=np.random.default_rng(20261228).integers(0,64,size=(10000,64))
    for k,v in record["comparisons"].items():
        a,b=(arms[n] for n in k.split("_vs_"))
        n=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])])
        counts=np.array([x["count"] for x in a["rows"]])
        t=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])
        u=np.array([x["suffix_exact"]-y["suffix_exact"] for x,y in zip(a["rows"],b["rows"])])
        assert math.isclose(v["perplexity_ratio"],a["perplexity"]/b["perplexity"])
        assert np.allclose(v["ratio_ci"],np.quantile(np.exp(n[idx].sum(1)/counts[idx].sum(1)),[.025,.975]))
        assert np.allclose(v["top1_difference_ci"],np.quantile(t[idx].sum(1)/counts[idx].sum(1),[.025,.975]))
        assert np.allclose(v["suffix_difference_ci"],np.quantile(u[idx].mean(1),[.025,.975]))
        if "near_int4_screen_pass" in v:assert v["near_int4_screen_pass"]==(v["ratio_ci"][1]<=1.05 and v["top1_difference_ci"][0]>=-.01)
    print("M5_MIXED_PRECISION_AGGREGATES_PASS")
if __name__=="__main__":main()
