#!/usr/bin/env python3
"""Rebase the fork-only GKI build onto upstream without touching shared files.

Three-way merge (last fork-only base, previous upstream, latest upstream).
Conflicts, drift, and moved patch anchors must fail closed.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

NAME_OLD = "name: 内核构建流程\n"
NAME_NEW = "name: 内核构建流程（本仓自定义隔离修复版）\n"
TIME_OLD = "    timeout-minutes: 60\n"
TIME_NEW = "    timeout-minutes: ${{ inputs.k50pro_profile != '' && 90 || 360 }}\n"
ENV_OLD = '      CCACHE_HARDLINK: "true"\n'
ENV_NEW = ENV_OLD + '      JOBS: "2"\n      MAKEFLAGS: "-j2 -l2"\n      NINJAFLAGS: "-j2"\n'
RETRY_OLD = "          timeout_minutes: 30\n          max_attempts: 3\n"
RETRY_NEW = "          timeout_minutes: ${{ inputs.k50pro_profile != '' && 55 || 120 }}\n          max_attempts: ${{ inputs.k50pro_profile != '' && 1 || 2 }}\n"
COMPILE_ANCHOR = "      - name: 编译内核\n"
SUSFS_OLD = '        run: bash "$GITHUB_WORKSPACE/scripts/susfs_fixes/apply.sh"\n'
SUSFS_NEW = '        run: bash "$GITHUB_WORKSPACE/scripts/susfs_fixes/apply.sh" && bash "$GITHUB_WORKSPACE/scripts/generic-custom/susfs-compat-overlay.sh"\n'
COMPILE_MONITOR_OLD = "              cd \"$KERNEL_ROOT\"\n\n"
COMPILE_MONITOR_NEW = "              cd \"$KERNEL_ROOT\"\n\n              # 运行期资源快照进入构建日志；Runner 异常退出前仍尽量留下 OOM/Swap 证据。\n              bash \"$GITHUB_WORKSPACE/scripts/generic-custom/monitor-lto-build.sh\" \"$LOG_DIR\" &\n              GKI_RESOURCE_MONITOR_PID=$!\n              trap 'kill \"$GKI_RESOURCE_MONITOR_PID\" 2>/dev/null || true' EXIT\n\n"
K50_COMPILE_OLD = "                BUILD_CONFIG=common/build.config.gki.aarch64 build/build.sh CC=\"/usr/bin/ccache clang\" || exit 1\n"
K50_COMPILE_NEW = "                if [[ -n \"${K50PRO_PROFILE:-}\" ]]; then\n                  unset CCACHE_HARDLINK\n                  bash \"$GITHUB_WORKSPACE/scripts/generic-custom/run-k50pro-isolated-build.sh\" \"$LOG_DIR\" \\\n                    env BUILD_CONFIG=common/build.config.gki.aarch64 build/build.sh CC=\"/usr/bin/ccache clang\" || exit 1\n                else\n                  BUILD_CONFIG=common/build.config.gki.aarch64 build/build.sh CC=\"/usr/bin/ccache clang\" || exit 1\n                fi\n"
POST_ANCHOR = "      - name: 整理编译失败日志\n"
REUSE = r'''      - name: 核对 K50 Pro 已验证的基准
        id: baseline
        if: inputs.k50pro_profile == 'baseline-layout-probe' && github.ref == 'refs/heads/dev' && github.event_name == 'workflow_dispatch'
        env:
          GH_TOKEN: ${{ github.token }}
        run: python3 scripts/generic-custom/k50_baseline.py restore

'''
COMPILE_STEP = REUSE + COMPILE_ANCHOR + "        if: steps.baseline.outputs.hit != 'true'\n"
POST_STEPS = r'''      - name: "K50 Pro DroidSpaces 真实配置与 ABI 证据"
        if: inputs.k50pro_profile != '' && steps.baseline.outputs.hit != 'true'
        shell: bash
        run: |
          set -euo pipefail
          bash "$GITHUB_WORKSPACE/scripts/generic-custom/k50pro-droidspaces-profile.sh" verify "$KERNEL_ROOT" "$DEFCONFIG"
      - name: "上传 K50 Pro DroidSpaces 构建证据"
        if: always() && inputs.k50pro_profile != ''
        uses: actions/upload-artifact@v6
        with:
          name: ${{ env.K50PRO_EVIDENCE_NAME || 'K50Pro-DroidSpaces-evidence' }}
          path: k50pro-droidspaces-evidence/
          if-no-files-found: warn
          retention-days: 14
      - name: "决定是否允许生成刷机包"
        if: inputs.k50pro_profile != ''
        shell: bash
        run: |
          set -euo pipefail
          echo "K50PRO_PROBE_ONLY=true" >> "$GITHUB_ENV"
          echo "::notice::K50 Pro 专用构建仅在联合 ABI 门禁通过后打包"

'''
EXPERIMENT_INPUT_OLD = "      # ==================== 基础配置 ====================\n"
EXPERIMENT_INPUT_NEW = "      # ==================== 基础配置 ====================\n      k50pro_profile:\n        required: false\n        type: string\n        default: \"\"\n"
PACKAGING_GUARDS = (
    ("      - name: 准备 Boot 镜像\n        run: |\n", "      - name: 准备 Boot 镜像\n        if: env.K50PRO_PROBE_ONLY != 'true'\n        run: |\n"),
    ("      - name: 创建 AnyKernel3 压缩包\n        if: inputs.artifact_upload_mode == '上传全部'\n", "      - name: 创建 AnyKernel3 压缩包\n        if: env.K50PRO_PROBE_ONLY != 'true' && (inputs.artifact_upload_mode == '上传全部')\n"),
    ("      - name: 准备 AnyKernel3 目录\n        if: inputs.artifact_upload_mode != '上传全部'\n", "      - name: 准备 AnyKernel3 目录\n        if: env.K50PRO_PROBE_ONLY != 'true' && (inputs.artifact_upload_mode != '上传全部')\n"),
    ("      - name: 构建 Boot 镜像 (Android 12)\n        if: inputs.android_version == 'android12'\n", "      - name: 构建 Boot 镜像 (Android 12)\n        if: env.K50PRO_PROBE_ONLY != 'true' && (inputs.android_version == 'android12')\n"),
    ("      - name: 构建 Boot 镜像 (Android 13+)\n        if: inputs.android_version == 'android13' || inputs.android_version == 'android14' || inputs.android_version == 'android15' || inputs.android_version == 'android16'\n", "      - name: 构建 Boot 镜像 (Android 13+)\n        if: env.K50PRO_PROBE_ONLY != 'true' && (inputs.android_version == 'android13' || inputs.android_version == 'android14' || inputs.android_version == 'android15' || inputs.android_version == 'android16')\n"),
    ("      - name: 上传 AnyKernel3 刷入包\n        if: inputs.artifact_upload_mode != '上传全部'\n", "      - name: 上传 AnyKernel3 刷入包\n        if: env.K50PRO_PROBE_ONLY != 'true' && (inputs.artifact_upload_mode != '上传全部')\n"),
    ("      - name: 上传全部构建产物\n        if: inputs.artifact_upload_mode == '上传全部'\n", "      - name: 上传全部构建产物\n        if: env.K50PRO_PROBE_ONLY != 'true' && (inputs.artifact_upload_mode == '上传全部')\n"),
)
PRIVATE_STEPS = r'''      - name: "K50 Pro DroidSpaces 专用配置"
        if: inputs.k50pro_profile != ''
        shell: bash
        env:
          K50PRO_MODE_OVERRIDE: ${{ inputs.k50pro_profile }}
          K50PRO_IDENTITY: ${{ format('{0}/{1}/{2}/{3}/{4}/{5}', inputs.android_version, inputs.kernel_version, inputs.sub_level, inputs.os_patch_level, inputs.ksu_variant, inputs.droidspaces) }}
        run: |
          set -euo pipefail
          [[ "$K50PRO_IDENTITY" == 'android12/5.10/209/2024-05/BakaSU/678' ]] || { echo "::error::K50 Pro 专用模式参数不匹配"; exit 1; }
          case "$K50PRO_MODE_OVERRIDE" in baseline-layout-probe|joint-probe) ;; *) exit 1 ;; esac
          echo "K50PRO_PROFILE=$K50PRO_MODE_OVERRIDE" >> "$GITHUB_ENV"
          echo "K50PRO_EVIDENCE_NAME=K50Pro-DroidSpaces-evidence-$K50PRO_MODE_OVERRIDE" >> "$GITHUB_ENV"
          export K50PRO_PROFILE="$K50PRO_MODE_OVERRIDE"
          bash "$GITHUB_WORKSPACE/scripts/generic-custom/k50pro-droidspaces-profile.sh" prepare "$KERNEL_ROOT" "$DEFCONFIG"

      # Private fork-only compatibility for the Android12 / 5.10 toolchain.
      - name: "修复 BBG HOST ld（仅修改 Runner 下载的构建树）"
        if: inputs.use_bbg && inputs.kernel_version == '5.10'
        shell: bash
        run: |
          set -euo pipefail
          bash "$GITHUB_WORKSPACE/scripts/generic-custom/prepare-host-linker.sh" "$KERNEL_ROOT"
      - name: "GKI LTO 资源保护（保持 FULL LTO，不修改 Kconfig）"
        shell: bash
        run: |
          set -euo pipefail
          bash "$GITHUB_WORKSPACE/scripts/generic-custom/prepare-lto-resources.sh" "${{ inputs.kernel_version }}" "${{ inputs.k50pro_profile }}"

'''


CACHE_OLD = """      - name: 配置 ccache
        run: |
          mkdir -p ~/.cache/bazel
          ccache --version
          ccache --max-size=2G
          ccache --set-config=compression=true
          echo "CCACHE_DIR=$HOME/.ccache" >> $GITHUB_ENV

      - name: 恢复 ccache 缓存
        uses: actions/cache@v5
        with:
          path: ~/.ccache
          key: ${{ inputs.android_version }}-${{ inputs.kernel_version }}-${{ inputs.sub_level }}-ccache-${{ github.sha }}
          restore-keys: |
            ${{ inputs.android_version }}-${{ inputs.kernel_version }}-${{ inputs.sub_level }}-ccache-

"""
CACHE_NEW = """      - name: 配置 ccache
        env:
          K50_CACHE_PROFILE: ${{ inputs.k50pro_profile }}
        run: |
          mkdir -p ~/.cache/bazel
          ccache --version
          export CCACHE_DIR="$HOME/.ccache"
          if [[ -z "$K50_CACHE_PROFILE" ]]; then
            ccache --max-size=2G
            ccache --set-config=compression=true
          fi
          echo "CCACHE_DIR=$CCACHE_DIR" >> $GITHUB_ENV

      - name: 恢复 ccache 缓存
        if: inputs.k50pro_profile == ''
        uses: actions/cache@v5
        with:
          path: ~/.ccache
          key: ${{ inputs.android_version }}-${{ inputs.kernel_version }}-${{ inputs.sub_level }}-ccache-${{ github.sha }}
          restore-keys: |
            ${{ inputs.android_version }}-${{ inputs.kernel_version }}-${{ inputs.sub_level }}-ccache-

      - name: 恢复 K50 Pro 分模式编译缓存
        if: inputs.k50pro_profile != ''
        id: k50_ccache
        uses: actions/cache@v5
        with:
          path: ~/.ccache
          key: k50pro-v2-${{ runner.arch }}-${{ inputs.android_version }}-${{ inputs.kernel_version }}-${{ inputs.sub_level }}-${{ inputs.os_patch_level }}-${{ inputs.k50pro_profile }}-${{ github.sha }}
          restore-keys: |
            k50pro-v2-${{ runner.arch }}-${{ inputs.android_version }}-${{ inputs.kernel_version }}-${{ inputs.sub_level }}-${{ inputs.os_patch_level }}-${{ inputs.k50pro_profile }}-

      - name: 配置 K50 Pro 编译缓存并重置本次统计
        if: inputs.k50pro_profile != ''
        run: |
          ccache --max-size=2G
          ccache --set-config=compression=true
          ccache --zero-stats

"""
CACHE_STATS = """      - name: 汇总 K50 Pro 编译缓存
        if: always() && inputs.k50pro_profile != '' && steps.compile_kernel.outcome != 'skipped'
        continue-on-error: true
        env:
          PROFILE: ${{ inputs.k50pro_profile }}
          EXACT: ${{ steps.k50_ccache.outputs.cache-hit }}
        run: |
          case "$EXACT" in
            true) source=精确命中 ;;
            false) source=同模式历史缓存 ;;
            *) source=未命中 ;;
          esac
          {
            echo "### K50 Pro · $PROFILE · $source"
            echo '~~~text'
            ccache --show-stats
            echo '~~~'
          } | tee -a "$GITHUB_STEP_SUMMARY"

"""


def git_blob_sha(text: str) -> str:
    b = text.encode("utf-8")
    return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()


def replace_one(s: str, before: str, after: str) -> str:
    if s.count(before) != 1:
        raise ValueError("patch anchor changed or duplicated: " + repr(before[:80]))
    return s.replace(before, after, 1)


def render(base: str) -> str:
    s = base
    for old, new in ((CACHE_OLD, CACHE_NEW), (NAME_OLD, NAME_NEW), (TIME_OLD, TIME_NEW),
                     (ENV_OLD, ENV_NEW), (RETRY_OLD, RETRY_NEW),
                     (COMPILE_ANCHOR, PRIVATE_STEPS + COMPILE_STEP),
                     (POST_ANCHOR, CACHE_STATS + POST_STEPS + POST_ANCHOR),
                     (COMPILE_MONITOR_OLD, COMPILE_MONITOR_NEW),
                     (K50_COMPILE_OLD, K50_COMPILE_NEW),
                     (SUSFS_OLD, SUSFS_NEW)):
        s = replace_one(s, old, new)
    for old, new in PACKAGING_GUARDS:
        s = replace_one(s, old, new)
    return replace_one(s, EXPERIMENT_INPUT_OLD, EXPERIMENT_INPUT_NEW)


def unrender(custom: str) -> str:
    s = replace_one(custom, EXPERIMENT_INPUT_NEW, EXPERIMENT_INPUT_OLD)
    for old, new in reversed(PACKAGING_GUARDS):
        s = replace_one(s, new, old)
    for old, new in ((SUSFS_NEW, SUSFS_OLD),
                     (K50_COMPILE_NEW, K50_COMPILE_OLD),
                     (COMPILE_MONITOR_NEW, COMPILE_MONITOR_OLD),
                     (CACHE_STATS + POST_STEPS + POST_ANCHOR, POST_ANCHOR),
                     (PRIVATE_STEPS + COMPILE_STEP, COMPILE_ANCHOR),
                     (RETRY_NEW, RETRY_OLD), (ENV_NEW, ENV_OLD),
                     (TIME_NEW, TIME_OLD), (NAME_NEW, NAME_OLD),
                     (CACHE_NEW, CACHE_OLD)):
        s = replace_one(s, old, new)
    return s


def validate(base: str, custom: str) -> None:
    if unrender(custom) != base or render(base) != custom:
        raise ValueError("private build is not a reversible deterministic overlay")
    for token in ("workflow_call:", "  build-kernel:", "      - name: 编译内核",
                  "retry_on: timeout", "nick-fields/retry@v4",
                  "inputs.use_bbg", "BUILD_CONFIG=common/build.config.gki.aarch64 build/build.sh",
                  "CONFIG_LTO_CLANG_THIN=y", "SUSFS", "BakaSU", "AnyKernel3"):
        if token not in custom:
            raise ValueError("required safety/build contract removed: " + token)


def three_way(local: str, old: str, new: str) -> str:
    if old == new:
        return local
    with tempfile.TemporaryDirectory() as tmp:
        paths = [Path(tmp) / n for n in ("local", "ancestor", "upstream")]
        for path, content in zip(paths, (local, old, new)):
            path.write_text(content, encoding="utf-8")
        result = subprocess.run(
            ["git", "merge-file", "-p", *(str(p) for p in paths)],
            capture_output=True, text=True, check=False)
        if result.returncode:
            raise ValueError("upstream incompatible with local changes; three-way merge "
                             "rejected: " + result.stderr[-1500:])
        if "<<<<<<<" in result.stdout or ">>>>>>>" in result.stdout:
            raise ValueError("unresolved merge marker")
        return result.stdout


def sync(state: dict, old: str, new: str, custom: str) -> tuple[dict, str, bool]:
    if (state.get("schema") != 1 or
            state.get("upstream_repository") != "zzh20188/GKI_KernelSU_SUSFS"):
        raise ValueError("untrusted upstream tracking metadata")
    if git_blob_sha(old) != state.get("upstream_blob_sha"):
        raise ValueError("prior upstream base SHA does not match metadata")
    base = unrender(custom)
    if git_blob_sha(base) != state.get("private_base_blob_sha"):
        raise ValueError("untracked changes to generated fork build; won't overwrite")
    validate(base, custom)
    if git_blob_sha(old) == git_blob_sha(new):
        return state, custom, False
    merged = three_way(base, old, new)
    updated = render(merged)
    validate(merged, updated)
    nxt = {**state, "upstream_blob_sha": git_blob_sha(new),
           "private_base_blob_sha": git_blob_sha(merged)}
    return nxt, updated, True


def main():
    ap = argparse.ArgumentParser()
    for name in ("previous-upstream", "latest-upstream", "private-build", "state",
                 "output-build", "output-state"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    state, build, changed = sync(
        json.loads(a.state.read_text(encoding="utf-8")),
        a.previous_upstream.read_text(encoding="utf-8"),
        a.latest_upstream.read_text(encoding="utf-8"),
        a.private_build.read_text(encoding="utf-8"))
    a.output_build.write_text(build, encoding="utf-8")
    a.output_state.write_text(json.dumps(state, sort_keys=True, indent=2) + "\n",
                              encoding="utf-8")
    print("UPSTREAM_CHANGED=" + str(changed).lower())
    print("UPSTREAM_BLOB_SHA=" + state["upstream_blob_sha"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        sys.exit("AUTO_SYNC_REJECTED: " + str(exc))
