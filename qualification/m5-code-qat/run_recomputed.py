"""V2 campaign entry; pending a separate owner GO. No launch on import."""
import importlib.util
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("recomputed",HERE/"qat_recomputed.py")
V=importlib.util.module_from_spec(spec);spec.loader.exec_module(V)
Q=V.Q
def main():
    assert len(sys.argv)==3
    root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
    Q.rootdir=lambda r:r/"qat-v2"
    Q.QATLinear=V.BoundedQATLinear
    Q.C.configure()
    assert (Q.rootdir(root)/"teacher-receipt.json").exists()
    if mode.startswith("train-") and mode[6:] in Q.ALPH:Q.train(root,mode[6:])
    elif mode.startswith("eval-") and mode[5:] in ("reference",*(a+"-"+b for a in Q.ALPH for b in ("initial","scaleonly","qat"))):Q.evaluate(root,mode[5:])
    else:raise ValueError("mode")
if __name__=="__main__":main()
