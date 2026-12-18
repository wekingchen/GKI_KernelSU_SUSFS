"""Reuse only verified dev baseline evidence. Never restore a kernel image."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from k50pro_retry_policy import successful_kernel_ids, latest_jobs, NAMES
from verify_fork_build_log import verify

BASE = "baseline-layout-probe"
EVIDENCE = Path("k50pro-droidspaces-evidence")
INPUTS = ("mode.txt", "source-commit.txt", "tracked-source-diff.sha256",
          "repo-manifest.xml", "before.defconfig", "requested.defconfig")
OUTPUTS = ("Module.symvers", "final.config", "controller-config.txt", "sha256.txt",
           *("layout-" + t + ".txt" for t in
             "task_group cfs_rq rq task_struct sched_entity cgroup_subsys_state css_set".split()))
WORKFLOW = ".github/workflows/kernel-custom-fork.yml"


def tree_hash(root):
    # Hash the actual post-patch trees, including untracked sources, build tools
    # and prebuilts. Ignore checkout metadata and filesystem times only.
    h = hashlib.sha256()
    def fail(error):
        raise error
    for directory, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = sorted(set(dirs) - {".git", ".repo"})
        for name in sorted(set(files + dirs) - {".git"}):
            path = Path(directory) / name
            rel = str(path.relative_to(root))
            mode = path.lstat().st_mode
            if path.is_symlink():
                value = os.readlink(path)
            elif path.is_dir():
                continue
            elif path.is_file():
                with path.open("rb") as stream:
                    if rel == "common/scripts/mkcompile_h":
                        stamp = os.environ["KBUILD_BUILD_TIMESTAMP"].encode()
                        data = stream.read().replace(b'UTS_VERSION="#1 SMP PREEMPT ' + stamp + b'"',
                                                     b'UTS_VERSION="#1 SMP PREEMPT <timestamp>"')
                        value = hashlib.sha256(data).hexdigest()
                    else:
                        value = hashlib.file_digest(stream, "sha256").hexdigest()
            else:
                raise ValueError("unexpected build input")
            h.update(json.dumps([rel, mode, value]).encode())
    return h.hexdigest()


def fingerprint(root, evidence):
    if (evidence / "mode.txt").read_text().strip() != BASE or not (root / "build/build.sh").is_file():
        raise ValueError("unsupported baseline")
    h = hashlib.sha256()
    for name in sorted(set(INPUTS) | {p.name for p in evidence.glob("*.commit")}):
        data = (evidence / name).read_bytes()
        if not data:
            raise ValueError("empty identity")
        h.update(name.encode() + hashlib.sha256(data).digest())
    h.update(subprocess.check_output(["git", "ls-tree", "-r", "HEAD", "--",
        WORKFLOW, ".github/workflows/k50pro-droidspaces-full.yml",
        ".github/workflows/build-fork-custom.yml", "scripts/generic-custom"]))
    for tool in ("ld", "pahole", "ccache", "make", "gcc"):
        h.update(Path(shutil.which(tool)).read_bytes())
    h.update(tree_hash(root).encode())
    return h.hexdigest()


def api(path):
    return subprocess.check_output(["gh", "api", "--allow-escape-sequences",
        "repos/" + os.environ["GITHUB_REPOSITORY"] + "/actions/" + path], timeout=45)


def source(run_id):
    run = json.loads(api(f"runs/{run_id}"))
    if (run["id"], run["head_branch"], run["head_repository"]["full_name"],
        run["path"], run["event"], run["conclusion"]) != (
            run_id, "dev", os.environ["GITHUB_REPOSITORY"], WORKFLOW, "workflow_dispatch", "success"):
        raise ValueError("untrusted baseline run")
    jobs = json.loads(api(f"runs/{run_id}/jobs?filter=all&per_page=100"))
    args = (jobs, run_id, run["head_sha"], run["run_attempt"])
    job_id = successful_kernel_ids(*args)[0]
    latest = latest_jobs(*args)
    if latest["build-k50pro-full / compare-joint"]["conclusion"] != "success":
        raise ValueError("no successful comparison")
    if [s["conclusion"] for s in latest[NAMES[BASE]]["steps"] if s["name"] == "编译内核"] != ["success"]:
        raise ValueError("not an original compile")
    log = api(f"jobs/{job_id}/logs").decode(errors="replace")
    verify(log)
    return log


def unpack(blob, digest, key, dest):
    if digest != "sha256:" + hashlib.sha256(blob).hexdigest():
        raise ValueError("artifact digest mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        if archive.read("baseline.key") != key.encode() or archive.read("mode.txt").strip() != BASE.encode():
            raise ValueError("baseline mismatch")
        for name in OUTPUTS:
            if not 0 < archive.getinfo(name).file_size < 16 * 1024 * 1024:
                raise ValueError("invalid evidence size")
            (dest / name).write_bytes(archive.read(name))
    if b"CONFIG_MODVERSIONS=y" not in (dest / "final.config").read_bytes().splitlines():
        raise ValueError("missing MODVERSIONS")


def restore(key, evidence):
    name = "K50Pro-verified-" + key
    artifacts = json.loads(api("artifacts?name=" + name + "&per_page=20"))["artifacts"]
    for item in artifacts:
        if item["expired"] or item["name"] != name or item["workflow_run"]["head_branch"] != "dev":
            continue
        run_id = int(item["workflow_run"]["id"])
        if run_id == int(os.environ["GITHUB_RUN_ID"]):
            continue
        source(run_id)
        blob = api(f'artifacts/{int(item["id"])}/zip')
        with tempfile.TemporaryDirectory(dir=evidence.parent) as tmp:
            stage = Path(tmp)
            unpack(blob, item["digest"], key, stage)
            for filename in OUTPUTS:
                (stage / filename).replace(evidence / filename)
        return run_id
    return None


def check_logs(base, current):
    origin = base / "baseline.origin"
    log = current.read_text(errors="replace")
    if origin.exists():
        run_id = int(origin.read_text())
        # Check both the current preparation for errors and the original build.
        log += "\n" + source(run_id)
        Path("abi-report/baseline.origin").write_text(str(run_id))
    verify(log)
    print("[K50Pro] 基准日志核验通过")


def main(command):
    if command == "check":
        check_logs(Path("baseline-evidence"), Path(sys.argv[2]))
        return
    if os.environ["GITHUB_REF"] != "refs/heads/dev" or os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch":
        return
    origin = EVIDENCE / "baseline.origin"
    origin.unlink(missing_ok=True)
    message = "未找到匹配的基准，执行完整编译"
    try:
        key = fingerprint(Path(os.environ["KERNEL_ROOT"]), EVIDENCE)
        (EVIDENCE / "baseline.key").write_text(key)
        run_id = restore(key, EVIDENCE)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        message = f"基准不可用（{type(exc).__name__}），执行完整编译"
    else:
        if run_id:
            origin.write_text(str(run_id))
            with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                print("hit=true", file=out)
            message = f"已复用 Run {run_id} 的 ABI 基准，跳过基准编译"
    print(message)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
        print(message, file=out)


if __name__ == "__main__":
    main(sys.argv[1])
