#!/usr/bin/env python3
"""Offline-only E22 matrix planner. It never starts another process."""
import argparse
import itertools
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

def plan(protocol, *, dual_socket=False, concurrent=False, candidate=False):
    work = protocol["workload"]
    roles = work["backend_roles"] if candidate else ["reference"]
    sockets = work["socket_modes"] if dual_socket else ["one"]
    batches = work["concurrent_sequences"] if concurrent else [1]
    rows = []
    for ctx, sequences, socket in itertools.product(
            work["context_capacity"], batches, sockets):
        for repeat in range(1, work["timed_repeats"] + 1):
            order = roles if (repeat + ctx + sequences + (socket == "all")) % 2 else roles[::-1]
            for backend in order:
                row_id = f"c{ctx}-s{sequences}-{socket}-{backend}-r{repeat}"
                rows.append(dict(id=row_id, context_capacity=ctx,
                                 prompt_id=str(ctx), concurrent_sequences=sequences,
                                 socket_mode=socket, backend_role=backend, repeat=repeat,
                                 predict_tokens=work["predict_tokens"],
                                 status="HOLD_NO_RUN_AUTHORITY"))
    if len(rows) > protocol["budgets"]["timed_run_max"]:
        raise ValueError("plan exceeds timed observation budget")
    return rows

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dual-socket", action="store_true")
    parser.add_argument("--concurrent", action="store_true")
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    p = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
    rows = plan(p, dual_socket=args.dual_socket,
                concurrent=args.concurrent, candidate=args.candidate)
    print(json.dumps({"status": "HOLD_NO_RUN_AUTHORITY",
                      "timed_count": len(rows), "rows": rows}, indent=2))

if __name__ == "__main__":
    main()
