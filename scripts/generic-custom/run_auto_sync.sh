#!/usr/bin/env bash
# Unattended fork-only upstream sync. No shared upstream path may be changed.
# Do not publish a generated build until a complete K50 Pro 5.10 smoke run
# succeeds with the original Run 41239924766 choices plus the r2 profile validated in Run 46364860303.
set -euo pipefail

[[ "$GITHUB_REPOSITORY" == "wekingchen/GKI_KernelSU_SUSFS" ]] || exit 1
[[ "$GITHUB_REF" == "refs/heads/dev" ]] || exit 1

ROUTE=".github/config/generic-custom-route.json"
if [[ "$(jq -r '.mode' "$ROUTE")" != fork ]]; then
  echo "::error::K50 Pro 仅允许隔离修复版自动同步；拒绝自动晋升或停用本仓补丁。"
  exit 1
fi
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
BASE_SHA="$(git rev-parse HEAD)"
WORK="$(mktemp -d)"
BRANCH=""
STAGED_SHA=""
RUN_ID=""
DISPATCHED=false
EXPECTED_ATTEMPT=1

cleanup() {
  if [[ -n "$BRANCH" && -n "$STAGED_SHA" ]]; then
    # Preserve a candidate if dispatch or rerun is unconfirmed or still active.
    if [[ "$DISPATCHED" == true ]]; then
      if [[ -z "$RUN_ID" ]] || ! gh api "repos/$GITHUB_REPOSITORY/actions/runs/$RUN_ID" 2>/dev/null | \
          jq -e --arg sha "$STAGED_SHA" --arg b "$BRANCH" --argjson attempt "$EXPECTED_ATTEMPT" \
            '.head_sha==$sha and .head_branch==$b and .run_attempt==$attempt and .status=="completed"' >/dev/null; then
        echo "::warning::候选构建尚未确认结束，保留分支 $BRANCH 供恢复或人工检查"
        rm -rf "$WORK"
        return
      fi
    fi
    CURR="$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/$BRANCH" --jq .object.sha 2>/dev/null || true)"
    if [[ "$CURR" == "$STAGED_SHA" ]]; then
      gh api -X DELETE "repos/$GITHUB_REPOSITORY/git/refs/heads/$BRANCH" >/dev/null || true
    fi
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

STATE=".github/config/generic-custom-upstream-sync.json"
FORK=".github/workflows/build-fork-custom.yml"
jq -e '.schema==1 and .upstream_repository=="zzh20188/GKI_KernelSU_SUSFS" and
       .upstream_ref=="dev" and (.upstream_blob_sha|test("^[a-f0-9]{40}$")) and
       (.private_base_blob_sha|test("^[a-f0-9]{40}$"))' "$STATE" >/dev/null
PREVIOUS="$(jq -r .upstream_blob_sha "$STATE")"
gh api "repos/zzh20188/GKI_KernelSU_SUSFS/git/blobs/$PREVIOUS" \
  --jq '.content' | base64 -d > "$WORK/previous.yml"
[[ -s "$WORK/previous.yml" ]] || exit 1
git fetch -q --depth 1 --no-tags \
  https://github.com/zzh20188/GKI_KernelSU_SUSFS.git refs/heads/dev
SOURCE_COMMIT="$(git rev-parse FETCH_HEAD)"
NEW_BLOB="$(git rev-parse 'FETCH_HEAD:.github/workflows/build.yml')"
git show 'FETCH_HEAD:.github/workflows/build.yml' > "$WORK/latest.yml"
echo "Tracked upstream $PREVIOUS; latest upstream $NEW_BLOB"

python3 scripts/generic-custom/sync_fork_build.py \
  --previous-upstream "$WORK/previous.yml" \
  --latest-upstream "$WORK/latest.yml" \
  --private-build "$FORK" --state "$STATE" \
  --output-build "$WORK/generated.yml" \
  --output-state "$WORK/state.json" | tee "$WORK/sync-status.txt"
source "$WORK/sync-status.txt"
[[ "$UPSTREAM_BLOB_SHA" == "$NEW_BLOB" ]] || exit 1
# The upstream mirror is maintained separately. Validate its actual shared inputs
# even if build.yml did not change. A missing snapshot requires one real build.
python3 scripts/generic-custom/upstream_build_inputs.py prepare \
  --upstream "$SOURCE_COMMIT" --mirror "$BASE_SHA" --state "$WORK/state.json" \
  | tee "$WORK/inputs-status.txt"
source "$WORK/inputs-status.txt"
[[ "$INPUTS_SHA256" =~ ^[a-f0-9]{64}$ ]] || exit 1
if [[ "$UPSTREAM_CHANGED" == false && "$INPUTS_CHANGED" == false ]]; then
  echo "上游工作流及共享构建依赖没有变化，不重复构建，也不更改 dev。" >> "$GITHUB_STEP_SUMMARY"
  exit 0
fi
echo "本次共享构建依赖 SHA256: $INPUTS_SHA256" >> "$GITHUB_STEP_SUMMARY"

cp "$WORK/generated.yml" "$FORK"
cp "$WORK/state.json" "$STATE"
ruby -ryaml -e 'ARGV.each { |p| YAML.parse_file(p) }' \
  "$FORK" ".github/workflows/kernel-custom-fork.yml"
bash -n scripts/generic-custom/prepare-host-linker.sh
command -v lz4 >/dev/null || { sudo apt-get update && sudo apt-get install -y lz4; }
python3 -m unittest discover -s scripts/generic-custom -p 'test_*.py' -v
[[ -z "$(git status --porcelain -- .github/workflows/build.yml .github/workflows/kernel-custom.yml)" ]] || exit 1
CHANGES="$(git diff --name-only)"
# Shared-input-only updates must modify the tracking state but not the build copy.
EXPECTED="$STATE"
if [[ "$UPSTREAM_CHANGED" == true ]]; then
  EXPECTED="$(printf '%s\n' "$FORK" "$STATE" | LC_ALL=C sort)"
fi
[[ "$(printf '%s\n' "$CHANGES" | LC_ALL=C sort)" == "$EXPECTED" ]] || {
  echo "::error::同步只能修改私有隔离副本（如有变更）及其状态文件"; exit 1;
}

git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
BRANCH="auto/k50pro-build-upstream-$GITHUB_RUN_ID"
git switch -c "$BRANCH"
git add "$FORK" "$STATE"
git commit -m "chore(generic): validate upstream build inputs $INPUTS_SHA256"
STAGED_SHA="$(git rev-parse HEAD)"
git push origin "$BRANCH"

# Baseline choices from 41239924766, full profile from real-device r2 46364860303.
DISPATCHED=true
gh workflow run kernel-custom-fork.yml --repo "$GITHUB_REPOSITORY" --ref "$BRANCH" \
  -f kernel_version="5.10" \
  -f os_patch_level="2024-05" \
  -f kernelsu_variant="BakaSU" \
  -f ksu_mode="关闭" \
  -f use_kpm="disabled (关闭)" \
  -f use_zram="true" \
  -f use_bbg="true" \
  -f use_rekernel="true" \
  -f use_nomount="true" \
  -f use_networking="true" \
  -f cve_2026_43499_patch="true" \
  -f droidspaces="678-k50pro-full" \
  -f droidspaces_ntsync="false" \
  -f supp_op="false" \
  -f artifact_upload_mode="仅上传 AnyKernel3.zip"

RUN_ID=""
for attempt in $(seq 1 30); do
  RUN_ID="$(gh run list --repo "$GITHUB_REPOSITORY" \
    --workflow kernel-custom-fork.yml --branch "$BRANCH" \
    --event workflow_dispatch --limit 10 \
    --json databaseId,headSha \
    --jq ".[] | select(.headSha==\"$STAGED_SHA\") | .databaseId" | head -n 1)"
  [[ "$RUN_ID" =~ ^[1-9][0-9]*$ ]] && break
  sleep 6
done
[[ "$RUN_ID" =~ ^[1-9][0-9]*$ ]] || {
  echo "::error::候选完整内核构建 Run 未创建，禁止更新 dev"; exit 1;
}
echo "测试候选: https://github.com/$GITHUB_REPOSITORY/actions/runs/$RUN_ID" >> "$GITHUB_STEP_SUMMARY"

POLICY="scripts/generic-custom/k50pro_retry_policy.py"
RUN_API="repos/$GITHUB_REPOSITORY/actions/runs/$RUN_ID"
DEADLINE=$((SECONDS + 19500))
OK=false
while (( SECONDS < DEADLINE )); do
  INFO="$(gh api "$RUN_API")"
  jq -e --arg sha "$STAGED_SHA" --argjson id "$RUN_ID" --arg b "$BRANCH" '
    .id==$id and .head_sha==$sha and .head_branch==$b' <<<"$INFO" >/dev/null
  LIVE_ATTEMPT="$(jq -er '.run_attempt' <<<"$INFO")"
  [[ "$LIVE_ATTEMPT" =~ ^[12]$ ]] || exit 1
  # The rerun POST is asynchronous; do not mistake the old terminal state for
  # the second attempt, or accept an unexpected external rerun.
  if (( LIVE_ATTEMPT < EXPECTED_ATTEMPT )); then sleep 10; continue; fi
  [[ "$LIVE_ATTEMPT" == "$EXPECTED_ATTEMPT" ]] || exit 1
  if [[ "$(jq -r '.status' <<< "$INFO")" != completed ]]; then
    sleep 60
    continue
  fi
  if [[ "$(jq -r '.conclusion' <<< "$INFO")" == success ]]; then
    OK=true
    break
  fi
  [[ "$EXPECTED_ATTEMPT" == 1 ]] || break
  printf '%s\n' "$INFO" > "$WORK/run-info.json"
  gh api "$RUN_API/jobs?filter=all&per_page=100" > "$WORK/jobs.json"
  gh api "$RUN_API/artifacts?per_page=100" > "$WORK/artifacts.json"
  if ! RETRY_JOB="$(python3 "$POLICY" candidate --run-id "$RUN_ID" --sha "$STAGED_SHA" \
      --info "$WORK/run-info.json" --jobs "$WORK/jobs.json" --artifacts "$WORK/artifacts.json")"; then
    break
  fi
  [[ "$RETRY_JOB" =~ ^[1-9][0-9]*$ ]] || exit 1
  # Missing logs are a necessary additional condition, not a claim of OOM.
  if gh api --allow-escape-sequences "repos/$GITHUB_REPOSITORY/actions/jobs/$RETRY_JOB/logs" \
      > "$WORK/failed-job.log" 2> "$WORK/failed-job.stderr"; then
    echo "失败日志可读取，不自动重试无法确认的编译问题。"
    break
  fi
  if ! python3 "$POLICY" missing-log --stdout "$WORK/failed-job.log" --stderr "$WORK/failed-job.stderr"; then
    echo "失败日志下载异常不是已知 404 特征，不自动重试。"
    break
  fi
  # Recheck branch and run identity immediately before submitting one retry.
  [[ "$(git ls-remote origin "refs/heads/$BRANCH" | cut -f1)" == "$STAGED_SHA" ]] || exit 1
  gh api "$RUN_API" | jq -e --arg sha "$STAGED_SHA" --arg b "$BRANCH" '
      .head_sha==$sha and .head_branch==$b and .run_attempt==1 and .status=="completed" and .conclusion=="failure"' >/dev/null
  # Do not launch a recovery if there is insufficient time for its bounded job.
  (( DEADLINE - SECONDS >= 6000 )) || break
  EXPECTED_ATTEMPT=2
  gh api -X POST "repos/$GITHUB_REPOSITORY/actions/jobs/$RETRY_JOB/rerun" >/dev/null
  echo "K50PRO_TARGETED_RETRY_JOB=$RETRY_JOB"
  echo "发现异常中断且日志 404，仅重试失败 Job $RETRY_JOB 一次，保留成功兄弟 Job；原因仍需验证。" >> "$GITHUB_STEP_SUMMARY"
  sleep 10
done
[[ "$OK" == true ]] || {
  echo "::error::K50 Pro 候选构建或有限恢复未通过，未晋升私有副本及依赖快照"; exit 1;
}

gh api "$RUN_API/jobs?filter=all&per_page=100" > "$WORK/jobs.json"
python3 "$POLICY" kernel-ids --run-id "$RUN_ID" --sha "$STAGED_SHA" \
  --attempt "$EXPECTED_ATTEMPT" --jobs "$WORK/jobs.json" > "$WORK/kernel-job-ids.txt"
ARTIFACTS="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$RUN_ID/artifacts?per_page=100")"
jq -e '[.artifacts[] |
       select(.name=="K50Pro-DroidSpaces-Full-AnyKernel3" and
              .expired==false and .size_in_bytes>5000000)] | length==1' \
       <<< "$ARTIFACTS" >/dev/null

# The successful build status alone is insufficient: upstream once soft-failed
# BBG host genheaders, and can silently skip the Stock Config compatibility path.
mapfile -t KERNEL_JOB_IDS < "$WORK/kernel-job-ids.txt"
[[ "${#KERNEL_JOB_IDS[@]}" == 2 ]] || exit 1
for KERNEL_JOB_ID in "${KERNEL_JOB_IDS[@]}"; do
  [[ "$KERNEL_JOB_ID" =~ ^[1-9][0-9]*$ ]] || exit 1
  gh api --allow-escape-sequences "repos/$GITHUB_REPOSITORY/actions/jobs/$KERNEL_JOB_ID/logs" > "$WORK/kernel-build.log"
  [[ -s "$WORK/kernel-build.log" ]] || exit 1
  python3 scripts/generic-custom/verify_fork_build_log.py "$WORK/kernel-build.log"
done

CURRENT_DEV="$(git ls-remote origin refs/heads/dev | cut -f1)"
[[ "$CURRENT_DEV" == "$BASE_SHA" ]] || {
  echo "::error::dev 已更新，拒绝并发覆盖；下次重新三方合并"; exit 1;
}
CURRENT_UPSTREAM="$(git ls-remote \
  https://github.com/zzh20188/GKI_KernelSU_SUSFS.git refs/heads/dev | cut -f1)"
git fetch -q --depth 1 --no-tags \
  https://github.com/zzh20188/GKI_KernelSU_SUSFS.git "$CURRENT_UPSTREAM"
[[ "$(git rev-parse 'FETCH_HEAD:.github/workflows/build.yml')" == "$NEW_BLOB" ]] || {
  echo "::error::构建测试期间上游又更新，拒绝发布落后版本"; exit 1;
}
python3 scripts/generic-custom/upstream_build_inputs.py check \
  --upstream "$CURRENT_UPSTREAM" --state "$STATE"
[[ "$(git rev-parse HEAD)" == "$STAGED_SHA" ]] || exit 1
git push origin HEAD:dev
echo "K50 Pro 全功能内核自动构建成功，更新已验证共享依赖快照及必要的私有构建副本；测试 Run #$RUN_ID" >> "$GITHUB_STEP_SUMMARY"
