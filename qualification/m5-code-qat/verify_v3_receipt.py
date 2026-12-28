"""Recheck hash-only code-QAT aggregates; no model execution."""
import json
import math
from pathlib import Path
import numpy as np

def main():
    r=json.loads(Path(__file__).with_name("v3-receipt.json").read_bytes())
    arms=r["arms"];ref=arms["reference"]
    assert len(arms)==10 and r["segments"]==18 and r["gpu_launches"]==0
    for a in arms.values():
        assert a["tokens"]==2040 and a["eval_block_sha256"]==ref["eval_block_sha256"]
        assert [(x["index"],x["start"],x["count"]) for x in a["rows"]]==[(x["index"],x["start"],x["count"]) for x in ref["rows"]]
        assert sum(x["count"] for x in a["rows"])==2040
        assert math.isclose(a["perplexity"],math.exp(sum(x["nll"] for x in a["rows"])/2040))
        assert math.isclose(a["top1"],sum(x["top1"] for x in a["rows"])/2040)
    for a in r["training"].values():
        assert a["verified_code_elements"]==106168320 and a["verified_scales"]==1658880
        assert len(a["segment_pins"])==6 and len(a["training"]["steps"])==24
        assert a["changed_codes"]==sum(x["changed_codes"] for x in a["training"]["matrices"])>0
        assert a["training"]["peak_rss_kib"]<3600000
    idx=np.random.default_rng(20261228).integers(0,8,size=(10000,8))
    for k,v in r["comparisons"].items():
        a,b=(arms[n] for n in k.split("_vs_"))
        n=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])])/255
        t=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])/255
        assert math.isclose(v["perplexity_ratio"],a["perplexity"]/b["perplexity"])
        assert np.allclose(v["ratio_ci"],np.quantile(np.exp(n[idx].mean(1)),[.025,.975]))
        assert np.allclose(v["top1_difference_ci"],np.quantile(t[idx].mean(1),[.025,.975]))
    print("M5_CODE_QAT_V3_RECEIPT_AGGREGATES_PASS")
if __name__=="__main__":main()
