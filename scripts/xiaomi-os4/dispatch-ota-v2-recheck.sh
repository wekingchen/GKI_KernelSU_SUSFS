#!/usr/bin/env bash
set -euo pipefail

ticket=.github/config/pandora-ota-recheck.json
workflow=xiaomi-sm8850-os4-ota-auto-candidate.yml
review_workflow=pandora-os4-ota-diagnostic-intake.yml
if [[ ! -f "$ticket" ]]; then
    echo "没有已审核的 OTA 复查记录。"
    exit 0
fi
jq -e '
    .schema == "pandora-ota-recheck-v1" and
    (.review_run_id | type == "number" and . == floor and . > 0 and . < 10000000000000000) and
    (.fix_commit | test("^[a-f0-9]{40}$")) and
    (.evidence_sha256 | test("^[a-f0-9]{64}$")) and
    (.action == "STOCK_INPUT_INTEGRITY" or .action == "VENDOR_BOOT_PROVIDER_GRAPH")
' "$ticket" >/dev/null
REVIEW="$(jq -r .review_run_id "$ticket")"
FIX="$(jq -r .fix_commit "$ticket")"
EVIDENCE="$(jq -r .evidence_sha256 "$ticket")"
ACTION="$(jq -r .action "$ticket")"
[[ "$(git rev-parse HEAD)" == "$GITHUB_SHA" && "$GITHUB_REF" == refs/heads/dev ]]
git merge-base --is-ancestor "$FIX" "$GITHUB_SHA"
# Everything used for the new check must match the approved code, except the
# record that authorizes it. Never dispatch against an unrelated newer head.
[[ "$(git diff --name-only "$FIX" "$GITHUB_SHA" -- . ":(exclude)$ticket")" == "" ]]

DIR="$(mktemp -d)"
trap 'rm -rf "$DIR"' EXIT
META="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$REVIEW")"
jq -e --arg repo "$GITHUB_REPOSITORY" --arg path ".github/workflows/$review_workflow"     '.repository.full_name == $repo and .head_branch == "dev" and .path == $path
      and .event == "workflow_dispatch" and .conclusion == "success"' <<<"$META" >/dev/null
TITLE="$(jq -r .display_title <<<"$META")"
[[ "$TITLE" =~ ^Pandora\ OTA\ diagnosis\ /\ source-([1-9][0-9]*)\ /\ release-[1-9][0-9]*\ /\ asset-[1-9][0-9]*$ ]]
SOURCE="${BASH_REMATCH[1]}"
ORIGIN="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$SOURCE")"
jq -e --arg repo "$GITHUB_REPOSITORY" --arg path ".github/workflows/$workflow"     '.repository.full_name == $repo and .head_branch == "dev" and .path == $path
      and .conclusion == "success" and (.head_sha | test("^[a-f0-9]{40}$"))' <<<"$ORIGIN" >/dev/null
ORIGINAL_HEAD="$(jq -r .head_sha <<<"$ORIGIN")"
[[ "$FIX" != "$ORIGINAL_HEAD" ]]
git merge-base --is-ancestor "$ORIGINAL_HEAD" "$FIX"
# Re-using the original GKI is allowed only for a changed checker/parser.
[[ -n "$(git diff --name-only "$ORIGINAL_HEAD" "$FIX" -- scripts/xiaomi-os4/check-ota-oem-abi.py)" ]]

gh run download "$REVIEW" --repo "$GITHUB_REPOSITORY" \
    --name "pandora-OTA-V2-DIAGNOSTIC-REVIEW-$SOURCE-$REVIEW" --dir "$DIR"
bash "$(dirname "$0")/validate-ota-v2-recheck.sh" "$DIR" "$SOURCE" "$EVIDENCE" "$ACTION"
BUILD="$(jq -r .stock_build "$DIR/diagnostic-review.json")"
STOCK="$(jq -r .stock_input_sha256 "$DIR/diagnostic-review.json")"
FIXED="$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/pandora-os4-stock-input")"
jq -e --arg build "$BUILD" --arg stock "$STOCK" '
    .draft == false and
    ([.assets[] | select(.name | endswith("xm.zip"))] as $assets |
        ($assets|length) == 1 and $assets[0].digest == ("sha256:" + $stock)
        and ($assets[0].name | startswith("pandora-stock-" + $build + "-")))
' <<<"$FIXED" >/dev/null
ARCHIVE="$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/pandora-os4-ota-candidate-$BUILD")"
MANIFEST="$(jq -er --arg stock "$STOCK" '
    select(.draft == false and .prerelease == true and (.body | contains("OTA_INPUT_SHA256=" + $stock))) |
    [.assets[] | select(.name == "RELEASE-SHA256SUMS.txt") | .digest] |
    select(length == 1) | .[0] | select(test("^sha256:[a-f0-9]{64}$")) | sub("^sha256:"; "")
' <<<"$ARCHIVE")"

KEY="$(printf '%s\n' "$STOCK:$EVIDENCE:$FIX" | sha256sum | cut -d ' ' -f 1)"
# The candidate workflow serializes requests and repeats this check before
# doing any work. The key is independent of the approval-record commit.
RUNS="$(gh api --paginate --slurp "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow/runs?branch=dev&event=workflow_dispatch&per_page=100")"
if jq -e --arg title "Pandora OTA recheck $KEY" '
    any(.[] | .workflow_runs[]; .display_title == $title and (.status != "completed" or .conclusion == "success"))
' <<<"$RUNS" >/dev/null; then
    echo "同一输入、证据和修复已有复查运行。"
    exit 0
fi
gh workflow run "$workflow" --repo "$GITHUB_REPOSITORY" --ref dev \
    -f recovery_build="$BUILD" -f recovery_input_sha="$STOCK" -f recovery_manifest_sha="$MANIFEST" \
    -f recheck_head="$GITHUB_SHA" -f recheck_key="$KEY"
printf '已调度同 OTA 的独立 OEM ABI 复查。待测产物仍须通过原有静态门禁。\n'
