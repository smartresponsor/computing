"""Evaluate frozen combined swaps on the exact ranking blocks to measure additive proxy error."""
import importlib.util,sys,resource
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("mix",HERE/"mix.py");M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
if __name__=="__main__":
    root=Path(sys.argv[1]).resolve();mode=sys.argv[2];pin=sys.argv[3];assert mode in ("int4",)+tuple(f"mix{k}" for k in M.BUDGETS)
    d=M.work(root);p=d/"selection.json";assert M.D.file_sha(p)==pin;s=M.read(p);a=s["arms"][mode]
    M.C.configure();_,model,mods,i,p=M.setup(root);size=M.assign(mods,i,p,set(a["chosen"]));assert size==113095296-a["saved_bytes"]
    blocks=M.blocks(root,s["calibration_sha256"])[:4];rows=M.M.tune_score(model,blocks);rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
    delta=sum(x["nll"] for x in rows)-sum(x["nll"] for x in s["baseline"]);assert mode!="int4" or rows==s["baseline"]
    out=d/f"proxy-{mode}.json";assert not out.exists();M.D.write_json(out,dict(mode=mode,selection_sha256=pin,rows=rows,actual_delta_nll=delta,proxy_delta_nll=a["proxy_delta_nll"],proxy_error_nll=delta-a["proxy_delta_nll"],peak_rss_kib=rss))
    print("PROXY_CHECK_PASS",mode,delta,a["proxy_delta_nll"],delta-a["proxy_delta_nll"])
