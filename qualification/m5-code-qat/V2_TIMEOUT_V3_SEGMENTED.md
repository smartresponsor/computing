# V2 transport timeout; V3 checkpoint remediation

Owner GO 2026-12-28 UTC for V2, exact signed commit
1fd6f8cd6f9801d981d6e220cbae05e6465148f7. The first ternary training
call returned MCP request timed out, not a model result. No final
checkpoint/receipt was present, and no residual training process
was observed. The transport did not return step or RSS evidence,
so V2 full-model RAM/performance is UNKNOWN. No credited training
or final evaluations, no automatic retry.

V3 uses the same recomputed STE mechanism, exact frozen teacher
targets, initial calibrated weights, rank, learning rates, 24
steps, 1,536 target positions, data ordering, memory cap and
fresh final corpus. Change only execution scheduling: six four-step
segments per alphabet. Each invocation loads the exact original
model and restores all trainable parameters and AdamW per-parameter
step/first and second moment tensors from a safetensors checkpoint.
Verify full prior segment hash chain, exact teacher and initializer
pins, expected step number and optimizer state names, shapes and
finite values. Commit each finished segment separately. No pickle,
no partial-step replay. Persist step loss/gradient/RSS and elapsed
time per segment. Final export only after 24 verified steps.
No extra training steps, no evaluation until all three arms frozen.

Synthetic checkpoint test: four steps, save parameter/AdamW state,
four more steps; restore checkpoint and repeat last four steps;
all final parameters and optimizer tensors bit identical. V3
input artifacts copied to an isolated local directory and all
hashes verified. No V3 training yet. Separate owner GO required
after the V2 timeout under the original no-auto-retry policy.
