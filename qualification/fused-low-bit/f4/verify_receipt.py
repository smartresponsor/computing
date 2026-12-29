"""Independent compact replay of F4 result, no compute or GPU."""
import hashlib,json,statistics
from pathlib import Path
P=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
r=json.loads((P/'receipt.json').read_bytes())
gpu=P.parent/'f3/matrix/gpu-matrix-receipt.json'
assert sha(gpu)==r['gpu_matrix_sha256']
assert sha(P.parent/'f3/matrix/protected-root-audit.json')==r['protected_root_audit_sha256']
for n,h in r['logs'].items():assert sha(P/n)==h
g=json.loads(gpu.read_bytes());assert len(g['rows'])==48
for c,x in r['cpu_raw'].items():
    assert [row['rep'] for row in x]==list(range(8))
    for f in ['prep_ns','oracle_ns','local_first_ns','local_warm_ns','prepared_first_ns','prepared_warm_ns']:
        assert statistics.median(z[f] for z in x[1:])==r['cpu_stats'][c][f]['median']
    assert statistics.median(z['hash_ns'] for z in r['hash_raw'][c][1:])==r['hash_stats'][c]['hash_ns']['median']
for cell,c in r['cells'].items():
    key='f3-'+cell+'-blocks8'
    raw=[z['pair']['steps'][1] for z in g['rows'] if z['fixture']==key]
    assert len(raw)==3
    assert statistics.median(z['api_wall_ns'] for z in raw)==c['gpu_blocks8_warm_api_ns']
    assert statistics.median(z['launch_sync_ns'] for z in raw)==c['gpu_blocks8_launch_sync_ns']
    su=[sum(z[k] for k in ['alloc_ns','h2d_ns','launch_sync_ns','d2h_ns','free_ns']) for z in raw]
    assert statistics.median(su)==c['gpu_blocks8_driver_sum_ns']
    assert statistics.median(z['api_wall_ns']-s for z,s in zip(raw,su,strict=True))==c['gpu_blocks8_unattributed_ns']
    ids=['f3-'+cell+'-'+a for a in ['group22','group19','blocks8','predecoded']]
    best=min(r['cpu_stats'][a]['prepared_warm_ns']['median'] for a in ids)
    assert best==c['best_cpu_prepared_ns'] and c['practical_gate']==(c['gpu_blocks8_warm_api_ns']<=.9*best)
assert not any(c['practical_gate'] for c in r['cells'].values()) and not r['practical_gate']
print('F4_RECEIPT_REPLAY_PASS_NO_GPU')
