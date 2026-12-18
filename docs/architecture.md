# Proposed architecture and contracts
Status: draft; not canon-approved. No implementation.

## Scope
Consumers (CLI, external framework or loader) call validate → prepare → plan → execute. The core provides typed numerical operations, representation, kernels, planner and executor. The external consumer owns files, models, tokenizer, orchestration, networking, and business logic. Offline calibration and benchmarks are outside the hot path. Symfony 8/PHP 8.4 with default App namespace is only a possible future fleet control plane; Python is for independent experiments. No new graph runtime, tokenizer, model server, HTTP daemon, proprietary disk format, GPU, AMX or ARM in the initial scope.

| Role | Input | Output | Boundary |
|---|---|---|---|
| contract/tensor | Typed shape/layout/limits | Validated values | No IO |
| quantizer | Floats, scales | Discrete weights and metadata | Optional lossy conversion; no inference |
| codec | Discrete weights, format | Immutable prepared weights | Lossless; validate length, metadata, codes |
| kernel | Prepared weights, activations, scratch | Accumulator | No IO/logging/locks/allocation in hot loop |
| planner | Shape, density, ISA, policy | Immutable execution plan and scratch size | Deterministic fallback, no unsupported ISA |
| executor | Plan, weights, input, output, workspace | Result, optional receipt | Bounded resources, exclusive scratch, deterministic writes |
| diagnostic | Measured facts | Report | Unknown is not zero; no invented metrics |
| external integration | Files/framework input | Result/exit code | Thin shell; never imported by core |

Single Rust library initially, role-first candidate modules contract, tensor, quantizer, codec, kernel, planner, executor, diagnostic; use native snake_case and only real responsibilities. No empty scaffold, Ports and Adapters, /src/Domain/, or microservices. Use data-oriented design, type-driven validation, composition, functional core/imperative shell, contextual SOLID, static dispatch in inner loops and runtime ISA selection once per plan. Public APIs deliberate, internal visibility restricted. Dependencies point toward mathematical contracts; core cannot import shell, framework, benchmarks or filesystem. Final placement depends on Canonizating/Gating/Inspecting review.

## Numeric and data contracts
Y[B,M] = X[B,K] W[M,K]^T. GEMV is B=1; GEMM B>1. Proposed signed INT8 activations and ternary {-1,0,1} or pentary {-2,-1,0,1,2} weights. i64 independent oracle. Conservative pentary term bound 256, checked K*256 <= i32::MAX for fast i32 accumulation or widen/reject. Validate all buffer length, stride, shape and offset calculations. Group-wise scales are applied per group before summation; no global scale when groups differ. Separate lossy quantization (rounding ties, scale, clipping, calibration and error) from exact representation. Binary/four-level only if justified by workload.
Ternary packing 3^5=243 states per byte (1.6 payload bits/weight); pentary 5^3=125 states per byte (8/3). Five ternary digits are not five-level weights. Candidate sparse bitmap with 2-bit nonzero codes: 1+2d payload bits/weight for nonzero density d, excluding metadata. Compare bitplanes, dense and block sparse; include padding, headers, alignment, indices and scales in actual bytes/weight. No assumption that compression improves speed. Specify canonical tails, invalid codes, version, endianness, scale metadata and resource caps.
Validate → prepare immutable shareable W → plan immutable supported variant, tiles and scratch requirements → execute borrowed input, exclusive mutable output and workspace. Reject malformed metadata and unsupported format/ISA; exact discrete results; float tolerance separately. No silent wrap/saturation/cast or unchecked sizes. Output invalid on failure unless an explicit atomic wrapper is defined. Zero-size policy proposed reject until consumer contract established. Errors: shape/layout, dtype/format, invalid code, overflow, limit, unsupported ISA, cancellation and worker failure. IO errors only external. No panic on malformed input; explicit allocation/OOM policy. Safe wrappers around small unsafe intrinsic leaf functions; verify ISA and OS vector state, bounds, aliasing, lifetime, alignment, initialization, tails and accumulator bounds. Portable scalar fallback required.
