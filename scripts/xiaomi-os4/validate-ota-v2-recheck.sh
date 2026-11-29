#!/usr/bin/env bash
set -euo pipefail
dir="$1"
source_run="$2"
evidence="$3"
action="$4"
[[ "$source_run" =~ ^[1-9][0-9]{0,15}$ && "$evidence" =~ ^[a-f0-9]{64}$ ]]
[[ "$action" == STOCK_INPUT_INTEGRITY || "$action" == VENDOR_BOOT_PROVIDER_GRAPH ]]
[[ "$(sha256sum "$dir/diagnostic-evidence.json" | cut -d ' ' -f 1)" == "$evidence" ]]
jq -e --argjson source "$source_run" --arg ev "$evidence" '
    .schema == "pandora-ota-diagnostic-review-v1" and .review == "REVIEW_REQUIRED" and
    .source_run_id == $source and .payload_sha256 == $ev and .evidence_status == "CAPTURED_READ_ONLY" and
    (.stock_build | test("^OS[0-9]+(\\.[0-9]+)+\\.[A-Z0-9]+$")) and
    (.stock_input_sha256 | test("^[a-f0-9]{64}$")) and
    .safe_to_flash == false and .oem_gate_unlocked == false and .lkg_promotion == false
' "$dir/diagnostic-review.json" >/dev/null
jq -e --slurpfile review "$dir/diagnostic-review.json" --arg action "$action" '
    .schema == "pandora-ota-v2-recovery-plan-v1" and .review == "REVIEW_REQUIRED" and .oem_gate == "BLOCKED" and
    .source_run_id == $review[0].source_run_id and .stock_build == $review[0].stock_build and
    .stock_input_sha256 == $review[0].stock_input_sha256 and .evidence_sha256 == $review[0].payload_sha256 and
    .evidence_status == "CAPTURED_READ_ONLY" and .automatic_patch_allowed == false and
    .fastboot_boot_authorized == false and .persistent_install_authorized == false and .lkg_promotion_authorized == false and
    any(.actions[]; .code == $action) and
    all(.actions[]; .code == "STOCK_INPUT_INTEGRITY" or .code == "VENDOR_BOOT_PROVIDER_GRAPH"
        or .code == "POST_FIX_RUNTIME_GATES")
' "$dir/diagnostic-recovery-plan.json" >/dev/null
