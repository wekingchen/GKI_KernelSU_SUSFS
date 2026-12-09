#!/usr/bin/env python3
"""Track the exact upstream build dependency tree, not just build.yml."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

KEY = "validated_build_inputs"
EXCLUDED_ROOTS = {"assets", "docs", "web"}
EXCLUDED_FILES = {"README.md", "README-EN.md", "CODE_OF_CONDUCT.md",
                  "LICENSE", ".gitignore", ".gitattributes"}
EXCLUDED_WORKFLOWS = {"Auto_Trigger.yml", "emergency-cleanup.yml",
                      "update-pages.yml"}


# Only these exact, known foreign version tables are irrelevant to the
# fixed Android 12 / 5.10 route. Unknown new paths remain monitored.
FOREIGN_VERSION_TABLES = {
    "data/android13/5.15.json", "data/android14/6.1.json",
    "data/android15/6.6.json", "data/android16/6.12.json",
}


def legacy_monitored(path):
    root = path.split("/", 1)[0]
    if root in EXCLUDED_ROOTS or path in EXCLUDED_FILES:
        return False
    if path.startswith(".github/ISSUE_TEMPLATE/"):
        return False
    if path.startswith(".github/workflows/"):
        return path.rsplit("/", 1)[-1] not in EXCLUDED_WORKFLOWS
    return True


def monitored(path):
    return legacy_monitored(path) and path not in FOREIGN_VERSION_TABLES


def tree_entries(ref, repo="."):
    # Only paths tracked by the upstream commit enter the fingerprint.
    raw = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "-z", ref])
    result = {}
    for item in raw.split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, kind, sha = meta.decode("ascii").split()
        path = name.decode("utf-8")
        result[path] = [mode, kind, sha]
    return result


def fingerprint(entries):
    payload = json.dumps(entries, sort_keys=True, ensure_ascii=True,
                         separators=(",", ":")).encode("ascii")
    return {"schema": 1, "sha256": hashlib.sha256(payload).hexdigest(),
            "entries": entries}


def validate(snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != 1:
        raise ValueError("invalid build input snapshot")
    entries = snapshot.get("entries")
    if not isinstance(entries, dict) or not entries:
        raise ValueError("empty or invalid build input entries")
    for path, item in entries.items():
        if (not isinstance(path, str) or not path or not legacy_monitored(path)
                or not isinstance(item, list) or len(item) != 3
                or item[0] not in {"100644", "100755", "120000", "160000"}
                or item[1] not in {"blob", "commit"}
                or not isinstance(item[2], str)
                or not re.fullmatch(r"[0-9a-f]{40}", item[2])):
            raise ValueError("invalid build input entry: " + str(path))
    if snapshot != fingerprint(entries):
        raise ValueError("build input fingerprint mismatch")
    # Verify the original checksum before projecting a legacy snapshot.
    # This removes only irrelevant entries, never adds unvalidated bytes.
    return {path: item for path, item in entries.items() if monitored(path)}


def prepare(state, upstream, mirror):
    current = {p: v for p, v in upstream.items() if monitored(p)}
    if ".github/workflows/build.yml" not in current:
        raise ValueError("upstream build.yml missing")
    previous = validate(state[KEY]) if KEY in state else None
    # An independently merged exact mirror must already contain these bytes.
    # Never copy the upstream shared files into a private candidate.
    mismatched = sorted(p for p, v in current.items() if mirror.get(p) != v)
    if previous is not None:
        mismatched += sorted(p for p in previous.keys() - current.keys() if p in mirror)
    if mismatched:
        raise ValueError("dev shared inputs not synchronized: " + ", ".join(mismatched[:20]))
    snap = fingerprint(current)
    changed = previous is None or previous != current
    differences = (sorted(current) if previous is None else
                   sorted(p for p in current.keys() | previous.keys()
                          if current.get(p) != previous.get(p)))
    return {**state, KEY: snap}, changed, differences


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["prepare", "check"])
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--mirror")
    ap.add_argument("--state", type=Path, required=True)
    args = ap.parse_args()
    state = json.loads(args.state.read_text(encoding="utf-8"))
    upstream = tree_entries(args.upstream)
    if args.mode == "check":
        expected = validate(state[KEY])
        actual = {p: v for p, v in upstream.items() if monitored(p)}
        if expected != actual:
            raise ValueError("upstream build inputs changed during regression")
        print("K50PRO_UPSTREAM_INPUTS_STILL_CURRENT=PASS")
        return
    if not args.mirror:
        raise ValueError("--mirror required in prepare mode")
    updated, changed, paths = prepare(state, upstream, tree_entries(args.mirror))
    args.state.write_text(json.dumps(updated, sort_keys=True, indent=2) + "\n",
                          encoding="utf-8")
    for path in paths:
        print("K50 Pro build input changed: " + path, file=sys.stderr)
    print("INPUTS_CHANGED=" + str(changed).lower())
    print("INPUTS_SHA256=" + updated[KEY]["sha256"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit("K50PRO_INPUTS_REJECTED: " + str(exc))
