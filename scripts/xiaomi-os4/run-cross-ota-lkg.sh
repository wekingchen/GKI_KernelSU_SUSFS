#!/usr/bin/env bash
# Cross-OTA stable promotion: verify source -> locked rebuild -> archive -> PR.
set -euo pipefail
[[ "$GITHUB_REPOSITORY" == "wekingchen/GKI_KernelSU_SUSFS" ]] || exit 2
[[ "$GITHUB_REF_NAME" == "dev" && "$GITHUB_EVENT_NAME" == "workflow_dispatch" ]] || exit 2
[[ "$SOURCE_RUN_ID" =~ ^[1-9][0-9]*$ ]] || exit 2
[[ "$CONFIRM_BOOT" == true && "$CONFIRM_PERSISTENT" == true && "$CONFIRM_RUNTIME" == true ]] || {
  echo "::error::没有同时确认真机开机、持久使用和实际功能正常"; exit 2;
}
cd "$(dirname "$0")/../.."
export GH_REPO="$GITHUB_REPOSITORY"
BASE_SHA="$(git rev-parse HEAD)"
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/dev" --jq .commit.sha)" == "$BASE_SHA" ]] || exit 1
WORK="$RUNNER_TEMP/ota-lkg-$GITHUB_RUN_ID"
SRC="$WORK/source"; BASE="$WORK/baseline"; OUT="$WORK/archive"; RES="$WORK/rebuilt"
mkdir -p "$SRC" "$BASE" "$OUT" "$RES" "$WORK/stock" "$WORK/manager" "$WORK/ak3"
RUN="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$SOURCE_RUN_ID")"
jq -e '.status=="completed" and .conclusion=="success" and (.event=="workflow_dispatch" or (.event=="push" and .id==46160899301 and .head_sha=="f546cea33fe21052d68ca4f53608616c189c0468")) and
  .head_branch=="dev" and .path==".github/workflows/xiaomi-sm8850-os4-custom.yml"' <<<"$RUN" >/dev/null
SOURCE_SHA="$(jq -r .head_sha <<<"$RUN")"
[[ "$SOURCE_SHA" =~ ^[a-f0-9]{40}$ ]] || exit 1
git merge-base --is-ancestor "$SOURCE_SHA" "$BASE_SHA" || {
  echo "::error::源代码提交不属于当前受信任的 dev 历史"; exit 1;
}
PROMOTION_ROUTE_MODE="${PROMOTION_ROUTE_MODE:-ota}"
[[ "$PROMOTION_ROUTE_MODE" == "ota" || "$PROMOTION_ROUTE_MODE" == "ota-compat-persistent" || "$PROMOTION_ROUTE_MODE" == "ota-compat-custom" ]] || {
  echo "::error::unsupported OTA LKG route mode: $PROMOTION_ROUTE_MODE"; exit 1;
}
COMPAT_PERSISTENT=0
[[ "$PROMOTION_ROUTE_MODE" == "ota-compat-persistent" ]] && COMPAT_PERSISTENT=1
COMPAT_CUSTOM=0
[[ "$PROMOTION_ROUTE_MODE" == "ota-compat-custom" ]] && COMPAT_CUSTOM=1

# A previous transaction may have completed the exact kernel rebuild and
# SHA-verified draft but failed only because dev advanced before pointer commit.
# Reuse that immutable evidence ONLY after a full independent source/archive
# replay. Wrong source or altered drafts fail closed; no redundant 15m rebuild.
if [[ "$PROMOTION_ROUTE_MODE" == "ota-compat-custom" && -s .github/config/ota-lkg-current.json ]]; then
  NEXT_GEN="$(jq -er '.generation+1' .github/config/ota-lkg-current.json)"
  NEXT_TAG="pandora-os4-lkg-gen$NEXT_GEN"
  RELEASE_LIST="$(gh api "repos/$GITHUB_REPOSITORY/releases?per_page=100")"
  MATCHES="$(jq -r --arg tag "$NEXT_TAG" '[.[] | select(.tag_name==$tag)] | length' <<<"$RELEASE_LIST")"
  [[ "$MATCHES" =~ ^[0-9]+$ && "$MATCHES" -le 1 ]] || {
    echo "::error::ambiguous existing LKG draft"; exit 1;
  }
  if [[ "$MATCHES" == 1 ]]; then
    jq -e --arg tag "$NEXT_TAG"       '[.[] | select(.tag_name==$tag)] | length==1 and .[0].draft==true' \
      <<<"$RELEASE_LIST" >/dev/null || {
      echo "::error::next generation already has a non-draft Release"; exit 1;
    }
    echo "[LKG] Existing next-gen draft detected: $NEXT_TAG; independently revalidate and resume."
    export SOURCE_SHA
    bash scripts/xiaomi-os4/resume-cross-ota-lkg-draft.sh
    exit 0
  fi
fi

A="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$SOURCE_RUN_ID/artifacts?per_page=100")"
if [[ "$COMPAT_PERSISTENT" == 1 ]]; then
  ARTIFACT="$(jq -r --arg id "$SOURCE_RUN_ID" '
    [.artifacts[] | select(.expired==false) | .name |
     select(test("^pandora-OTA-COMPAT-NONFLASH-OS[0-9A-Z.]+-run-"+$id+"$"))] |
    if length==1 then .[0] else empty end' <<<"$A")"
elif [[ "$COMPAT_CUSTOM" == 1 ]]; then
  ARTIFACT="$(jq -r --arg id "$SOURCE_RUN_ID" '
    [.artifacts[] | select(.expired==false) | .name |
     select(test("^pandora-OTA-COMPAT-CUSTOM-OS4\\.0\\.(6|8)\\.0\\.XBLCNXM-run-"+$id+"$"))] |
    if length==1 then .[0] else empty end' <<<"$A")"
else
  ARTIFACT="$(jq -r --arg id "$SOURCE_RUN_ID" '
    [.artifacts[] | select(.expired==false) | .name |
     select(test("^pandora-OTA-CUSTOM-OS[0-9A-Z.]+-run-"+$id+"$"))] |
    if length==1 then .[0] else empty end' <<<"$A")"
fi
[[ -n "$ARTIFACT" ]] || { echo "::error::缺少唯一、未过期的新 OTA 自定义包"; exit 1; }
gh run download "$SOURCE_RUN_ID" --name "$ARTIFACT" --dir "$SRC"

if [[ "$COMPAT_PERSISTENT" == 1 ]]; then
  BUILD="OS4.0.6.0.XBLCNXM"
  EXPECT_RUNTIME="PASS_RUNTIME_SELECTED_EXACT_OS406"
  EXPECT_REPACK="PASS_PERSISTENT_BOOT_EQUIVALENCE_EXACT_OS406_RUN37"
  if [[ "$SOURCE_RUN_ID" == 46160899301 ]]; then
    BUILD="OS4.0.8.0.XBLCNXM"
    EXPECT_RUNTIME="PASS_RUNTIME_SELECTED_EXACT_OS408"
    EXPECT_REPACK="PASS_PERSISTENT_BOOT_EQUIVALENCE_EXACT_OS408_RUN43"
    jq -e '[.artifacts[] | select(.id==15270710215 and .expired==false and .digest=="sha256:7f2a576780005d34145149bb184c652d0f6aeb2cde6f17c32bb4dceb0104b333")] | length==1' <<<"$A" >/dev/null
    (cd "$SRC"; sha256sum -c SHA256SUMS.txt)
  fi
  EVIDENCE=".github/config/ota-verified/$BUILD"
  PERSIST="$EVIDENCE/persistent-candidate.json"
  RUNTIME="$EVIDENCE/runtime-selected-oem-gate.json"
  PERSIST_BOOT="$EVIDENCE/persistent-boot-equivalence.json"
  jq -e --argjson run "$SOURCE_RUN_ID" '
    .status=="PASS_TWO_TRUE_DEVICE_PERSISTENT_REBOOTS_LKG_READY" and
    .feature_workflow_run_id==$run and
    .actual_persistent_install_verified==true and .lkg_promotion==true
  ' "$PERSIST" >/dev/null
  jq -e --argjson run "$SOURCE_RUN_ID" --arg expected "$EXPECT_RUNTIME" '
    .status==$expected and
    .feature_workflow_run_id==$run and
    .unresolved_kernel_imports==0 and .ambiguous_providers==0 and
    .crc_mismatches==0 and .failed_modules==0 and
    .actual_persistent_install_verified==true and .lkg_promotion==true
  ' "$RUNTIME" >/dev/null
  jq -e --argjson run "$SOURCE_RUN_ID" --arg expected "$EXPECT_REPACK" '
    .status==$expected and
    .feature_workflow_run_id==$run and
    .actual_persistent_install_verified==true and .lkg_promotion==true
  ' "$PERSIST_BOOT" >/dev/null
  cp "$PERSIST" "$SRC/persistent-candidate.json"
  cp "$RUNTIME" "$SRC/runtime-selected-oem-gate.json"
  cp "$PERSIST_BOOT" "$SRC/persistent-boot-equivalence.json"

  PKG_RUN="$(jq -r .package_run_id "$PERSIST")"
  PKG_ARTIFACT="$(jq -r .package_artifact_name "$PERSIST")"
  PKG_NAME="$(jq -r .package_name "$PERSIST")"
  if [[ "$BUILD" == "OS4.0.8.0.XBLCNXM" ]]; then
    gh api "repos/$GITHUB_REPOSITORY/actions/runs/$PKG_RUN/artifacts?per_page=100" | jq -e '[.artifacts[] | select(.id==15297105301 and .name=="pandora-408-run43-PERSISTENT-TEST-AnyKernel3" and .expired==false and .digest=="sha256:2351bed6f4808a374fc43c110cc83d56e3c2c86b5808893d86087833125b8980")] | length==1' >/dev/null
  fi
  mkdir -p "$WORK/persistent-package"
  gh run download "$PKG_RUN" --name "$PKG_ARTIFACT" --dir "$WORK/persistent-package"
  ORIG_AK3="$(find "$WORK/persistent-package" -type f -name "$PKG_NAME" -print -quit)"
  [[ -s "$ORIG_AK3" ]] || { echo "::error::persistent AnyKernel3 missing"; exit 1; }
  [[ "$(sha256sum "$ORIG_AK3" | cut -d' ' -f1)" == "$(jq -r .package_sha256 "$PERSIST")" ]] || {
    echo "::error::persistent AnyKernel3 hash mismatch"; exit 1;
  }
  cp "$ORIG_AK3" "$SRC/$PKG_NAME"

  python3 - "$SRC/build-metadata.txt" "$SRC/locked-upstreams.env" <<'PY'
import re, sys
from pathlib import Path
src={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if "=" in line:
        k,v=line.split("=",1); src[k]=v
components=("BAKASU","SUSFS","NOMOUNT","DROIDSPACES","NTSYNC","BBG","REKERNEL")
fallback={
 "NTSYNC":("NTSYNC_COMMIT","OS3_PARITY_NTSYNC_COMMIT"),
 "BBG":("BBG_COMMIT","OS3_PARITY_BBG_COMMIT"),
 "REKERNEL":("REKERNEL_COMMIT","OS3_PARITY_REKERNEL_COMMIT"),
}
out=[]
for c in components:
    kind=src.get(c+"_REF_KIND","")
    ref=src.get(c+"_REF","")
    keys=fallback.get(c,(c+"_COMMIT",))
    commit=next((src.get(k,"") for k in keys if src.get(k)), "")
    if kind not in ("branch","tag") or not re.fullmatch(r"[A-Za-z0-9._/+-]+",ref):
        raise SystemExit("invalid ref for "+c)
    if not re.fullmatch(r"[a-f0-9]{40}",commit):
        raise SystemExit("invalid commit for "+c)
    out += [f"RESOLVED_{c}_KIND={kind}",f"RESOLVED_{c}_REF={ref}",
            f"RESOLVED_{c}_COMMIT={commit}"]
Path(sys.argv[2]).write_text("\n".join(out)+"\n")
PY
  python3 scripts/xiaomi-os4/describe-image-reproducibility.py "$SRC/Image" \
    --output-env "$SRC/image-reproducibility.env"
  python3 scripts/xiaomi-os4/cross-ota-lkg.py capture --artifact-dir "$SRC" \
    --run-id "$SOURCE_RUN_ID" --head-sha "$SOURCE_SHA"
fi

if [[ "$COMPAT_CUSTOM" == 1 ]]; then
  # Capture #39's own Image, ZIP and immutable source manifest. Gen6 proof is
  # retained separately; it is never relabeled as proof for the custom Image.
  cp .github/config/ota-lkg-current.json "$SRC/compat-custom-previous-lkg.json"
  python3 scripts/xiaomi-os4/cross-ota-lkg.py capture --artifact-dir "$SRC" \
    --run-id "$SOURCE_RUN_ID" --head-sha "$SOURCE_SHA"
fi

python3 scripts/xiaomi-os4/cross-ota-lkg.py verify --artifact-dir "$SRC" \
  --run-id "$SOURCE_RUN_ID" --head-sha "$SOURCE_SHA"
[[ -s "$SRC/image-reproducibility.env" ]] || { echo "::error::未知 Image 随机区域，禁止晋升"; exit 1; }
BUILD="$(jq -r .stock_build "$SRC/ota-custom-source.json")"
[[ "$(jq -r .build .github/config/ota-development-current.json)" == "$BUILD" ]] || exit 1
if [[ "$COMPAT_PERSISTENT" == 1 || "$COMPAT_CUSTOM" == 1 ]]; then
  BASELINE_RECORD=".github/config/ota-verified/$BUILD/compatibility-verification.json"
  FIXTURE=".github/config/ota-verified/$BUILD/compatibility-fixture.json"
else
  BASELINE_RECORD=".github/config/ota-verified/$BUILD/verification.json"
  FIXTURE=".github/config/ota-verified/$BUILD/fixture.json"
fi
cmp -s "$SRC/verified-baseline.json" "$BASELINE_RECORD"
cmp -s "$SRC/fixture.json" "$FIXTURE"
STOCK="$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/pandora-os4-stock-input")"
ASSET="$(jq -r '[.assets[]|select(.name|endswith("xm.zip"))]|
 if length==1 then .[0].id else empty end' <<<"$STOCK")"
[[ "$ASSET" == "$(jq -r .stock_release_asset_id "$SRC/ota-custom-source.json")" ]] || exit 1
gh release download pandora-os4-stock-input --pattern '*xm.zip' --dir "$WORK/stock"
ZIP="$(find "$WORK/stock" -maxdepth 1 -name '*xm.zip' -type f -print -quit)"
[[ -s "$ZIP" ]] || exit 1
python3 scripts/xiaomi-os4/inspect-ota-stock-input.py --zip "$ZIP" \
  --stock-config .github/config/pandora-os4-stock-input.env \
  --github-asset-id "$ASSET" --output "$WORK/stock.json"
[[ "$(jq -r .ota_source_id "$WORK/stock.json")" == \
  "$(jq -r .stock_input_sha256 "$SRC/ota-custom-source.json")" ]] || exit 1
gh release download "pandora-os4-ota-candidate-$BUILD" --dir "$BASE"
(cd "$BASE" && sha256sum -c RELEASE-SHA256SUMS.txt)
python3 scripts/xiaomi-os4/ota-development-pointer.py prepare --stock-report "$WORK/stock.json" \
  --candidate-dir "$BASE" --output "$WORK/gki.env"
python3 scripts/xiaomi-os4/export-ota-lkg-rebuild-env.py --manifest "$SRC/ota-custom-source.json" \
  --output "$WORK/features.env"
set -a
source "$WORK/gki.env"
source "$WORK/features.env"
set +a
export XIAOMI_OS4_VERIFIED_OTA_ENV="$WORK/gki.env"
# The rebuild must use the actual source-tree revision which generated the
# user's original image, not today's potentially changed build scripts.
git worktree add --detach "$WORK/pinned-source" "$SOURCE_SHA"
[[ "$(git -C "$WORK/pinned-source" rev-parse HEAD)" == "$SOURCE_SHA" ]] || exit 1
bash "$WORK/pinned-source/scripts/xiaomi-os4/build-r62-features.sh"
BUILT="$RUNNER_TEMP/xiaomi-os4-integrated/results"
for f in Image Module.symvers final.config build-metadata.txt; do
  [[ -s "$BUILT/$f" ]] || exit 1
  cp "$BUILT/$f" "$RES/$f"
done
python3 scripts/xiaomi-os4/check-ota-feature-abi.py --baseline-symvers "$BASE/Module.symvers" \
  --feature-symvers "$RES/Module.symvers" \
  --baseline-record "$BASELINE_RECORD" \
  --feature-metadata "$RES/build-metadata.txt" --report "$RES/ota-custom-abi-report.json"
python3 scripts/xiaomi-os4/describe-image-reproducibility.py "$RES/Image" \
  --output-env "$RES/image-reproducibility.env"
python3 scripts/xiaomi-os4/cross-ota-lkg.py compare --source-dir "$SRC" --rebuild-dir "$RES" \
  --run-id "$SOURCE_RUN_ID" --head-sha "$SOURCE_SHA" \
  --output "$RES/reproduction-report.json"
REL="$(jq -r .kernel_release "$SRC/ota-custom-source.json")"
REPACK_ARGS=(
  "$FIXTURE" "$RES/Image" "$RES/REBUILT-boot.img"
  --expected-image-sha256 "$(sha256sum "$RES/Image" | cut -d' ' -f1)"
  --expected-release "$REL" --expected-build "$BUILD"
)
[[ "$COMPAT_PERSISTENT" == 1 || "$COMPAT_CUSTOM" == 1 ]] && REPACK_ARGS+=(--fastboot-boot-only-allow-growth)
python3 scripts/xiaomi-os4/repack-fastboot-boot-v4-from-fixture.py "${REPACK_ARGS[@]}"

if [[ "$COMPAT_PERSISTENT" == 1 && "$BUILD" == "OS4.0.6.0.XBLCNXM" ]]; then
  PANDORA_RUN37_CI_REBUILT=1 \
  PANDORA_RUN37_CI_IMAGE_SHA256="$(sha256sum "$RES/Image" | cut -d' ' -f1)" \
    bash scripts/xiaomi-os4/package-pandora-406-run37-anykernel3.sh "$RES/Image" "$WORK/ak3"
  REBUILT_AK3="$(find "$WORK/ak3" -maxdepth 1 -name '*-REBUILT-CI-ONLY-AnyKernel3.zip' -type f -print -quit)"
else
  AK3_MODE="ota-custom"
  [[ "$COMPAT_CUSTOM" == 1 || "$COMPAT_PERSISTENT" == 1 ]] && AK3_MODE="ota-compat-custom"
  XIAOMI_AK3_MODE="$AK3_MODE" XIAOMI_AK3_BUILD="$BUILD" XIAOMI_AK3_RELEASE="$REL" \
  XIAOMI_AK3_OTA_BASELINE_RECORD="$BASELINE_RECORD" \
  XIAOMI_AK3_OTA_FIXTURE="$FIXTURE" \
  XIAOMI_AK3_OTA_ABI_REPORT="$RES/ota-custom-abi-report.json" \
  XIAOMI_AK3_OTA_METADATA="$RES/build-metadata.txt" \
    bash scripts/xiaomi-os4/package-validated-anykernel3.sh "$RES/Image" "$WORK/ak3"
  REBUILT_AK3="$(find "$WORK/ak3" -maxdepth 1 -name '*-UNVERIFIED-AnyKernel3.zip' -type f -print -quit)"
fi
[[ -s "$REBUILT_AK3" ]] || exit 1
[[ "$(unzip -p "$REBUILT_AK3" Image | sha256sum | cut -d' ' -f1)" == \
   "$(sha256sum "$RES/Image" | cut -d' ' -f1)" ]] || exit 1
MODE="$(jq -r .selections.ROOT_MODE "$SRC/ota-custom-source.json")"
if [[ "$MODE" != none ]]; then
  gh run download "$SOURCE_RUN_ID" --name "BakaSU-Manager-pandora-OS4-run-$SOURCE_RUN_ID" --dir "$WORK/manager"
  [[ -s "$WORK/manager/manager-metadata.txt" ]] || exit 1
  (cd "$WORK/manager" && sha256sum -c MANAGER-SHA256SUMS.txt)
  [[ "$(sed -n 's/^MANAGER_HEAD_SHA=//p' "$WORK/manager/manager-metadata.txt")" == \
   "$(jq -r .upstream_commits.BAKASU "$SRC/ota-custom-source.json")" ]] || exit 1
fi
POINTER="$WORK/promotion.json"
python3 scripts/xiaomi-os4/cross-ota-lkg.py promote --source-dir "$SRC" \
  --rebuild-report "$RES/reproduction-report.json" \
  --current .github/config/ota-lkg-current.json \
  --legacy-current .github/config/pandora-os4-full-parity-lkg.env --run-id "$SOURCE_RUN_ID" \
  --head-sha "$SOURCE_SHA" --promotion-run-id "$GITHUB_RUN_ID" \
  --note "$PROMOTION_NOTE" --output "$POINTER"
GEN="$(jq -r .generation "$POINTER")"
TAG="pandora-os4-lkg-gen$GEN"
[[ "$TAG" == "$(jq -r .archive_tag "$POINTER")" ]] || exit 1
ORIG_BOOT="$(jq -r .boot_name "$SRC/ota-custom-source.json")"
ORIG_ZIP="$(jq -r .anykernel_name "$SRC/ota-custom-source.json")"
cp "$SRC/$ORIG_BOOT" "$OUT/$BUILD-Gen$GEN-ORIGINAL-USER-ATTESTED-boot.img"
cp "$SRC/$ORIG_ZIP" "$OUT/$BUILD-Gen$GEN-ORIGINAL-USER-ATTESTED-AnyKernel3.zip"
cp "$RES/REBUILT-boot.img" "$OUT/$BUILD-Gen$GEN-REBUILT-CI-ONLY-boot.img"
cp "$REBUILT_AK3" "$OUT/$BUILD-Gen$GEN-REBUILT-CI-ONLY-AnyKernel3.zip"
cp "$POINTER" "$OUT/ota-lkg-promotion-record.json"
tar -I 'zstd -T2 -6' -cf "$OUT/$BUILD-Gen$GEN-original-evidence.tar.zst" -C "$SRC" .
tar -I 'zstd -T2 -6' -cf "$OUT/$BUILD-Gen$GEN-rebuilt-evidence.tar.zst" -C "$RES" .
if [[ "$MODE" != none ]]; then
  tar -I 'zstd -T2 -6' -cf "$OUT/$BUILD-Gen$GEN-manager-evidence.tar.zst" -C "$WORK/manager" .
fi
cat > "$OUT/README-RECOVERY.md" <<EOF
Device pandora / HyperOS $BUILD / Gen $GEN / kernel $REL
Original Run: $SOURCE_RUN_ID ; Promotion Run: $GITHUB_RUN_ID
ORIGINAL files were user-attested booted and persistently stable.
REBUILT-CI-ONLY are normalized Image / exact config and ABI verified,
but HAVE NOT been independently run on a real device.
Never install on another OTA. Keep your same-version known-good boot.
EOF
(cd "$OUT" && find . -maxdepth 1 -type f ! -name "SHA256SUMS-$TAG.txt" -printf '%f\0' \
 | LC_ALL=C sort -z | xargs -0 sha256sum > "SHA256SUMS-$TAG.txt")
python3 scripts/xiaomi-os4/verify-ota-lkg-release.py --dir "$OUT" --tag "$TAG"
cat > "$WORK/notes.md" <<EOF
SOURCE_RUN_ID=$SOURCE_RUN_ID
PROMOTION_RUN_ID=$GITHUB_RUN_ID
STOCK_BUILD=$BUILD
USER_ATTESTED_ORIGINAL_AND_CI_REPRODUCED=YES
A Release published before the new current LKG pointer; no old Gen3 changes.
EOF
if gh release view "$TAG" >/dev/null 2>&1; then
  CHECK="$(gh release view "$TAG" --json isDraft,body)"
  jq -e --arg s "SOURCE_RUN_ID=$SOURCE_RUN_ID" --arg p "PROMOTION_RUN_ID=$GITHUB_RUN_ID" \
   '.isDraft==true and (.body|contains($s)) and (.body|contains($p))' <<<"$CHECK" >/dev/null
else
  gh release create "$TAG" --target "$BASE_SHA" --draft --latest=false \
   --title "pandora $BUILD Gen $GEN user-attested LKG" --notes-file "$WORK/notes.md"
fi
for file in "$OUT"/*; do
  name="$(basename "$file")"
  if ! gh release view "$TAG" --json assets --jq '.assets[].name' | grep -Fxq "$name"; then
    gh release upload "$TAG" "$file"
  fi
done
mkdir -p "$WORK/check-release"
gh release download "$TAG" --dir "$WORK/check-release"
cmp -s "$OUT/SHA256SUMS-$TAG.txt" "$WORK/check-release/SHA256SUMS-$TAG.txt"
python3 scripts/xiaomi-os4/verify-ota-lkg-release.py --dir "$WORK/check-release" --tag "$TAG"
# Keep the independently SHA-verified Release as a draft until the PR is
# actually merged. A failed PR must never leave a public "stable" release.
# If the final publish fails after merge, a separate verified repair step
# can publish this already-complete draft without rebuilding / re-promoting.
# Pointer moves only after successful independent Release verification.
# A long independent rebuild may overlap an unrelated OTA companion/docs PR.
# Only the narrowly enumerated benign paths may advance dev; kernel, LKG,
# stock input, build and promotion policies remain fail closed.
LIVE_DEV="$(gh api "repos/$GITHUB_REPOSITORY/branches/dev" --jq .commit.sha)"
if [[ "$LIVE_DEV" != "$BASE_SHA" ]]; then
  [[ "$LIVE_DEV" =~ ^[a-f0-9]{40}$ ]] || exit 1
  git fetch --no-tags --quiet origin dev
  [[ "$(git rev-parse FETCH_HEAD)" == "$LIVE_DEV" ]] || {
    echo "::error::dev moved during fetch; keep verified draft, pointer untouched"; exit 1;
  }
  git merge-base --is-ancestor "$BASE_SHA" "$LIVE_DEV" || {
    echo "::error::dev changed non-fast-forward; keep verified draft, pointer untouched"; exit 1;
  }
  git diff --name-only --no-renames "$BASE_SHA" "$LIVE_DEV" > "$WORK/dev-advance-paths.txt"
  python3 scripts/xiaomi-os4/check-lkg-dev-advance.py \
    --paths-file "$WORK/dev-advance-paths.txt" || {
    echo "::error::dev changed in security-relevant files; keep verified draft, pointer untouched"; exit 1;
  }
  cmp -s .github/config/ota-lkg-current.json \
    <(git show "$LIVE_DEV:.github/config/ota-lkg-current.json") || {
    echo "::error::LKG pointer changed concurrently; keep verified draft, pointer untouched"; exit 1;
  }
  git switch --detach --quiet "$LIVE_DEV"
  BASE_SHA="$LIVE_DEV"
  echo "LKG_DEV_BENIGN_ADVANCE=PASS ref=$BASE_SHA"
fi
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/dev" --jq .commit.sha)" == "$BASE_SHA" ]] || {
 echo "::error::dev changed again before LKG PR; verified draft preserved"; exit 1;
}
CURRENT=".github/config/ota-lkg-current.json"
HISTORY=""
if [[ -f "$CURRENT" ]]; then
  OLD="$(jq -r .generation "$CURRENT")"
  HISTORY=".github/config/ota-lkg-history/gen$OLD.json"
  [[ ! -e "$HISTORY" ]] || exit 1
  mkdir -p "$(dirname "$HISTORY")"
  cp "$CURRENT" "$HISTORY"
fi
cp "$POINTER" "$CURRENT"
BRANCH="ota/lkg-gen$GEN-run$GITHUB_RUN_ID"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git switch -c "$BRANCH"
git add "$CURRENT"
COUNT=1
if [[ -n "$HISTORY" ]]; then git add "$HISTORY"; COUNT=2; fi
[[ "$(git diff --cached --name-only | wc -l)" -eq "$COUNT" ]] || exit 1
git diff --cached --name-only | grep -Fxq "$CURRENT"
if [[ -n "$HISTORY" ]]; then git diff --cached --name-only | grep -Fxq "$HISTORY"; fi
git commit -m "xiaomi(os4): promote cross-OTA LKG Gen $GEN / $BUILD"
bash scripts/xiaomi-os4/check-upstream-isolation.sh "$BASE_SHA" --committed
git push origin "$BRANCH"
HEAD_SHA="$(git rev-parse HEAD)"
URL="$(gh pr create --base dev --head "$BRANCH" \
 --title "xiaomi(os4): cross-OTA Gen $GEN $BUILD" \
 --body "Source Run $SOURCE_RUN_ID user-attested stable; reproducibility passed; Release $TAG independently downloaded and SHA checked. Historical Gen3 unchanged.")"
NUM="$(basename "$URL")"
PR="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$NUM")"
jq -e --arg h "$HEAD_SHA" --arg b "$BRANCH" \
 '.state=="open" and .draft==false and .base.ref=="dev" and .head.ref==$b and .head.sha==$h' <<<"$PR" >/dev/null
FILES="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$NUM/files?per_page=100" --jq '.[].filename')"
[[ "$(wc -l <<<"$FILES")" -eq "$COUNT" ]] || exit 1
grep -Fxq "$CURRENT" <<<"$FILES"
if [[ -n "$HISTORY" ]]; then grep -Fxq "$HISTORY" <<<"$FILES"; fi
bash scripts/xiaomi-os4/await-pr-isolation.sh "$BRANCH" "$HEAD_SHA"
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/dev" --jq .commit.sha)" == "$BASE_SHA" ]] || exit 1
for i in {1..12}; do
  MERGEABLE="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$NUM" --jq .mergeable)"
  [[ "$MERGEABLE" != null ]] && break
  sleep 3
done
[[ "$MERGEABLE" == true ]] || exit 1
gh api -X PUT "repos/$GITHUB_REPOSITORY/pulls/$NUM/merge" \
 -f merge_method=squash -f sha="$HEAD_SHA" -f commit_title="xiaomi(os4): LKG Gen $GEN $BUILD" \
 | jq -e '.merged==true and (.sha|length)==40' >/dev/null
gh api -X DELETE "repos/$GITHUB_REPOSITORY/git/refs/heads/$BRANCH" >/dev/null || true
# Reject switched/mismatched pointer; the submitted generation must match.
LIVE="$(gh api "repos/$GITHUB_REPOSITORY/contents/.github/config/ota-lkg-current.json?ref=dev" --jq .content | base64 -d)"
jq -e --argjson run "$GITHUB_RUN_ID" --argjson gen "$GEN" --arg tag "$TAG"   '.promotion_run_id == $run and .generation == $gen and .archive_tag == $tag' <<<"$LIVE" >/dev/null
gh release edit "$TAG" --draft=false --latest=false
[[ "$(gh release view "$TAG" --json isDraft --jq .isDraft)" == false ]] || {
  echo "::error::LKG pointer已提交但Release仍是草稿；可用经过身份与SHA验证的归档修复入口恢复"; exit 1;
}
echo "CROSS_OTA_LKG=PASS generation=$GEN build=$BUILD release=$TAG"
echo "Cross OTA LKG Gen $GEN: source attested; strict CI rebuild and Release verified; $URL" >> "$GITHUB_STEP_SUMMARY"
