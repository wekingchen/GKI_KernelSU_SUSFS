#!/usr/bin/env python3
"""Exact OS408 run43 gate. Do not generalize the automatic-build exception."""
BUILD = "OS4.0.8.0.XBLCNXM"
RUN = 46160899301
HEAD = "f546cea33fe21052d68ca4f53608616c189c0468"
ARTIFACT = 15270710215
ARTIFACT_NAME = "pandora-OTA-COMPAT-NONFLASH-" + BUILD + "-run-" + str(RUN)
ARTIFACT_DIGEST = "sha256:7f2a576780005d34145149bb184c652d0f6aeb2cde6f17c32bb4dceb0104b333"
IMAGE = "8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5"
SYMVERS = "e1058b486b6ecc26b0f7a0df49845868843fd63941153726a9d2d2f7d4650b2e"
BOOT = "05d143ebf7808ba24accdbc2a16e52756dedc1c13673d0b5d610260326e901b5"
INSTALLED_BOOT = "73d6c3ebd9670f338ffa4e95527073b2393b2dc7ff272306f1c47ef2db3ed8b5"
STOCK = "957ea67209374ce18465859bd5088bcb382b7518fd809cb30cfdfb3b636541a9"
PACKAGE_RUN = 46227830393
PACKAGE_ARTIFACT = 15297105301
PACKAGE_NAME = "Xiaomi17Pro-pandora-OS4.0.8.0-run43-PERSISTENT-TEST-AnyKernel3.zip"
PACKAGE_SHA = "87fb098ff55232001c3f0f62c7ede21a91e89d3f7dc6d82b0b37fd61f1f59703"
RUNTIME_GATE = "PASS_RUNTIME_SELECTED_EXACT_OS408"
EQUIVALENCE_GATE = "PASS_PERSISTENT_BOOT_EQUIVALENCE_EXACT_OS408_RUN43"

def exact_source(run):
    return (run.get("id") == RUN and run.get("head_sha") == HEAD
            and run.get("event") == "push" and run.get("head_branch") == "dev"
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("path") == ".github/workflows/xiaomi-sm8850-os4-custom.yml"
            and run.get("repository", {}).get("full_name") == "wekingchen/GKI_KernelSU_SUSFS")

def exact_artifact(asset):
    return (asset.get("id") == ARTIFACT and asset.get("name") == ARTIFACT_NAME
            and asset.get("expired") is False and asset.get("digest") == ARTIFACT_DIGEST)

def exact_proof(p):
    if not isinstance(p, dict):
        return False
    fields = {
        "schema": 1, "status": "PASS_TWO_TRUE_DEVICE_PERSISTENT_REBOOTS_LKG_READY",
        "device": "pandora", "stock_build": BUILD, "stock_input_sha256": STOCK,
        "stock_release_asset_id": 804619319, "kernel_release": "6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k",
        "gki_commit": "b1d12d482d767c50cb792d988e4479d3f75c342a", "feature_workflow_run_id": RUN,
        "feature_workflow_head_sha": HEAD, "feature_artifact_id": ARTIFACT,
        "feature_artifact_zip_sha256": "7f2a576780005d34145149bb184c652d0f6aeb2cde6f17c32bb4dceb0104b333",
        "feature_image_sha256": IMAGE, "feature_module_symvers_sha256": SYMVERS,
        "tested_fastboot_boot_sha256": BOOT, "runtime_selected_oem_gate": RUNTIME_GATE,
        "persistent_boot_equivalence": EQUIVALENCE_GATE, "package_run_id": PACKAGE_RUN,
        "package_artifact_id": PACKAGE_ARTIFACT, "package_artifact_name": "pandora-408-run43-PERSISTENT-TEST-AnyKernel3",
        "package_artifact_zip_sha256": "2351bed6f4808a374fc43c110cc83d56e3c2c86b5808893d86087833125b8980", "package_name": PACKAGE_NAME,
        "package_sha256": PACKAGE_SHA, "expected_installed_boot_sha256": INSTALLED_BOOT,
        "expected_source_boot_sha256": "1b73c648be2797548e9dcda88046be70bd8b023590c54f3dd15c1d6ec28ee82f", "expected_source_boot_size": 100663296,
        "actual_persistent_install_verified": True, "lkg_promotion": True,
        "safe_to_fastboot_flash": False, "attestation": "USER_CONFIRMED_BOOT_AND_PERSISTENT_STABILITY_NOT_REMOTE_HARDWARE_PROOF",
    }
    if any(p.get(k) != v for k,v in fields.items()):
        return False
    for k in ("first_true_device_persistent_reboot", "second_true_device_persistent_reboot"):
        q = p.get(k)
        if not isinstance(q, dict) or any(q.get(key) != value for key, value in {
            "status": "PASS", "source": "USER_MANUAL_CMD_OUTPUT", "slot": "_a",
            "boot_completed": True, "kernel_release": "6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k", "root_uid": 0,
            "root_context": "u:r:ksu:s0", "binder_active_impl": "c",
            "rust_binder_loaded": False, "kernelsu_lkm_loaded": False,
            "loaded_vendor_modules": ["node_cache","zram","zsmalloc"],
            "boot_partition_sha256": INSTALLED_BOOT,
        }.items()) or "baseband_guard" not in q.get("active_lsm", []):
            return False
    q = p["second_true_device_persistent_reboot"]
    return q.get("observed_build") == BUILD and q.get("features_user_observed_normal") == ["SUSFS","NoMount","DroidSpaces","Re-Kernel"]
