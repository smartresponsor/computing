"""Recheck all aggregate results from recorded per-window/matrix metrics."""
import json
import math
from pathlib import Path
import numpy as np

def check(receipt):
    arms=receipt["arms"]
    ref=arms["reference"]
    assert ref["tokens"]==4080
    for name,a in arms.items():
        assert a["block_sha256"]==ref["block_sha256"]
        assert [(x["index"],x["start"],x["count"]) for x in a["rows"]]==[(x["index"],x["start"],x["count"]) for x in ref["rows"]]
        count=sum(x["count"] for x in a["rows"])
        assert count==4080
        assert math.isclose(a["perplexity"],math.exp(sum(x["nll"] for x in a["rows"])/count))
        assert math.isclose(a["top1"],sum(x["top1"] for x in a["rows"])/count)
        if name!="reference":
            s=a["matrix_stats"]
            assert len(s)==210 and sum(x["elements"] for x in s)==a["eligible_parameters"]
            p=a["storage_projection"]
            assert p["packed_bytes"]==sum(x["packed_bytes"] for x in s)
            assert p["scale_bytes"]==sum(x["scale_bytes"] for x in s)
            assert p["total_bytes"]==p["packed_bytes"]+p["scale_bytes"]+a["unchanged_parameters"]*2
            assert math.isclose(a["weight_error"]["relative_frobenius"],math.sqrt(sum(x["sse"] for x in s)/sum(x["energy"] for x in s)))
    ix=np.random.default_rng(20261228).integers(0,16,size=(10000,16))
    for k,v in receipt["comparisons"].items():
        a,b=(arms[n] for n in k.split("_vs_"))
        diffs=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])])/255
        acc=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])/255
        assert math.isclose(v["perplexity_ratio"],a["perplexity"]/b["perplexity"])
        assert np.allclose(v["ratio_ci"],np.quantile(np.exp(diffs[ix].mean(1)),[.025,.975]))
        assert np.allclose(v["top1_difference_ci"],np.quantile(acc[ix].mean(1),[.025,.975]))
    print("M5_ALPHABET_RECEIPT_AGGREGATES_PASS")

if __name__=="__main__":
    check(json.loads(Path(__file__).with_name("receipt.json").read_bytes()))
