#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
D="${1:?run43 input directory}"
OUT="${2:?output directory}"
D="$(realpath "$D")"
mkdir -p "$OUT"
OUT="$(realpath "$OUT")"
AK="$D/ak3"
FEATURE="$D/feature"
REPORT="$D/report"
jq -e '.formal_oem_gate=="PASS_RUNTIME_SELECTED_EXACT_OS408" and .imports_checked==38531 and .inventory_imports_before_runtime_selection==39001 and .unresolved_kernel_imports==[] and .ambiguous_providers==[] and .crc_mismatches==[] and .failed_modules==[] and .eligible_for_persistent_kernel_payload==false' "$REPORT/runtime-selected-oem-gate.json" >/dev/null
jq -e '.status=="PASS_HOST_REPACK_EQUIVALENCE_EXACT_OS408_RUN43" and .feature_workflow_run_id==46160899301 and .feature_image_sha256=="8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5" and .repacked_sha256=="73d6c3ebd9670f338ffa4e95527073b2393b2dc7ff272306f1c47ef2db3ed8b5" and .stock_boot_sha256=="1b73c648be2797548e9dcda88046be70bd8b023590c54f3dd15c1d6ec28ee82f" and .actual_persistent_install_verified==false and .safe_to_flash==false and .lkg_promotion==false' "$REPORT/persistent-equivalence-precheck.json" >/dev/null
[[ "$(git -C "$AK" rev-parse HEAD)" == dca9dc370838d919d56c1f59ec78b27a14a72c68 ]]
[[ "$(git hash-object "$AK/tools/ak3-core.sh")" == c09ca7fe2d2b75387541bb5f4e45891a13c057c8 ]]
[[ "$(git hash-object "$AK/tools/magiskboot")" == 56207debdf74b28059672c9ae39cc51897c7ca02 ]]
[[ "$(sha256sum "$FEATURE/Image" | cut -d' ' -f1)" == "8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5" ]]
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PKG="$TMP/package"
mkdir -p "$PKG"
cp -a "$AK/META-INF" "$AK/tools" "$PKG/"
cp "$FEATURE/Image" "$PKG/Image"
cp "$ROOT/scripts/xiaomi-os4/pandora-408-run43-anykernel.sh" "$PKG/anykernel.sh"
bash -n "$PKG/anykernel.sh"
dash -n "$PKG/anykernel.sh"
cat > "$PKG/README.txt" <<'EOF'
小米17 Pro / pandora / OS4.0.8.0.XBLCNXM / Slot A
#43 已真机临时启动通过的原始全功能内核。
这是首次持久安装待测包，不是 LKG，也不代表已完成持久重启验收。
仅接受本次原厂 boot_a（完整分区 100663296 字节及精确 SHA256）。
安装器在写入前核验同一内核和实际 repack 后的完整 boot SHA。
仅修改活动 boot_a，不含其他分区镜像，不修改 init_boot/vendor_boot/dtbo/vbmeta 分区。
请确认保留原厂恢复文件；完成安装后普通重启两次并反馈。
禁止将本包当作其他 OTA/槽位或不同 boot 基线的通用包。
EOF
# Run the real installer logic with an isolated host-only stand-in for the
# block I/O functions. All unpack/repack calls still use pinned ARM magiskboot.
SMOKE="$TMP/smoke"
cp -a "$PKG" "$SMOKE"
mv "$SMOKE/tools/magiskboot" "$SMOKE/tools/magiskboot-arm"
cat > "$SMOKE/tools/magiskboot" <<'EOF'
#!/bin/sh
exec qemu-arm "$(dirname "$0")/magiskboot-arm" "$@"
EOF
cat > "$SMOKE/tools/busybox" <<'EOF'
#!/bin/sh
exec "$@"
EOF
chmod +x "$SMOKE/tools/magiskboot" "$SMOKE/tools/busybox"
cat > "$SMOKE/tools/ak3-core.sh" <<'EOF'
AKHOME="$PWD"; BIN="$AKHOME/tools"; SPLITIMG="$AKHOME/split_img"; BOOTIMG="$AKHOME/boot.img";
SLOT=_a; BLOCK=/dev/block/by-name/boot_a;
ui_print() { printf '%s\n' "$*"; }
abort() { printf 'ABORT: %s\n' "$*" >&2; exit 1; }
getprop() {
  case "$1" in
    ro.mi.os.version.incremental) echo OS4.0.8.0.XBLCNXM;;
    ro.product.device) echo pandora;;
    ro.boot.slot_suffix) echo _a;;
  esac
}
split_boot() {
  mkdir -p "$SPLITIMG" || abort "mkdir"
  cp "$SMOKE_STOCK" "$BOOTIMG" || abort "copy"
  (cd "$SPLITIMG" && magiskboot unpack -h "$BOOTIMG") || abort "unpack"
}
flash_boot() {
  cp "$AKHOME/Image" "$SPLITIMG/kernel" || abort "copy Image"
  (cd "$SPLITIMG" && PATCHVBMETAFLAG=false magiskboot repack "$BOOTIMG" "$AKHOME/boot-new.img") || abort "repack"
  touch "$AKHOME/HOST_ONLY_GUARD_PASSED"
}
EOF
# Reuse exactly the pinned implementation of patch_cmdline in the host smoke.
sed -n '/^patch_cmdline() {/,/^}/p' "$AK/tools/ak3-core.sh" >> "$SMOKE/tools/ak3-core.sh"
(
  cd "$SMOKE"
  export SMOKE_STOCK="$REPORT/magiskboot-work/stock.img"
  bash anykernel.sh
  test -f HOST_ONLY_GUARD_PASSED
  [[ "$(sha256sum boot-new.img | cut -d' ' -f1)" == "73d6c3ebd9670f338ffa4e95527073b2393b2dc7ff272306f1c47ef2db3ed8b5" ]]
)
# Negative test: wrong candidate Image must be refused before unpack/write.
rm -f "$SMOKE/HOST_ONLY_GUARD_PASSED"
printf x >> "$SMOKE/Image"
if (cd "$SMOKE" && SMOKE_STOCK="$REPORT/magiskboot-work/stock.img" bash anykernel.sh); then
  echo "::error::wrong Image accepted"; exit 1
fi
test ! -e "$SMOKE/HOST_ONLY_GUARD_PASSED"
echo "HOST_INSTALLER_SMOKE_AND_NEGATIVE_GUARD=PASS"

ZIP="$OUT/Xiaomi17Pro-pandora-OS4.0.8.0-run43-PERSISTENT-TEST-AnyKernel3.zip"
(cd "$PKG"; zip -qr9 "$ZIP" .)
unzip -t "$ZIP" >/dev/null
listing="$(unzip -Z1 "$ZIP")"
for f in Image anykernel.sh README.txt tools/ak3-core.sh META-INF/com/google/android/update-binary; do grep -Fxq "$f" <<<"$listing"; done
! grep -Eq '(^|/)(init_boot|vendor_boot|vendor_kernel_boot|dtbo|vbmeta|boot)(_[ab])?\.img$' <<<"$listing"
unzip -p "$ZIP" Image | sha256sum | grep -q "^8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5  -"
cp "$REPORT/runtime-selected-oem-gate.json" "$REPORT/persistent-equivalence-precheck.json" "$OUT/"
cp "$FEATURE/build-metadata.txt" "$FEATURE/ota-custom-abi-report.json" "$OUT/"
(cd "$OUT"; sha256sum *.zip > SHA256SUMS.txt)
echo "PERSISTENT_TEST_PACKAGE_BUILT=YES; ACTUAL_PERSISTENCE_VERIFIED=NO; LKG_PROMOTION=NO"
cat "$OUT/SHA256SUMS.txt"
