#!/usr/bin/env python3
"""从原样上游 kernel-custom.yml 生成本仓 K50 Pro 隔离入口，来源不匹配则失败。"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / ".github/workflows/kernel-custom.yml"
TARGET = ROOT / ".github/workflows/kernel-custom-fork.yml"

def replace_one(source: str, old: str, new: str) -> str:
    if source.count(old) != 1:
        raise ValueError("上游自定义构建入口结构已变化，拒绝误改：" + old)
    return source.replace(old, new, 1)

def render_text(data):
    for old, new in (
        ("name: Android 内核构建-自定义", "name: Android 内核构建-自定义（本仓隔离修复版）"),
        ("    uses: ./.github/workflows/build.yml", "    uses: ./.github/workflows/build-fork-custom.yml"),
        ("    uses: ./.github/workflows/get-manager.yml", "    uses: ./.github/workflows/get-manager-fork.yml"),
    ):
        data = replace_one(data, old, new)
    if "ksu_variant: ${{ inputs.kernelsu_variant }}" not in data:
        raise ValueError("KSU 变体参数不再透传，拒绝更新本仓隔离入口")
    for old, new in [["          - \"678\"\n","          - \"678\"\n          - \"678-k50pro-full\"\n"],["Droidspaces 容器支持 (5.10~6.6: 槽位补丁, 6.12: 开/关)","DroidSpaces：678-k50pro-full 仅限 K50 Pro 5.10.209 / 2024-05 已验收组合（替代 net_prio）"],["  build-custom-kernel:\n","  build-custom-kernel:\n    if: inputs.droidspaces != '678-k50pro-full'\n"],["          OS_PATCH_LEVEL: ${{ inputs.os_patch_level }}\n","          OS_PATCH_LEVEL: ${{ inputs.os_patch_level }}\n          K50_FULL: ${{ inputs.droidspaces == '678-k50pro-full' }}\n          K50_MATCH: ${{ inputs.kernel_version == '5.10' && inputs.os_patch_level == '2024-05' && inputs.kernelsu_variant == 'BakaSU' && inputs.ksu_mode == '关闭' && inputs.use_kpm == 'disabled (关闭)' && inputs.use_zram && inputs.use_bbg && inputs.use_rekernel && inputs.use_nomount && inputs.use_networking && inputs.cve_2026_43499_patch && !inputs.droidspaces_ntsync && !inputs.supp_op && inputs.artifact_upload_mode == '仅上传 AnyKernel3.zip' && inputs.version == '' && inputs.build_time == 'Sun Dec 01 08:10:00 UTC 2024' }}\n"],["          kernel_version = os.environ[\"KERNEL_VERSION\"]\n","          if os.environ[\"K50_FULL\"] == \"true\" and os.environ[\"K50_MATCH\"] != \"true\":\n              sys.exit(\"K50 Pro 全功能仅支持已真机验收的 5.10 / 2024-05 / BakaSU 固定组合；请参考构建说明。\")\n          kernel_version = os.environ[\"KERNEL_VERSION\"]\n"],["  get-ksu-manager:\n","  build-k50pro-full:\n    if: inputs.droidspaces == '678-k50pro-full'\n    needs: resolve-version\n    uses: ./.github/workflows/k50pro-droidspaces-full.yml\n\n  get-ksu-manager:\n"]]:
        data = replace_one(data, old, new)
    return data

def render():
    return render_text(SOURCE.read_text(encoding="utf-8")).encode("utf-8")

def main():
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    opt = p.parse_args()
    data = render()
    if opt.write:
        TARGET.write_bytes(data)
        print("已更新独立 K50 Pro 入口")
    elif not TARGET.exists() or TARGET.read_bytes() != data:
        raise SystemExit("K50 Pro 私有入口与上游+独立补丁不一致")
    else:
        print("K50 Pro 入口来源验证通过")

if __name__ == "__main__":
    main()
