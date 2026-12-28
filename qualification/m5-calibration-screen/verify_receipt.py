"""Recompute all aggregate and paired interval claims from recorded metrics."""
import json
import math
from pathlib import Path
import numpy as np

def main():
    rec=json.loads(Path(__file__).with_name("receipt.json").read_bytes())
    arms=rec["arms"];ref=arms["reference"];mom=rec["moments"]
    assert len(arms)==7 and mom["tokens_per_matrix"]==1024 and mom["matrices"]==210
    for name,a in arms.items():
        assert a["tokens"]==2040 and a["token_sha256"]==ref["token_sha256"] and a["moment_sha256"]==mom["moment_sha256"]
        assert [(x["index"],x["start"],x["count"]) for x in a["rows"]]==[(x["index"],x["start"],x["count"]) for x in ref["rows"]]
        count=sum(x["count"] for x in a["rows"])
        assert count==2040
        assert math.isclose(a["perplexity"],math.exp(sum(x["nll"] for x in a["rows"])/count))
        assert math.isclose(a["top1"],sum(x["top1"] for x in a["rows"])/count)
        if name!="reference":
            s=a["matrix_stats"];p=a["storage"]
            assert len(s)==210 and sum(x["elements"] for x in s)==106168320
            assert p["packed_bytes"]==sum(x["packed_bytes"] for x in s)
            assert p["scale_bytes"]==sum(x["scale_bytes"] for x in s)
            assert p["total_bytes"]==p["packed_bytes"]+p["scale_bytes"]+a["unchanged_parameters"]*2
        else:
            assert a["storage"]["total_bytes"]==a["total_parameters"]*2
    ix=np.random.default_rng(20261228).integers(0,8,size=(10000,8))
    for k,v in rec["comparisons"].items():
        a,b=(arms[n] for n in k.split("_vs_"))
        n=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])])/255
        t=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])/255
        assert math.isclose(v["perplexity_ratio"],a["perplexity"]/b["perplexity"])
        assert np.allclose(v["ratio_ci"],np.quantile(np.exp(n[ix].mean(1)),[.025,.975]))
        assert np.allclose(v["top1_difference_ci"],np.quantile(t[ix].mean(1),[.025,.975]))
    print("M5_CALIBRATION_RECEIPT_AGGREGATES_PASS")
if __name__=="__main__": main()
