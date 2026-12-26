#!/usr/bin/env python3
"""E28 disposable user-systemd cgroup proof, no GPU or production service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import uuid

SYSTEMCTL = "/usr/bin/systemctl"
SYSTEMD_RUN = "/usr/bin/systemd-run"
PYTHON = "/usr/bin/python3"
SELF = Path(__file__).resolve()
CGROOT = Path("/sys/fs/cgroup")
PROPERTIES = (
    "Id", "LoadState", "ActiveState", "SubState", "Result", "InvocationID",
    "ControlGroup", "MainPID", "KillMode", "SendSIGKILL", "Delegate",
    "Restart", "Type", "RuntimeMaxUSec", "TimeoutStopUSec", "NoNewPrivileges",
    "TasksMax", "Transient",
)

def need(ok, why):
    if not ok:
        raise RuntimeError(why)

def cmd(args, timeout=5, allow_fail=False):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    if not allow_fail:
        need(result.returncode == 0, f"COMMAND_FAILED:{Path(args[0]).name}:{result.returncode}:{result.stderr[:400]}")
    return result

def show(unit):
    result = cmd([SYSTEMCTL, "--user", "show", "--no-pager",
                  *[f"--property={p}" for p in PROPERTIES], "--", unit],
                 allow_fail=True)
    fields = {}
    for line in result.stdout.splitlines():
        key, sep, val = line.partition("=")
        need(sep and key in PROPERTIES and key not in fields, "MALFORMED_UNIT_PROPERTIES")
        fields[key] = val
    need(fields.get("LoadState") == "not-found" or result.returncode == 0,
         "UNIT_INSPECTION_FAILED")
    return fields

def stat_fields(text):
    left, sep, right = text.rpartition(") ")
    need(sep and "(" in left, "PROC_STAT_INVALID")
    pid = int(left.split(" ", 1)[0])
    parts = right.split()
    need(len(parts) >= 20, "PROC_STAT_SHORT")
    return dict(pid=pid, state=parts[0], ppid=int(parts[1]), pgrp=int(parts[2]),
                session=int(parts[3]), start_ticks=int(parts[19]))

def proc(pid):
    root = Path("/proc") / str(pid)
    try:
        fields = stat_fields((root / "stat").read_text())
        cgroups = (root / "cgroup").read_text().splitlines()
        status = (root / "status").read_text().splitlines()
        uid_line = next(line for line in status if line.startswith("Uid:"))
        ignored = int(next(line for line in status if line.startswith("SigIgn:")).split()[1], 16)
        second = stat_fields((root / "stat").read_text())
    except FileNotFoundError:
        return None
    need(fields["pid"] == pid and second["start_ticks"] == fields["start_ticks"], "PID_IDENTITY_CHANGED")
    need(len(cgroups) == 1 and cgroups[0].startswith("0::/"), "NOT_UNIFIED_CGROUP")
    fields.update(cgroup=cgroups[0][3:], uid=int(uid_line.split()[1]), sigterm_ignored=bool(ignored & (1 << (signal.SIGTERM - 1))))
    return fields

def populated(text):
    values = []
    for line in text.splitlines():
        p = line.split()
        need(len(p) == 2, "CGROUP_EVENTS_MALFORMED")
        if p[0] == "populated":
            values.append(p[1])
    need(len(values) == 1 and values[0] in ("0", "1"), "CGROUP_POPULATED_UNVERIFIED")
    return values[0] == "1"

def cgroup_path(unit, group):
    prefix = f"/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/"
    need(group.startswith(prefix) and group.endswith("/" + unit)
         and all(p not in (".", "..", "") for p in group[1:].split("/")),
         "OUTSIDE_EXACT_USER_FIXTURE_CGROUP")
    p = CGROOT / group.lstrip("/")
    need(p.resolve() == p, "CGROUP_PATH_ALIAS")
    return p

def fixed_contract(props, unit):
    expected = dict(Id=unit, LoadState="loaded", KillMode="control-group",
                    SendSIGKILL="yes", Delegate="no", Restart="no", Type="exec",
                    NoNewPrivileges="yes", TasksMax="8", Transient="yes",
                    RuntimeMaxUSec="15s", TimeoutStopUSec="1s")
    need(all(props.get(k) == v for k, v in expected.items()),
         "UNIT_CONTRACT_MISMATCH")
    need(re.fullmatch(r"[0-9a-f]{32}", props.get("InvocationID", "")) is not None
         and props["InvocationID"] != "0" * 32, "INVOCATION_UNVERIFIED")
    need(props.get("ActiveState") == "active" and int(props.get("MainPID", "0")) > 1,
         "UNIT_NOT_ACTIVE")

def identified_members(unit, props):
    fixed_contract(props, unit)
    path = cgroup_path(unit, props["ControlGroup"])
    inode = path.stat()
    need(populated((path / "cgroup.events").read_text()), "CGROUP_NOT_POPULATED")
    ids = [int(s) for s in (path / "cgroup.procs").read_text().split()]
    if len(ids) != 3 or len(set(ids)) != 3:
        return None
    members = [proc(pid) for pid in ids]
    if any(p is None for p in members):
        return None
    by_pid = {p["pid"]: p for p in members}
    main = by_pid.get(int(props["MainPID"]))
    if main is None:
        return None
    children = [p for p in members if p["ppid"] == main["pid"]]
    if len(children) != 1:
        return None
    child = children[0]
    grandchildren = [p for p in members if p["ppid"] == child["pid"]]
    if len(grandchildren) != 1:
        return None
    grand = grandchildren[0]
    if not grand["sigterm_ignored"]:
        return None
    need(all(p["uid"] == os.getuid() and p["cgroup"] == props["ControlGroup"]
             and p["state"] != "Z" for p in members), "MEMBER_SCOPE_UNVERIFIED")
    need(child["session"] == child["pid"] and grand["session"] == grand["pid"]
         and child["session"] != main["session"] and grand["session"] != child["session"],
         "SETSID_DESCENDANTS_UNVERIFIED")
    again = show(unit)
    need(again.get("InvocationID") == props["InvocationID"] and
         again.get("ControlGroup") == props["ControlGroup"] and
         again.get("MainPID") == props["MainPID"], "UNIT_IDENTITY_CHANGED")
    need((path.stat().st_dev, path.stat().st_ino) == (inode.st_dev, inode.st_ino),
         "CGROUP_IDENTITY_CHANGED")
    return path, (inode.st_dev, inode.st_ino), [main, child, grand]

def observe_end(path, inode, members, timeout_seconds):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        current = [proc(p["pid"]) for p in members]
        gone = [q is None or q["start_ticks"] != p["start_ticks"]
                for q, p in zip(current, members)]
        try:
            st = path.stat()
            need((st.st_dev, st.st_ino) == inode, "CGROUP_REPLACED")
            empty = not populated((path / "cgroup.events").read_text())
            state = "empty" if empty else "populated"
        except FileNotFoundError:
            # The exact unit cgroup may be collected after manager teardown.
            empty = not path.exists()
            state = "removed" if empty else "unobservable"
        if all(gone) and empty:
            return dict(cgroup_state=state, all_exact_pids_gone=True)
        time.sleep(0.05)
    raise RuntimeError("TREE_EXIT_OR_REAP_UNVERIFIED")

def fixture(level):
    need(os.getuid() == 1000, "FIXTURE_REQUIRES_OWNER_UID")
    if level == "grandchild":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        time.sleep(40)
        return
    next_level = "child" if level == "parent" else "grandchild"
    child = subprocess.Popen([PYTHON, "-I", "-B", str(SELF), "--fixture", next_level],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    child.wait(timeout=45)

def run_case(mode, receipt):
    unit = f"e28-tree-{uuid.uuid4().hex}.service"
    receipt.update(unit=unit, mode=mode)
    need(show(unit).get("LoadState") == "not-found", "FIXTURE_UNIT_COLLISION")
    invocation = None
    try:
        cmd([SYSTEMD_RUN, "--user", "--quiet", f"--unit={unit}", "--service-type=exec",
             "--property=KillMode=control-group", "--property=SendSIGKILL=yes",
             "--property=Delegate=no", "--property=Restart=no",
             "--property=RuntimeMaxSec=15s", "--property=TimeoutStopSec=1s",
             "--property=TasksMax=8", "--property=NoNewPrivileges=yes",
             "--property=StandardOutput=null", "--property=StandardError=null",
             "--", PYTHON, "-I", "-B", str(SELF), "--fixture", "parent"])
        deadline = time.monotonic() + 5
        found = None
        while time.monotonic() < deadline:
            props = show(unit)
            fixed_contract(props, unit)
            invocation = props["InvocationID"]
            found = identified_members(unit, props)
            if found:
                break
            time.sleep(0.05)
        need(found is not None, "TREE_MEMBERSHIP_UNVERIFIED")
        path, inode, members = found
        receipt.update(invocation=invocation, cgroup=str(path), cgroup_inode=list(inode),
                       members=members, properties=props)
        if mode == "explicit_stop":
            need(show(unit).get("InvocationID") == invocation, "STOP_INVOCATION_CHANGED")
            cmd([SYSTEMCTL, "--user", "stop", "--", unit], timeout=5)
            summary = observe_end(path, inode, members, 5)
        else:
            summary = observe_end(path, inode, members, 19)
        end = show(unit)
        if mode == "runtime_timeout":
            need(end.get("Result") == "timeout" and
                 end.get("InvocationID") == invocation and end.get("ActiveState") == "failed",
                 "RUNTIME_TIMEOUT_WITNESS_MISSING")
        else:
            need(end.get("LoadState") == "not-found" or end.get("ActiveState") in ("inactive", "failed"),
                 "UNIT_STOP_UNVERIFIED")
        receipt.update(summary, final=end, status="PASS")
    finally:
        if invocation:
            end = show(unit)
            if end.get("InvocationID") == invocation:
                if end.get("ActiveState") in ("active", "activating", "deactivating"):
                    cmd([SYSTEMCTL, "--user", "stop", "--", unit], timeout=5)
                end = show(unit)
                if end.get("InvocationID") == invocation and end.get("ActiveState") == "failed":
                    cmd([SYSTEMCTL, "--user", "reset-failed", "--", unit])

def selftest():
    # Parsing and fail-closed rules only; never touch the user service manager.
    text = "42 (name with ) space) S 1 42 42 " + "0 " * 15 + "1234 0"
    p = stat_fields(text)
    need(p["pid"] == 42 and p["ppid"] == 1 and p["session"] == 42 and p["start_ticks"] == 1234, "STAT_FIXTURE")
    need(populated("populated 1\nfrozen 0\n"), "POPULATED_FIXTURE")
    need(not populated("frozen 0\npopulated 0\n"), "EMPTY_FIXTURE")
    for bad in ("", "populated 2\n", "populated 1\npopulated 0\n", "populated\n"):
        try:
            populated(bad)
        except RuntimeError:
            continue
        raise RuntimeError("INVALID_POPULATED_ACCEPTED")
    print("E28_TREE_PARSER_SELFTEST_PASS")

def qualify():
    need(os.getuid() == 1000 and os.geteuid() == 1000, "OWNER_UID_REQUIRED")
    need(cmd(["/usr/bin/stat", "-fc", "%T", str(CGROOT)]).stdout.strip() == "cgroup2fs", "CGROUP_V2_REQUIRED")
    os.umask(0o077)
    receipt = dict(schema=1, script_sha256=hashlib.sha256(SELF.read_bytes()).hexdigest(),
                   boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                   uid=os.getuid(), cases=[], production_mutation=False, gpu_invoked=False)
    out = SELF.parent / ("tree-receipt-" + uuid.uuid4().hex + ".json")
    try:
        cmd([SYSTEMCTL, "--user", "show", "--property=Version"])
        for mode in ("explicit_stop", "runtime_timeout"):
            case = {}
            receipt["cases"].append(case)
            run_case(mode, case)
        receipt["status"] = "E28_USER_CGROUP_TREE_PASS"
    except Exception as exc:
        receipt["status"] = "E28_USER_CGROUP_TREE_UNVERIFIED"
        receipt["error"] = str(exc)
    finally:
        # Exclusive receipt, keep failures as well as passes.
        with out.open("x", encoding="utf-8") as f:
            json.dump(receipt, f, sort_keys=True, indent=2)
            f.write("\n")
        print(json.dumps(dict(status=receipt["status"], receipt=str(out),
                              sha256=hashlib.sha256(out.read_bytes()).hexdigest(),
                              cases=[dict(mode=c["mode"], status=c.get("status", "UNVERIFIED"))
                                     for c in receipt["cases"]], error=receipt.get("error"))))
    return 0 if receipt["status"] == "E28_USER_CGROUP_TREE_PASS" else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--selftest", action="store_true")
    group.add_argument("--qualify", action="store_true")
    group.add_argument("--fixture", choices=("parent", "child", "grandchild"))
    args = ap.parse_args()
    if args.selftest:
        selftest()
    elif args.fixture:
        fixture(args.fixture)
    else:
        sys.exit(qualify())
