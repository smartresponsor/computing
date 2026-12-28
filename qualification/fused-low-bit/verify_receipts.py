import hashlib,json,statistics,subprocess
from pathlib import Path
p=Path(__file__).resolve().parent
def h(b): return hashlib.sha256(b).hexdigest()
for phase in ('f1','f2'):
    r=json.loads((p/f'{phase}-receipt.json').read_text())
    log=(p/f'{phase}.log').read_bytes()
    assert h(log)==r['raw_log_sha256']
    groups={}
    codec=[]
    for line in log.decode().splitlines():
        a=line.split()
        if a[0]=='OP':
            k='x'.join(a[1:4]); rep=int(a[4]); vals=list(map(int,a[5:]))
            assert len(vals)==7 and min(vals)>0
            assert rep==len(groups.setdefault(k,[]))
            groups[k].append(vals)
        elif a[0]=='CODEC':
            assert int(a[1])==len(codec)
            codec.append(list(map(int,a[2:])))
    assert len(groups)==4 and all(len(v)==7 for v in groups.values())
    med={k:[int(statistics.median(a)) for a in zip(*v)] for k,v in groups.items()}
    assert med==(r['median_ns']['ops'] if phase=='f1' else r['median_ns'])
    if phase=='f1':
        assert len(codec)==7 and [int(statistics.median(a)) for a in zip(*codec)]==r['median_ns']['codec']
        source=subprocess.check_output(['git','show','bcdcee67163488bb2c17313c8e801bb0d0e09d41:qualification/fused-low-bit/f1.c'],cwd=p)
        assert h(source)==r['source_sha256']
    else:
        assert h((p/'f1.c').read_bytes())==r['f1_include_sha256']
        assert h((p/'f2.c').read_bytes())==r['source_sha256']
        assert all(a[4]>1.1*a[3] and a[4]>0.9*a[1] for a in med.values())
    assert f'{phase.upper()}_' in log.decode() and 'EXACT_PASS_NO_GPU' in log.decode()
    assert r['live_authorized'] is False
print('F1_F2_RECEIPTS_PASS_STOP_GATE_NO_GPU')
