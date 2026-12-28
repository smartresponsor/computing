# V1 resource stop, V2 offline remediation

V1 preregistration c29b480546758a73b764ff0792b9f418a91b017c.
Exact code SHA256
2bc938756ee3c9bf7741c6d90f0918ff305666524966b3ef3a712661fc088c74.
Teacher targets frozen 24 steps, 1,536 tokens.
First ternary attempt Bootstrap execution
52590fdb-c168-4f2b-b02e-28ff293d6f20, exit 1,
elapsed 27,215 ms. Step 0 loss 12.18101692199707,
peak RSS 3,281,504 KiB; step 1 loss 8.387656211853027,
peak RSS 4,758,724 KiB. The preregistered check
rss < 3,600,000 stopped the process after step 1. No trained
export or receipt was created; no other arm or final evaluation
run. No credit for incomplete training. No runtime or limits
changed. V1 is blocked, not a model-quality result.

The original STE expression retains too many full dense intermediates
across layers for this host. V2 recomputes each layer's exact q,
scaled FP32 weight and clipped surrogate derivatives on backward.
Store only input and existing parameter/buffer references, not
the dense weights or q/proxy from all 210 layers. No change to
normalization, actual forward, alphabet, budget, optimizer or
evaluation protocol. Synthetic fixtures for all three formats
verify forward bit equality, input/A/B/scale gradients within
rtol 2e-5 atol 2e-6, and exact export equality.

No live V2 model run yet. Separate V2 owner GO required (V1
explicitly prohibits automatic retry). Reuse frozen teacher
targets and pinned TinyStories corpus exactly; retain original
failed V1 directory and continue in a separate V2 directory.
Same 3.6M KiB peak RSS and 120s per-stage stop; no changed
limits. V2 is a mechanism change, not a new learning method.

Additional offline eight-layer 256x256 synthetic saved-tensor hook
screen (excluding existing buffers/parameters): original graph saved
6,356,992 unique bytes, recomputed graph 262,144 bytes (95.88%
reduction). This is not measured full-model process RSS. V2 full
model execution remains unverified. The new local campaign directory
has copied exact teacher/validation artifacts with all hashes
verified; no training has been performed in it.
