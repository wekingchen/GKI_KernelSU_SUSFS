#!/usr/bin/env python3
"""Compare experiment exports, never certify OEM module ABI from CRCs alone."""
import argparse
import json
import re
from pathlib import Path

def exports(path):
    result = {}
    for line in path.read_text().splitlines():
        fields = line.split()
        if not fields:
            continue
        if len(fields) < 4 or not re.fullmatch(r"0x[0-9a-fA-F]{8}", fields[0]):
            raise ValueError(f"Invalid Module.symvers line: {line}")
        crc, name, owner, kind = fields[:4]
        value = (crc.lower(), owner, kind, tuple(fields[4:]))
        if name in result and result[name] != value:
            raise ValueError(f"Conflicting duplicate export: {name}")
        result[name] = value
    if not result:
        raise ValueError("Empty Module.symvers")
    return result

def compare(base, candidate):
    if (base / "mode.txt").read_text().strip() not in {"baseline", "baseline-layout-probe"}:
        raise ValueError("First directory must contain baseline mode")
    if (candidate / "mode.txt").read_text().strip() not in {"macvlan", "pids-probe", "pids-slot-probe", "cpu-probe", "cpu-sidecar-probe", "full-probe", "joint-probe"}:
        raise ValueError("Second directory must contain a probe or macvlan mode")
    for name in ("source-commit.txt", "tracked-source-diff.sha256", "before.defconfig"):
        if (base / name).read_bytes() != (candidate / name).read_bytes():
            raise ValueError(f"Input mismatch: {name}; comparison is not controlled")
    for name in ("repo-manifest.xml", "KernelSU.commit"):
        a, b = base / name, candidate / name
        if a.exists() != b.exists() or (a.exists() and a.read_bytes() != b.read_bytes()):
            raise ValueError(f"Input mismatch: {name}")
    a, b = exports(base / "Module.symvers"), exports(candidate / "Module.symvers")
    removed = sorted(a.keys() - b.keys())
    added = sorted(b.keys() - a.keys())
    changed = {n: {"before": a[n], "after": b[n]} for n in sorted(a.keys() & b.keys()) if a[n] != b[n]}
    return {"baseline_exports": len(a), "candidate_exports": len(b),
            "removed": removed, "added": added, "changed": changed,
            "result": "EXPORT_REGRESSION" if removed or changed else "NO_OBSERVED_EXPORT_REGRESSION",
            "limitation": "CRC comparison only; untracked inputs, OEM module dependencies and runtime structure compatibility require separate review"}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("candidate", type=Path)
    a = p.parse_args()
    try:
        report = compare(a.baseline, a.candidate)
    except (OSError, ValueError) as exc:
        p.exit(2, f"Evidence rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return int(report["result"] == "EXPORT_REGRESSION")

if __name__ == "__main__":
    raise SystemExit(main())
