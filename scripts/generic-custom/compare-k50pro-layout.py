#!/usr/bin/env python3
"""Check actual pahole layout, not just genksyms CRC. Fail on missing evidence."""
import argparse
import json
import re
from pathlib import Path

TYPES = ("task_group", "cfs_rq", "rq", "task_struct", "sched_entity",
         "cgroup_subsys_state", "css_set")
LOC = re.compile(r"/\*\s*(\d+)(?::\s*(\d+))?\s+(\d+)\s*\*/")
SIZE = re.compile(r"\bsize:\s*(\d+)")
RESERVE = re.compile(r"\bandroid_kabi_reserved1\b")

def read_layout(path, name):
    text = path.read_text()
    if not re.search(r"\bstruct\s+" + re.escape(name) + r"\s*\{", text):
        raise ValueError(f"{name}: actual struct not found")
    sizes = SIZE.findall(text)
    if not sizes:
        raise ValueError(f"{name}: size not found")
    # Match all displayed member positions, including nested aggregates.
    # Candidate adds one anonymous union over an existing reserve in task_group.
    # Ignore formatting and type spelling; retain member names, offsets, bit offsets and sizes.
    result = {}
    for line in text.splitlines():
        match = LOC.search(line)
        if not match:
            continue
        decl = line[:match.start()].strip()
        if not decl.endswith(";"):
            continue
        decl = decl[:-1].strip()
        if name == "task_group" and ("k50_bw" in decl or RESERVE.search(decl)):
            continue
        if not decl or decl == "}":
            # Anonymous aggregate can be checked by its other named members;
            # the only new anonymous aggregate is checked below separately.
            continue
        # Use declaration as identity to avoid conflating duplicate nested fields.
        key = " ".join(decl.split())
        result.setdefault(key, []).append(tuple(int(x) if x is not None else None for x in match.groups()))
    if len(result) < 2:
        raise ValueError(f"{name}: too few member offsets")
    return int(sizes[-1]), result, text

def reserve_slot(base_text, candidate_text):
    """Validate a real 8-byte union; allow pahole's adjacent relative reprint."""
    def members(text, name):
        out = []
        for i, line in enumerate(text.splitlines()):
            m = LOC.search(line)
            if m and re.search(r"\b" + name + r"\s*;", line[:m.start()]):
                out.append((i, int(m[1]), m[2], int(m[3])))
        return out
    old = members(base_text, "android_kabi_reserved1")
    ptr = members(candidate_text, "k50_bw")
    reserved = members(candidate_text, "android_kabi_reserved1")
    report = {"baseline": old, "pointer": ptr, "candidate_reserve": reserved,
              "union": [], "relative_reprint": False, "pass": False}
    if len(old) != 1 or len(ptr) not in (1, 2) or len(reserved) != len(ptr):
        return report
    _, offset, bit, size = old[0]
    if bit is not None or size != 8 or any(x[2] is not None or x[3] != size for x in ptr + reserved):
        return report
    lines = candidate_text.splitlines()
    stack, unions = [], []
    for i, line in enumerate(lines):
        decl = line.split("/*", 1)[0]
        if re.search(r"\b(?:struct|union)\b[^;{}]*\{\s*$", decl):
            stack.append((i, bool(re.search(r"\bunion\b", decl))))
        elif re.match(r"\s*}", decl) and stack:
            start, is_union = stack.pop()
            if is_union and len(stack) == 1:
                p = [x for x in ptr if start < x[0] < i]
                q = [x for x in reserved if start < x[0] < i]
                if not p and not q:
                    continue
                if len(p) != 1 or len(q) != 1:
                    return report
                m = LOC.search(line)
                coord = [int(m[1]), m[2], int(m[3])] if m else None
                unions.append((start, i, coord, p[0], q[0]))
    report["union"] = [u[2] for u in unions]
    if len(unions) != len(ptr):
        return report
    a = unions[0]
    if a[2] != [offset, None, size] or a[3][1] != a[4][1] or a[3][1] not in (0, offset):
        return report
    if len(unions) == 2:
        # Actual pahole output from Run 46357771459: an immediately adjacent
        # second rendering of the same union, with local offsets and NO
        # enclosing member location. Do not accept a second allocated union.
        b = unions[1]
        if b[2] is not None or b[3][1] != 0 or b[4][1] != 0:
            return report
        if any(line.strip() for line in lines[a[1]+1:b[0]]):
            return report
        # Require the exact same declarations and nesting, ignoring whitespace
        # and offset annotations. This excludes another different union.
        def shape(u):
            return [" ".join(line.split("/*", 1)[0].split())
                    for line in lines[u[0]:u[1]+1]
                    if line.split("/*", 1)[0].strip()]
        if shape(a) != shape(b):
            return report
        report["relative_reprint"] = True
    report["pass"] = True
    return report

def compare(base, candidate):
    result = {}
    for name in TYPES:
        a, am, at = read_layout(base / f"layout-{name}.txt", name)
        b, bm, bt = read_layout(candidate / f"layout-{name}.txt", name)
        changed = sorted(k for k in am.keys() | bm.keys() if am.get(k) != bm.get(k))
        slot = True
        if name == "task_group":
            slot_report = reserve_slot(at, bt)
            slot = slot_report["pass"]
        result[name] = {"baseline_size": a, "candidate_size": b,
                        "changed_members": changed, "reserve_slot_match": slot,
                        "pass": a == b and not changed and slot}
        if name == "task_group":
            result[name]["reserve_evidence"] = slot_report
    return {"types": result, "result": "LAYOUT_MATCH" if all(x["pass"] for x in result.values()) else "LAYOUT_REVIEW_REQUIRED"}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("candidate", type=Path)
    a = p.parse_args()
    try:
        report = compare(a.baseline, a.candidate)
    except (OSError, ValueError) as exc:
        p.exit(2, f"Layout evidence rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return int(report["result"] != "LAYOUT_MATCH")

if __name__ == "__main__":
    raise SystemExit(main())
