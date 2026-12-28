"""Recompute final metric/interval claims from hash-only receipts."""
import json
import math
from pathlib import Path
import numpy as np

def main():
    rec=json.loads(Path(__file__).with_name("receipt.json").read_bytes())
    arms=rec["arms"];ref=arms["reference"]
    assert len(arms)==7 and rec["teacher"]["targets"]==1024
    assert len(rec["training"])==3 and rec["gpu_launches"]==0
    for a in arms.values():
        assert a["tokens"]==2040 and a["eval_block_sha256"]==ref["eval_block_sha256"]
        assert [(x["index"],x["start"],x["count"]) for x in a["rows"]]==[(x["index"],x["start"],x["count"]) for x in ref["rows"]]
        assert sum(x["count"] for x in a["rows"])==2040
        assert math.isclose(a["perplexity"],math.exp(sum(x["nll"] for x in a["rows"])/2040))
        assert math.isclose(a["top1"],sum(x["top1"] for x in a["rows"])/2040)
    for a in rec["training"].values():
        assert a["all_code_hashes_match_prior"] and a["verified_fixed_code_elements"]==106168320
        assert a["verified_scales"]==1658880 and len(a["training"]["steps"])==16
        assert all(math.isfinite(x["loss"]) and math.isfinite(x["grad_norm"]) for x in a["training"]["steps"])
    indices=np.random.default_rng(20261228).integers(0,8,size=(10000,8))
    for k,v in rec["comparisons"].items():
        a,b=(arms[n] for n in k.split("_vs_"))
        n=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])])/255
        t=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])/255
        assert math.isclose(v["perplexity_ratio"],a["perplexity"]/b["perplexity"])
        assert np.allclose(v["ratio_ci"],np.quantile(np.exp(n[indices].mean(1)),[.025,.975]))
        assert np.allclose(v["top1_difference_ci"],np.quantile(t[indices].mean(1),[.025,.975]))
    print("M5_DISTILLATION_RECEIPT_AGGREGATES_PASS")
if __name__=="__main__": main()
