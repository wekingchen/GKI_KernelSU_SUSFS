#!/usr/bin/env python3
"""Select a human-verified OTA for OS4 custom builds, never silently downgrade."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
import importlib.util
_spec408 = importlib.util.spec_from_file_location('ota408_proof', Path(__file__).with_name('ota408_promotion_proof.py'))
_proof408 = importlib.util.module_from_spec(_spec408)
_spec408.loader.exec_module(_proof408)

BUILD = re.compile(r"^OS[0-9]+\.[0-9.]+[A-Z0-9]+$")
RELEASE = re.compile(r"^(6\.12\.[0-9]+)-android16-6-[A-Za-z0-9_.-]+$")
SHA64 = re.compile(r"^[a-f0-9]{64}$")
SHA40 = re.compile(r"^[a-f0-9]{40}$")
TAG = re.compile(r"^android16-6\.12-[0-9]{4}-[0-9]{2}_r[1-9][0-9]*$")
COMPAT_BUILD = "OS4.0.6.0.XBLCNXM"
COMPAT_408 = "OS4.0.8.0.XBLCNXM"
COMPAT_RELEASE = "6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k"
COMPAT_GKI_TAG = "android16-6.12-2026-03_r74"
COMPAT_GKI_COMMIT = "b1d12d482d767c50cb792d988e4479d3f75c342a"
COMPAT_KIND = "PANDORA_RUST_BINDER_EEXIST_SHIM"
COMPAT_PARAM = "pandora_rust_binder_eexist=1"
COMPAT_PATCH_SHA = "5aab8a0a41369829707d6ea5ade437bc91a75dda4a5ac1fb6b1cb60158bef5ee"


def fail(message):
    raise SystemExit("ERROR: " + message)


def load(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        fail("expected JSON object: " + str(path))
    return value


def h(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def keys_equal(a, b, key):
    if a.get(key) != b.get(key):
        fail("identity mismatch: " + key)


def is_compatibility_record(record):
    return record.get("status") == "HUMAN_ATTESTED_COMPAT_BASELINE_BOOTED"


def verified_compatibility(record, fixture):
    build = record.get("stock_build")
    if build not in (COMPAT_BUILD, COMPAT_408):
        fail("unsupported EEXIST compatibility build")
    expected = {
        "schema": 2,
        "status": "HUMAN_ATTESTED_COMPAT_BASELINE_BOOTED",
        "verification_mode": "USER_ATTESTATION_PLUS_READ_ONLY_RUNTIME_EVIDENCE",
        "device": "pandora",
        "stock_build": build,
        "observed_build": build,
        "kernel_release": COMPAT_RELEASE,
        "observed_uname": COMPAT_RELEASE,
        "candidate_gki_tag": COMPAT_GKI_TAG,
        "candidate_gki_commit": COMPAT_GKI_COMMIT,
        "candidate_selection_reason": "SAME_PATCH_LATEST_OFFICIAL_GKI_CANDIDATE",
        "compatibility_kind": COMPAT_KIND,
        "compatibility_parameter": COMPAT_PARAM,
        "compatibility_patch_sha256": COMPAT_PATCH_SHA,
        "next_stage": "READY_FOR_VERSION_SCOPED_FEATURE_ADAPTATION_NONFLASH",
        "formal_oem_gate": "BLOCKED",
        "safe_to_flash": False,
        "persistent_flash": False,
        "full_parity_lkg_promoted": False,
    }
    for key, value in expected.items():
        if record.get(key) != value:
            fail("compatibility baseline identity mismatch: " + key)
    for field in ("stock_input_sha256", "stock_boot_sha256",
                  "candidate_gki_image_sha256", "module_symvers_sha256",
                  "compatibility_image_sha256", "compatibility_boot_sha256",
                  "compatibility_patch_sha256") + (("runtime_evidence_zip_sha256",) if build == COMPAT_BUILD else ()):
        if not SHA64.fullmatch(record.get(field, "")):
            fail("invalid compatibility baseline hash: " + field)
    if not isinstance(record.get("stock_release_asset_id"), int) or record["stock_release_asset_id"] < 1:
        fail("missing compatibility stock Release asset ID")
    if not isinstance(record.get("verification_run_id"), int) or record["verification_run_id"] < 1:
        fail("missing compatibility baseline verification Run ID")
    runtime = record.get("runtime")
    if not isinstance(runtime, dict):
        fail("missing compatibility runtime evidence")
    if (runtime.get("boot_completed") is not True
        or runtime.get("binder_activity_service") != "found"
        or runtime.get("binder_package_service") != "found"):
        fail("compatibility runtime evidence is incomplete")
    if build == COMPAT_BUILD:
        if (runtime.get("rust_binder_loaded") is not False
            or runtime.get("rust_binder_initstate") != "ABSENT"
            or runtime.get("loaded_vendor_memory_stack") != ["node_cache", "zram", "zsmalloc"]):
            fail("compatibility runtime evidence is incomplete")
    else:
        # This is an exact-build, user-attested non-root observation, NOT
        # a remote hardware attestation or proof of loaded module ELF identity.
        pinned = {"stock_input_sha256":"957ea67209374ce18465859bd5088bcb382b7518fd809cb30cfdfb3b636541a9","stock_release_asset_id":804619319,"stock_boot_sha256":"1b73c648be2797548e9dcda88046be70bd8b023590c54f3dd15c1d6ec28ee82f","candidate_gki_image_sha256":"2cbb9925b791c16d19e3c58c475be47d62ff257715ebbcd099ea8342634a7981","module_symvers_sha256":"242f6b3668e6f895c894bfbd35096c2f408a1b546b3cd0649bae4ed1d99dce25","compatibility_image_sha256":"3e4bab6b9ffaa4825908a8c02fdb4ffbbfc6273c8156f19d7a5904f6667a2397","compatibility_boot_sha256":"7b9570667715a2b6d0d2d1893486e1a6d55e8675f18c2ca09402ec371bf73044","verification_run_id":46157442679,"verification_run_role":"PACKAGING_SOURCE_NOT_HARDWARE_PROOF","runtime_evidence_kind":"USER_REPORTED_ADB_TRANSCRIPT","source_experiment_run_id":46154744059,"source_conditional_graph_run_id":46159502342,"source_packaging_artifact_id":15268187296}
        for key, value in pinned.items():
            if record.get(key) != value:
                fail("OS408 source identity mismatch: " + key)
        observed = {"slot":"_a","rust_binder_sysfs":"ABSENT_FROM_REPORTED_LIST","kernelsu_sysfs":"ABSENT_FROM_REPORTED_LIST","rust_binder_proc_modules":"NOT_READ","binder_activity_service":"found","binder_package_service":"found","binder_impl_direct":"PERMISSION_DENIED","binder_active_impl_direct":"PERMISSION_DENIED","c_binder_continuity":"SUPPORTED_NOT_DIRECT","observed_memory_module_sysfs":["node_cache","zram","zsmalloc"],"runtime_note_sha256_after_test":"NOT_READ_NONROOT","root":"SU_INACCESSIBLE_OR_NOT_FOUND"}
        for key, value in observed.items():
            if runtime.get(key) != value:
                fail("OS408 reported runtime evidence mismatch: " + key)
        if (fixture.get("boot_size") != 41906176
            or fixture.get("kernel_size") != 41900544
            or fixture.get("header_v4", {}).get("cmdline") != "pandora_rust_binder_eexist=1 module_blacklist=kernelsu"):
            fail("OS408 tested boot geometry/parameters drift")
    if fixture.get("schema") != 2 or fixture.get("safe_to_flash") is not False:
        fail("compatibility fixture is not schema2 nonflash")
    for key, value in {
        "stock_build": build,
        "stock_input_sha256": record["stock_input_sha256"],
        "stock_boot_sha256": record["stock_boot_sha256"],
        "baseline_kernel_sha256": record["compatibility_image_sha256"],
        "tested_boot_sha256": record["compatibility_boot_sha256"],
        "compatibility_kind": COMPAT_KIND,
        "compatibility_parameter": COMPAT_PARAM,
        "shim_patch_sha256": COMPAT_PATCH_SHA,
        "header_version": 4,
        "header_size": 1584,
        "ramdisk_size": 0,
        "signature_size": 0,
    }.items():
        if fixture.get(key) != value:
            fail("compatibility fixture identity mismatch: " + key)
    if not isinstance(fixture.get("boot_size"), int) or fixture["boot_size"] <= 4096:
        fail("invalid compatibility fixture boot size")
    header = fixture.get("header_v4")
    if not isinstance(header, dict) or header.get("reserved") != [0, 0, 0, 0]:
        fail("invalid compatibility boot-v4 header")
    cmdline = header.get("cmdline")
    if not isinstance(cmdline, str):
        fail("missing compatibility boot-v4 cmdline")
    tokens = cmdline.split()
    if COMPAT_PARAM not in tokens:
        fail("compatibility boot parameter missing")
    blacklists = [x for x in tokens if x.startswith("module_blacklist=")]
    if len(blacklists) != 1:
        fail("compatibility fixture must contain exactly one module blacklist")
    blocked = blacklists[0].split("=", 1)[1].split(",")
    if "kernelsu" not in blocked or "rust_binder" in blocked:
        fail("compatibility fixture KernelSU/rust_binder blacklist contract failed")
    return build, COMPAT_RELEASE


def verified(record, fixture):
    if is_compatibility_record(record):
        return verified_compatibility(record, fixture)
    if record.get("schema") != 1 or record.get("status") != "HUMAN_ATTESTED_BASELINE_BOOTED":
        fail("no accepted human boot attestation")
    if record.get("next_stage") != "READY_FOR_VERSION_SCOPED_FEATURE_ADAPTATION":
        fail("candidate is not allowed for feature development")
    if record.get("verification_mode") != "USER_ATTESTATION_NOT_REMOTE_HARDWARE_PROOF":
        fail("unexpected verification evidence mode")
    if record.get("safe_to_flash") is not False or record.get("full_parity_lkg_promoted") is not False:
        fail("verified GKI baseline is not persistent or a feature LKG")
    build = record.get("stock_build", "")
    if not BUILD.fullmatch(build):
        fail("unexpected build identity")
    uname = record.get("kernel_release", "")
    if not RELEASE.fullmatch(uname):
        fail("unsupported kernel/KMI; needs new implementation")
    if record.get("observed_build") != build or record.get("observed_uname") != uname:
        fail("reported true-device build/uname mismatch")
    for field in ("stock_input_sha256", "stock_boot_sha256", "candidate_image_sha256",
                  "module_symvers_sha256", "candidate_boot_sha256"):
        if not SHA64.fullmatch(record.get(field, "")):
            fail("invalid recorded hash: " + field)
    if not SHA40.fullmatch(record.get("candidate_gki_commit", "")):
        fail("GKI commit not pinned")
    if not isinstance(record.get("stock_release_asset_id"), int) or record["stock_release_asset_id"] < 1:
        fail("missing stock Release asset ID")
    if fixture.get("schema") != 2 or fixture.get("safe_to_flash") is not False:
        fail("not a safe schema2 OTA fixture")
    for a, b in (
        ("stock_build", "stock_build"),
        ("stock_boot_sha256", "stock_boot_sha256"),
        ("stock_input_sha256", "stock_input_sha256"),
        ("tested_boot_sha256", "candidate_boot_sha256"),
        ("baseline_kernel_sha256", "candidate_image_sha256"),
    ):
        if fixture.get(a) != record.get(b):
            fail("fixture and user verification differ: " + a)
    return build, uname


def pointer_check(pointer, record, fixture):
    build, uname = verified(record, fixture)
    compat = is_compatibility_record(record)
    expected = {
        "schema": 1,
        "status": "VERIFIED_OTA_COMPATIBILITY_DEVELOPMENT_ONLY" if compat else "VERIFIED_OTA_DEVELOPMENT_ONLY",
        "build": build,
        "kernel_release": uname,
        "stock_input_sha256": record["stock_input_sha256"],
        "stock_release_asset_id": record["stock_release_asset_id"],
        "candidate_gki_commit": record["candidate_gki_commit"],
        "candidate_image_sha256": record["candidate_gki_image_sha256"] if compat else record["candidate_image_sha256"],
        "candidate_boot_sha256": record["compatibility_boot_sha256"] if compat else record["candidate_boot_sha256"],
        "module_symvers_sha256": record["module_symvers_sha256"],
        "verification_run_id": record["verification_run_id"],
        "fixture_path": f".github/config/ota-verified/{build}/compatibility-fixture.json" if compat else f".github/config/ota-verified/{build}/fixture.json",
        "record_path": f".github/config/ota-verified/{build}/compatibility-verification.json" if compat else f".github/config/ota-verified/{build}/verification.json",
        "compatibility_kind": COMPAT_KIND if compat else None,
        "compatibility_patch_sha256": COMPAT_PATCH_SHA if compat else None,
        "full_parity_lkg_promoted": False,
    }
    for k, v in expected.items():
        if pointer.get(k) != v:
            fail("development pointer does not match its source: " + k)
    return build, uname


def project_paths(pointer, root):
    for k in ("record_path", "fixture_path"):
        value = pointer.get(k, "")
        if not isinstance(value, str) or ".." in value or value.startswith("/"):
            fail("unsafe path in pointer: " + k)
        if not re.fullmatch(r"\.github/config/ota-verified/OS[0-9]+\.[0-9.]+[A-Z0-9]+/(verification|fixture|compatibility-verification|compatibility-fixture)\.json", value):
            fail("unexpected versioned path: " + k)
    return load(root / pointer["record_path"]), load(root / pointer["fixture_path"])


def stock_check(stock, pointer, record, fixture):
    build, uname = pointer_check(pointer, record, fixture)
    if stock.get("status") != "NEW_OTA_CANDIDATE":
        fail("current stock input is not an OTA candidate")
    if stock.get("kernel_marker_verified") is not True or stock.get("may_build_gki_candidate") is not True:
        fail("new OTA identity not verified")
    expected = {
        "device": "pandora", "build": build, "uname": uname,
        "ota_source_id": record["stock_input_sha256"],
        "stock_boot_sha256": record["stock_boot_sha256"],
        "github_asset_id": str(record["stock_release_asset_id"]),
    }
    for k, v in expected.items():
        if str(stock.get(k, "")) != str(v):
            fail("stock Release no longer matches verified development target: " + k)


def cmd_create(a):
    record = load(a.record)
    fixture = load(a.fixture)
    build, uname = verified(record, fixture)
    compat = is_compatibility_record(record)
    expected_record = Path(f".github/config/ota-verified/{build}/compatibility-verification.json" if compat else f".github/config/ota-verified/{build}/verification.json")
    expected_fixture = Path(f".github/config/ota-verified/{build}/compatibility-fixture.json" if compat else f".github/config/ota-verified/{build}/fixture.json")
    if a.record != expected_record or a.fixture != expected_fixture:
        fail("verification record and fixture must use their version-scoped canonical paths")
    pointer = {
        "schema": 1,
        "status": "VERIFIED_OTA_COMPATIBILITY_DEVELOPMENT_ONLY" if compat else "VERIFIED_OTA_DEVELOPMENT_ONLY",
        "build": build,
        "kernel_release": uname,
        "stock_input_sha256": record["stock_input_sha256"],
        "stock_release_asset_id": record["stock_release_asset_id"],
        "candidate_gki_commit": record["candidate_gki_commit"],
        "candidate_image_sha256": record["candidate_gki_image_sha256"] if compat else record["candidate_image_sha256"],
        "candidate_boot_sha256": record["compatibility_boot_sha256"] if compat else record["candidate_boot_sha256"],
        "module_symvers_sha256": record["module_symvers_sha256"],
        "verification_run_id": record["verification_run_id"],
        "fixture_path": a.fixture.as_posix(),
        "record_path": a.record.as_posix(),
        "compatibility_kind": COMPAT_KIND if compat else None,
        "compatibility_patch_sha256": COMPAT_PATCH_SHA if compat else None,
        "full_parity_lkg_promoted": False,
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(pointer, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("DEV_BASELINE_UPDATED_NOT_LKG=" + build)


def persistent_compat_unlocked(lkg_path, persistent_path, record):
    if not lkg_path or not persistent_path:
        return False
    lkg_path, persistent_path = Path(lkg_path), Path(persistent_path)
    if not lkg_path.is_file() or not persistent_path.is_file():
        return False
    lkg, persistent = load(lkg_path), load(persistent_path)
    build = record.get("stock_build")
    if not is_compatibility_record(record) or build not in (COMPAT_BUILD, COMPAT_408):
        return False
    is408 = build == COMPAT_408
    anchor_gen = 8 if is408 else 6
    if is408 and not _proof408.exact_proof(persistent):
        return False
    expected_lkg = {
        "schema": 1,
        "status": "USER_PROMOTED_OTA_LKG",
        "device": "pandora",
        "stock_build": record.get("stock_build"),
        "kernel_release": record.get("kernel_release"),
        "stock_input_sha256": record.get("stock_input_sha256"),
        "gki_commit": record.get("candidate_gki_commit"),
        "attestation": "USER_CONFIRMED_BOOT_AND_PERSISTENT_STABILITY_NOT_REMOTE_HARDWARE_PROOF",
    }
    for key, value in expected_lkg.items():
        if lkg.get(key) != value:
            return False
    if not isinstance(lkg.get("generation"), int) or lkg["generation"] < anchor_gen:
        return False
    if not isinstance(lkg.get("source_run_id"), int) or lkg["source_run_id"] < 1:
        return False
    # Gen6 is the immutable compatibility-mechanism proof. After a subsequent
    # COMPAT-CUSTOM LKG promotion, the current LKG is a different Image, but
    # the same OS/GKI/ABI still inherits Gen6's proven installer mechanism.
    archived = lkg_path.parent / f"ota-lkg-history/gen{anchor_gen}.json"
    if lkg["generation"] == anchor_gen:
        proven = lkg
    elif archived.is_file():
        proven = load(archived)
        if proven.get("generation") != anchor_gen:
            return False
        for field in expected_lkg:
            if proven.get(field) != expected_lkg[field]:
                return False
    else:
        return False
    if not isinstance(proven.get("source_run_id"), int) or proven["source_run_id"] < 1:
        return False
    if is408:
        if (proven.get("source_run_id") != _proof408.RUN
            or proven.get("image_sha256") != _proof408.IMAGE
            or proven.get("anykernel_sha256") != _proof408.PACKAGE_SHA
            or proven.get("boot_sha256") != _proof408.BOOT
            or proven.get("source_head_sha") != _proof408.HEAD
            or proven.get("archive_tag") != "pandora-os4-lkg-gen8"
            or proven.get("stock_release_asset_id") != record.get("stock_release_asset_id")
            or proven.get("reproduction", {}).get("symvers_sha256") != _proof408.SYMVERS
            or proven.get("reproduction", {}).get("rebuild_verification") != "NORMALIZED_IMAGE_AND_EXACT_SYMVERS_CONFIG_PASS"):
            return False
    for key in ("image_sha256", "anykernel_sha256"):
        if not SHA64.fullmatch(str(lkg.get(key, ""))):
            return False
    if (persistent.get("status") != "PASS_TWO_TRUE_DEVICE_PERSISTENT_REBOOTS_LKG_READY"
        or persistent.get("device") != "pandora"
        or persistent.get("stock_build") != record.get("stock_build")
        or persistent.get("kernel_release") != record.get("kernel_release")
        or persistent.get("feature_workflow_run_id") != proven.get("source_run_id")
        or persistent.get("feature_image_sha256") != proven.get("image_sha256")
        or persistent.get("package_sha256") != proven.get("anykernel_sha256")
        or persistent.get("runtime_selected_oem_gate") != (_proof408.RUNTIME_GATE if is408 else "PASS_RUNTIME_SELECTED_EXACT_OS406")
        or persistent.get("persistent_boot_equivalence") != (_proof408.EQUIVALENCE_GATE if is408 else "PASS_PERSISTENT_BOOT_EQUIVALENCE_EXACT_OS406_RUN37")
        or persistent.get("actual_persistent_install_verified") is not True
        or persistent.get("lkg_promotion") is not True):
        return False
    for key in ("first_true_device_persistent_reboot", "second_true_device_persistent_reboot"):
        proof = persistent.get(key)
        if not isinstance(proof, dict) or proof.get("status") != "PASS":
            return False
    return True


def cmd_select(a):
    stock = load(a.stock_report)
    mode = "legacy"
    build = stock.get("build", "")
    if a.pointer.exists():
        pointer = load(a.pointer)
        record, fixture = project_paths(pointer, a.root)
        stock_check(stock, pointer, record, fixture)
        mode = "ota"
        build = pointer["build"]
    elif stock.get("status") != "SAME_PINNED_BUILD":
        fail("new OTA stock uploaded but not real-device verified: refusing old R62 fallback")
    if not BUILD.fullmatch(build):
        fail("invalid selected build")
    if mode == "legacy" and build != "OS4.0.5.0.XBLCNXM":
        fail("legacy mode cannot build a different HyperOS version")
    if mode == "ota":
        pointer = load(a.pointer)
        record, fixture = project_paths(pointer, a.root)
        compat = is_compatibility_record(record)
        fields = [
            "mode=ota",
            "build=" + build,
            "record_path=" + pointer["record_path"],
            "fixture_path=" + pointer["fixture_path"],
            "compatibility_mode=" + ("1" if compat else "0"),
        ]
        if compat:
            persistent_path = a.persistent_candidate
            if build == COMPAT_408:
                persistent_path = a.root / ".github/config/ota-verified" / build / "persistent-candidate.json"
            unlocked = persistent_compat_unlocked(a.lkg_pointer, persistent_path, record)
            fields.append("persistent_compat_enabled=" + ("1" if unlocked else "0"))
    else:
        fields = ["mode=legacy", "build=" + build]
    a.output.write_text("\n".join(fields) + "\n", encoding="utf-8")
    print(f"CUSTOM_BUILD_MODE={mode} BUILD={build} COMPATIBILITY={fields[-1].split('=',1)[1]}")


def cmd_prepare(a):
    pointer = load(a.pointer)
    record, fixture = project_paths(pointer, a.root)
    stock_check(load(a.stock_report), pointer, record, fixture)
    build = pointer["build"]
    cd = a.candidate_dir
    if is_compatibility_record(record):
        import subprocess
        helper = Path(__file__).with_name("prepare-pandora-406-eexist-compat-baseline.py")
        process = subprocess.run(
            [sys.executable, str(helper),
             "--record", str(a.root / pointer["record_path"]),
             "--fixture", str(a.root / pointer["fixture_path"]),
             "--candidate-dir", str(cd),
             "--output", str(a.output)],
            capture_output=True, text=True,
        )
        if process.returncode != 0:
            fail("compatibility baseline preparation failed: " + process.stderr[-1200:])
        print(process.stdout.strip())
        return
    for file in ("Image", "Module.symvers", "final.config", "build-metadata.txt",
                 "locked-candidate.env", "gki-candidate.json", "stock-report.json"):
        if not (cd / file).is_file() or (cd / file).stat().st_size == 0:
            fail("missing permanent OTA baseline input: " + file)
    if h(cd / "Image") != record["candidate_image_sha256"]:
        fail("candidate Image changed since human verification")
    if h(cd / "Module.symvers") != record["module_symvers_sha256"]:
        fail("candidate Module.symvers changed since human verification")
    gki = load(cd / "gki-candidate.json")
    original_stock = load(cd / "stock-report.json")
    if gki.get("candidate_commit") != record["candidate_gki_commit"]:
        fail("candidate GKI commit changed")
    for key in ("ota_source_id", "stock_boot_sha256", "build", "uname"):
        if original_stock.get(key) != load(a.stock_report).get(key):
            fail("permanent candidate refers to a different stock ZIP: " + key)
    env = {}
    for line in (cd / "locked-candidate.env").read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k in env:
                fail("duplicate locked candidate field")
            env[k] = v.strip("'\"")
    tag = env.get("OTA_GKI_TAG", "")
    commit = env.get("OTA_GKI_COMMIT", "")
    kernel_version = RELEASE.fullmatch(pointer["kernel_release"]).group(1)
    if not TAG.fullmatch(tag) or commit != record["candidate_gki_commit"]:
        fail("GKI release tag/commit in lock file is invalid")
    if env.get("OTA_KERNEL_VERSION") != kernel_version or env.get("OTA_KMI") != "android16-6":
        fail("GKI family/KMI changed")
    if env.get("OTA_BUILD") != build or env.get("OTA_INPUT_SHA256") != pointer["stock_input_sha256"]:
        fail("locked OTA build/input mismatch")
    md = {}
    for line in (cd / "build-metadata.txt").read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            md[k] = v
    if (md.get("SOURCE_GKI_COMMIT") != commit or md.get("SOURCE_GKI_TAG") != tag
        or md.get("KERNEL_RELEASE") != pointer["kernel_release"]
        or md.get("IMAGE_SHA256") != record["candidate_image_sha256"]
        or md.get("SYMVERS_SHA256") != record["module_symvers_sha256"]):
        fail("permanent GKI build metadata differs from verification")
    # All values are validated and shell-quoted; no arbitrary source code from ZIP
    # or user-controlled fields is allowed into this Bash env file.
    values = {
        "XIAOMI_OS4_NEW_OTA": "1",
        "OS4_SYSTEM_BUILD": build,
        "OS4_KERNEL_VERSION": kernel_version,
        "OS4_STOCK_KERNEL_RELEASE": pointer["kernel_release"],
        "OS4_STOCK_KMI": "android16-6",
        "OS4_KMI_GENERATION": "6",
        "OS4_GKI_TAG": tag,
        "OS4_GKI_COMMON_COMMIT": commit,
        "OS4_GKI_EXPECTED_CLANG": "r536225",
    }
    for k, v in values.items():
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", v):
            fail("unsafe GKI override: " + k)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    print("VERIFIED_OTA_SOURCE_LOCK=PASS")
    print("CUSTOM_BASELINE=" + build)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    create = sub.add_parser("create")
    create.add_argument("--record", type=Path, required=True)
    create.add_argument("--fixture", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    select = sub.add_parser("select")
    select.add_argument("--stock-report", type=Path, required=True)
    select.add_argument("--pointer", type=Path, default=Path(".github/config/ota-development-current.json"))
    select.add_argument("--lkg-pointer", type=Path)
    select.add_argument("--persistent-candidate", type=Path)
    select.add_argument("--root", type=Path, default=Path("."))
    select.add_argument("--output", type=Path, required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--stock-report", type=Path, required=True)
    prep.add_argument("--pointer", type=Path, default=Path(".github/config/ota-development-current.json"))
    prep.add_argument("--root", type=Path, default=Path("."))
    prep.add_argument("--candidate-dir", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    {"create": cmd_create, "select": cmd_select, "prepare": cmd_prepare}[args.cmd](args)


if __name__ == "__main__":
    main()
