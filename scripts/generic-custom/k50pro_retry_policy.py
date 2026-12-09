#!/usr/bin/env python3
"""Fail-closed policy for one targeted retry of an interrupted K50 Pro job."""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PROFILES = ("baseline-layout-probe", "joint-probe")
NAMES = {
    profile: f"build-k50pro-full / build ({profile}) / 5.10.209-android12-2024-05-BakaSU"
    for profile in PROFILES
}
OTHER = {
    "resolve-version": "success",
    "get-ksu-manager / get_ksu_manager": "success",
    "build-k50pro-full / regression": "success",
    "5.10.209-android12-2024-05": "skipped",
    "build-k50pro-full / compare-joint": "skipped",
}


def latest_jobs(payload, run_id, sha, attempt):
    jobs = payload["jobs"]
    if payload["total_count"] != len(jobs) or not jobs:
        raise ValueError("incomplete jobs response")
    latest = {}
    seen = set()
    names_by_attempt = set()
    for job in jobs:
        number = job["run_attempt"]
        name = job["name"]
        jid = job["id"]
        if (job["run_id"] != run_id or job["head_sha"] != sha or
                type(number) is not int or not 1 <= number <= attempt or
                type(jid) is not int or jid <= 0 or jid in seen):
            raise ValueError("job identity mismatch")
        seen.add(jid)
        if (name, number) in names_by_attempt:
            raise ValueError("ambiguous job for name and attempt")
        names_by_attempt.add((name, number))
        old = latest.get(name)
        if old is None or old["run_attempt"] < number:
            latest[name] = job
    return latest


def successful_kernel_ids(payload, run_id, sha, attempt):
    latest = latest_jobs(payload, run_id, sha, attempt)
    result = []
    for name in NAMES.values():
        job = latest.get(name)
        if not job or (job["status"], job["conclusion"]) != ("completed", "success"):
            raise ValueError("both exact kernel profiles must succeed")
        result.append(job["id"])
    return result


def retry_candidate(info, payload, artifacts, run_id, sha):
    # A retry is a recovery attempt, not proof of the underlying cause.
    # Never retry an ordinary reported compile failure, ABI failure, cancel,
    # incomplete API response, or more than one job.
    if (info["id"], info["head_sha"], info["run_attempt"], info["status"], info["conclusion"]) != (
            run_id, sha, 1, "completed", "failure"):
        return None
    latest = latest_jobs(payload, run_id, sha, 1)
    if set(latest) != set(NAMES.values()) | set(OTHER):
        return None
    if any((latest[n]["status"], latest[n]["conclusion"]) != ("completed", c)
           for n, c in OTHER.items()):
        return None
    failed = [p for p, n in NAMES.items() if latest[n]["conclusion"] == "failure"]
    if len(failed) != 1:
        return None
    profile = failed[0]
    sibling = next(p for p in PROFILES if p != profile)
    job, good = latest[NAMES[profile]], latest[NAMES[sibling]]
    if (job["status"] != "completed" or
            (good["status"], good["conclusion"]) != ("completed", "success")):
        return None
    steps = job.get("steps", [])
    compile_steps = [s for s in steps if s["name"] == "编译内核"]
    if len(compile_steps) != 1:
        return None
    compile_step = compile_steps[0]
    if (compile_step["status"] != "in_progress" or compile_step.get("conclusion") is not None
            or compile_step.get("completed_at") is not None):
        return None
    number = compile_step["number"]
    before = [s for s in steps if s["number"] < number]
    after = [s for s in steps if s["number"] > number]
    if (not before or not after or
            any(s["status"] != "completed" or s["conclusion"] not in ("success", "skipped") for s in before) or
            any(s["status"] != "pending" or s.get("conclusion") is not None for s in after)):
        return None
    items = artifacts["artifacts"]
    if artifacts["total_count"] != len(items):
        raise ValueError("incomplete artifacts response")
    prefix = "K50Pro-DroidSpaces-evidence-"
    names = [a["name"] for a in items]
    if (prefix + profile in names or "K50Pro-DroidSpaces-Full-AnyKernel3" in names
            or "K50Pro-Joint-ABI-comparison" in names):
        return None
    if len([a for a in items if a["name"] == prefix + sibling
            and a["expired"] is False and a["size_in_bytes"] > 0]) != 1:
        return None
    return job["id"]


def missing_log(stderr, stdout):
    # gh api can put the Azure BlobNotFound XML body on stdout (observed on #20).
    # Require an explicit missing-log response, not arbitrary text or build output.
    if re.search(r"HTTP\s+(?:403|429|5\d\d)\b", stderr, re.I):
        return False
    if not stdout.strip():
        return bool(re.search(r"BlobNotFound|HTTP\s+404\b", stderr, re.I))
    if (len(stdout) > 4096 or not re.search(r"HTTP\s+404\b", stderr, re.I)
            or b"<!DOCTYPE" in stdout.upper() or b"<!ENTITY" in stdout.upper()):
        return False
    try:
        root = ET.fromstring(stdout)
    except (ET.ParseError, ValueError):
        return False
    return (root.tag == "Error" and len(root.findall("Code")) == 1
            and root.findtext("Code") == "BlobNotFound"
            and all(child.tag in {"Code", "Message", "RequestId", "Time"}
                    and not list(child) for child in root))


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("candidate", "kernel-ids", "missing-log"))
    p.add_argument("--run-id", type=int)
    p.add_argument("--sha")
    p.add_argument("--attempt", type=int)
    p.add_argument("--jobs")
    p.add_argument("--info")
    p.add_argument("--artifacts")
    p.add_argument("--stderr")
    p.add_argument("--stdout")
    a = p.parse_args()
    if a.mode == "missing-log":
        return 0 if missing_log(Path(a.stderr).read_text(errors="replace"),
                                Path(a.stdout).read_bytes() if Path(a.stdout).stat().st_size <= 4096 else b"x" * 4097) else 1
    if a.mode == "candidate":
        job_id = retry_candidate(read(a.info), read(a.jobs), read(a.artifacts), a.run_id, a.sha)
        if job_id is None:
            return 1
        print(job_id)
    else:
        for job_id in successful_kernel_ids(read(a.jobs), a.run_id, a.sha, a.attempt):
            print(job_id)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit("K50PRO_RETRY_POLICY_REJECTED: " + str(exc))
