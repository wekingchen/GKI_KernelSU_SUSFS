#!/usr/bin/env python3
"""Fail-closed, READ-ONLY OEM .ko import CRC/vermagic audit against GKI Module.symvers.
Does not claim full ABI or boot compatibility: users must still fastboot boot to test.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import lzma
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

_vendor_spec = importlib.util.spec_from_file_location(
    'pandora_vendorboot_modules', Path(__file__).with_name('pandora_vendorboot_modules.py'))
_vendor_mod = importlib.util.module_from_spec(_vendor_spec)
_vendor_spec.loader.exec_module(_vendor_mod)
extract_vendor_boot_modules = _vendor_mod.extract_vendor_boot_modules

KO_NAME = re.compile(r"\.ko(?:\.zst|\.xz|\.gz)?$", re.I)
ELF64_HDR = struct.Struct("<16sHHIQQQIHHHHHH")
SHDR = struct.Struct("<IIQQQQIIQQ")
MAX_MODULE = 40 * 1024 * 1024
MAX_COMPRESSED_ARCHIVE = 600 * 1024 * 1024
MAX_MODULES = 4096
SYMBOL = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
MODULE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def modinfo_field(sections: dict[str, bytes], key: str) -> str:
    prefix = (key + "=").encode()
    values = [x[len(prefix):] for x in sections.get(".modinfo", b"").split(b"\0")
              if x.startswith(prefix)]
    if len(values) > 1:
        raise ValueError("ambiguous module info field: " + key)
    return values[0].decode("ascii", "strict") if values else ""


def module_identity(path: str, data: bytes, sections: dict[str, bytes]) -> dict:
    name = modinfo_field(sections, "name")
    if not name:
        base = path.rsplit("/", 1)[-1]
        name = re.sub(r"\.ko(?:\.(?:zst|xz|gz))?$", "", base, flags=re.I)
    if not MODULE_NAME.fullmatch(name):
        raise ValueError("invalid module identity name")
    note = sections.get(".note.gnu.build-id")
    return {
        "path": path,
        "module_name": name,
        "sha256": sha(data),
        "note_sha256": sha(note) if note else None,
    }


def load_runtime_selection(path: Path | None) -> dict | None:
    if path is None:
        return None
    item = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(item, dict):
        raise ValueError("runtime selection must be a JSON object")
    return item


def validate_runtime_selection(selection: dict, stock: dict, gki: dict,
                               symvers_path: Path,
                               feature_image: Path | None,
                               feature_abi_report: Path | None,
                               feature_metadata: Path | None) -> dict:
    if selection.get("schema") != 1 or selection.get("status") != "HUMAN_ATTESTED_RUNTIME_MODULE_SELECTION":
        raise ValueError("runtime selection record is not human-attested")
    build = stock.get("build")
    if build not in ("OS4.0.6.0.XBLCNXM", "OS4.0.8.0.XBLCNXM"):
        raise ValueError("unsupported runtime-selected build")
    scope = "OS406" if build == "OS4.0.6.0.XBLCNXM" else "OS408"
    expected = {
        "device": "pandora",
        "stock_build": stock.get("build"),
        "stock_input_sha256": stock.get("ota_source_id"),
        "kernel_release": stock.get("uname"),
        "candidate_gki_commit": gki.get("candidate_commit"),
        "compatibility_kind": "PANDORA_RUST_BINDER_EEXIST_SHIM",
        "compatibility_patch_sha256": "5aab8a0a41369829707d6ea5ade437bc91a75dda4a5ac1fb6b1cb60158bef5ee",
        "gate_scope": f"EXACT_{scope}_EEXIST_RUNTIME_SELECTED_MODULE_GRAPH",
        "safe_to_flash": False,
        "persistent_install_verified": False,
        "lkg_promotion": False,
    }
    for key, value in expected.items():
        if selection.get(key) != value:
            raise ValueError("runtime selection identity mismatch: " + key)
    if feature_metadata is None:
        raise ValueError("runtime selection requires feature build metadata")
    feature_meta = dict(line.split("=", 1) for line in feature_metadata.read_text().splitlines()
                        if "=" in line)
    if feature_meta.get("PANDORA_RUST_BINDER_EEXIST_SHIM") != "1":
        raise ValueError("feature metadata does not enable verified EEXIST shim")
    if feature_meta.get("COMPATIBILITY_BASELINE_KIND") != selection["compatibility_kind"]:
        raise ValueError("feature metadata compatibility kind drift")
    if feature_meta.get("COMPATIBILITY_PATCH_SHA256") != selection["compatibility_patch_sha256"]:
        raise ValueError("feature metadata compatibility patch drift")
    if feature_meta.get("SOURCE_COMMIT") != gki.get("candidate_commit"):
        raise ValueError("feature metadata source commit drift")
    if feature_meta.get("SYSTEM_BUILD") != stock.get("build"):
        raise ValueError("feature metadata stock build drift")
    if feature_meta.get("KERNEL_RELEASE") != stock.get("uname"):
        raise ValueError("feature metadata kernel release drift")

    runtime = selection.get("runtime")
    if not isinstance(runtime, dict):
        raise ValueError("runtime selection missing runtime object")
    required_runtime = {
        "boot_completed": True,
        "binder_impl": "c",
        "binder_active_impl": "c",
        "rust_binder_sysfs": "ABSENT",
        "rust_binder_proc_modules": "ABSENT",
        "kernelsu_lkm_proc_modules": "ABSENT",
        "root_context": "u:r:ksu:s0",
        "active_lsm_contains_baseband_guard": True,
    }
    for key, value in required_runtime.items():
        if runtime.get(key) != value:
            raise ValueError("runtime selection missing direct runtime proof: " + key)
    if runtime.get("loaded_required_modules") != ["node_cache", "zram", "zsmalloc"]:
        raise ValueError("runtime selection required module list drift")

    workflow = selection.get("standard_workflow")
    if not isinstance(workflow, dict):
        raise ValueError("runtime selection missing standard workflow identity")
    for key in ("image_sha256", "module_symvers_sha256", "fastboot_boot_sha256"):
        if not HEX64.fullmatch(workflow.get(key, "")):
            raise ValueError("runtime selection invalid workflow hash: " + key)
    if scope == "OS408":
        pinned = {"run_number":43,"run_id":46160899301,"artifact_id":15270710215,"image_sha256":"8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5","module_symvers_sha256":"e1058b486b6ecc26b0f7a0df49845868843fd63941153726a9d2d2f7d4650b2e","fastboot_boot_sha256":"05d143ebf7808ba24accdbc2a16e52756dedc1c13673d0b5d610260326e901b5","boot_v4_audit":"PASS"}
        if workflow != pinned or stock.get("ota_source_id") != "957ea67209374ce18465859bd5088bcb382b7518fd809cb30cfdfb3b636541a9" or stock.get("uname") != "6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k" or gki.get("candidate_commit") != "b1d12d482d767c50cb792d988e4479d3f75c342a":
            raise ValueError("OS408 exact source identity drift")
        if selection.get("provenance") != "USER_ATTESTATION_NOT_REMOTE_HARDWARE_PROOF":
            raise ValueError("OS408 evidence provenance drift")
        if runtime.get("slot") != "_a" or runtime.get("module_loading_enabled") is not True:
            raise ValueError("OS408 observed runtime drift")
        if selection.get("module_identity_evidence") != {"evidence_sha256":"15bc3d7aceac99b4031228cbe5b4576a57a2ecd2b259ade4e0dffc5efe638a10","evidence_kind":"USER_REPORTED_ADB_TRANSCRIPT_NORMALIZED_READ_ONLY","same_stock_build":True,"selected_modules":{"node_cache":{"module_sha256":"bc78bab29b624743419e5a3d7f7f8586dc9f30d682cf3a65608c79601b7ddefd","runtime_note_sha256":"24755a08ebe111a8c8b0bbf30e25a6b32c2a0527654efb68109265bd36ef2b02"},"zram":{"module_sha256":"6737e77c46b0a5a998adf552c42191e97068c393c506d83679d24c320f13d166","runtime_note_sha256":"e6c5c0c4c3cfa4ad9f5ea4828391459b3c556dc80a77fd9bd005df2699dc0280"},"zsmalloc":{"module_sha256":"350f7127f0a8cda912eea8dfe6d93dbf30e5b31832969aa44ee6161424eaed3e","runtime_note_sha256":"531fad7a1fd7fa95976ea97c2cd9c402e63f578d6b0d19266b1545f547a62035"}},"evidence_path":".github/config/ota-verified/OS4.0.8.0.XBLCNXM/run43-runtime-observations.txt"}:
            raise ValueError("OS408 exact runtime fingerprints drift")
        if selection.get("suppressed_modules") != {"rust_binder":{"module_sha256":"ea5a84225ce1af3c8af7effed891aa91ed879a9d85780d40a31aa79d3fbcd34c","mechanism":"EXACT_EEXIST_AFTER_BLACKLIST_BEFORE_MODVERSION","required_runtime_parameter":"pandora_rust_binder_eexist=1","replacement_runtime":"C_BINDER_DIRECTLY_OBSERVED"}}:
            raise ValueError("OS408 suppression identity drift")
        if selection.get("equivalent_provider_overlaps") != [{"consumer":"system_dlkm/lib/modules/6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k/kernel/net/9p/9pnet.ko","symbol":"netfs_write_subrequest_terminated","expected_crc":"0xce8adb59","vmlinux_crc":"0xce8adb59","oem_provider":"system_dlkm/lib/modules/6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k/kernel/fs/netfs/netfs.ko","oem_provider_crc":"0xce8adb59","justification":"EXACT_FEATURE_IMAGE_BOOTED_AND_ALL_PROVIDER_CRCS_MATCH"}]:
            raise ValueError("OS408 exact overlap drift")
    if workflow.get("boot_v4_audit") != "PASS" or workflow.get("run_id") != (45047763911 if scope == "OS406" else 46160899301):
        raise ValueError("runtime selection workflow attestation drift")
    if sha(symvers_path.read_bytes()) != workflow["module_symvers_sha256"]:
        raise ValueError("runtime-selected Module.symvers does not match attested standard workflow")

    if feature_image is None or feature_abi_report is None:
        raise ValueError("runtime selection requires feature Image and feature ABI report")
    feature_image_sha = sha(feature_image.read_bytes())
    if feature_image_sha != workflow["image_sha256"]:
        raise ValueError("runtime-selected feature Image hash mismatch")
    if feature_meta.get("IMAGE_SHA256") != feature_image_sha:
        raise ValueError("feature metadata Image hash mismatch")
    if feature_meta.get("SYMVERS_SHA256") != workflow["module_symvers_sha256"]:
        raise ValueError("feature metadata Module.symvers hash mismatch")
    if stock["uname"].encode("ascii") not in feature_image.read_bytes():
        raise ValueError("runtime-selected feature Image missing stock uname marker")
    abi = json.loads(feature_abi_report.read_text(encoding="utf-8"))
    if (abi.get("gate") != "PASS" or abi.get("missing_or_crc_changed_total") != 0
            or abi.get("feature_symvers_sha256") != workflow["module_symvers_sha256"]
            or abi.get("build") != stock.get("build")
            or abi.get("kernel_release") != stock.get("uname")
            or abi.get("source_commit") != gki.get("candidate_commit")):
        raise ValueError("runtime-selected feature ABI report does not certify this Image/Symvers source")

    identities = selection.get("module_identity_evidence")
    if not isinstance(identities, dict) or identities.get("same_stock_build") is not True:
        raise ValueError("runtime module identity evidence missing")
    if not HEX64.fullmatch(identities.get("evidence_sha256", "")):
        raise ValueError("runtime module identity evidence hash invalid")
    selected = identities.get("selected_modules")
    if not isinstance(selected, dict) or set(selected) != {"node_cache", "zram", "zsmalloc"}:
        raise ValueError("runtime selected module set must be exact")
    for name, item in selected.items():
        if not isinstance(item, dict):
            raise ValueError("runtime selected module record invalid: " + name)
        if not HEX64.fullmatch(item.get("module_sha256", "")):
            raise ValueError("runtime selected module binary hash invalid: " + name)
        if not HEX64.fullmatch(item.get("runtime_note_sha256", "")):
            raise ValueError("runtime selected module note hash invalid: " + name)

    suppressed = selection.get("suppressed_modules")
    if not isinstance(suppressed, dict) or set(suppressed) != {"rust_binder"}:
        raise ValueError("runtime suppressed module set must contain only rust_binder")
    rust = suppressed["rust_binder"]
    if (not HEX64.fullmatch(rust.get("module_sha256", ""))
            or rust.get("mechanism") != "EXACT_EEXIST_AFTER_BLACKLIST_BEFORE_MODVERSION"
            or rust.get("required_runtime_parameter") != "pandora_rust_binder_eexist=1"
            or rust.get("replacement_runtime") != "C_BINDER_DIRECTLY_OBSERVED"):
        raise ValueError("runtime rust_binder suppression contract drift")

    overlaps = selection.get("equivalent_provider_overlaps")
    if not isinstance(overlaps, list) or len(overlaps) != 1:
        raise ValueError("runtime equivalent provider overlap set must be exact")
    seen = set()
    for item in overlaps:
        if not isinstance(item, dict):
            raise ValueError("runtime equivalent provider overlap must be an object")
        required = {
            "consumer", "symbol", "expected_crc", "vmlinux_crc",
            "oem_provider", "oem_provider_crc", "justification",
        }
        if set(item) != required:
            raise ValueError("runtime equivalent provider overlap schema drift")
        key = (item["consumer"], item["symbol"], item["oem_provider"])
        if key in seen:
            raise ValueError("duplicate runtime equivalent provider overlap")
        seen.add(key)
        if (not isinstance(item["consumer"], str)
                or not isinstance(item["oem_provider"], str)
                or not SYMBOL.fullmatch(item["symbol"])):
            raise ValueError("invalid runtime equivalent provider overlap identity")
        for field in ("expected_crc", "vmlinux_crc", "oem_provider_crc"):
            if not re.fullmatch(r"0x[0-9a-f]{8}", item[field]):
                raise ValueError("invalid runtime equivalent provider overlap CRC: " + field)
        if not (item["expected_crc"] == item["vmlinux_crc"] == item["oem_provider_crc"]):
            raise ValueError("runtime equivalent provider overlap CRCs are not identical")
        if item["justification"] != "EXACT_FEATURE_IMAGE_BOOTED_AND_ALL_PROVIDER_CRCS_MATCH":
            raise ValueError("runtime equivalent provider overlap justification drift")
    return selection


def resolve_runtime_equivalent_overlap(selection: dict, consumer: str, symbol: str,
                                       expected_crc: int, vmlinux_crc: int,
                                       candidates: list[tuple[str, int]]) -> dict | None:
    """Accept only an exact, pre-attested same-CRC vmlinux/OEM overlap.

    This is deliberately narrower than a generic "same CRC is safe" rule:
    consumer path, symbol, provider path and all three CRCs must match the
    version-scoped runtime record exactly.
    """
    if len(candidates) != 1:
        return None
    provider, provider_crc = candidates[0]
    if not (expected_crc == vmlinux_crc == provider_crc):
        return None
    observed = {
        "consumer": consumer,
        "symbol": symbol,
        "expected_crc": f"0x{expected_crc:08x}",
        "vmlinux_crc": f"0x{vmlinux_crc:08x}",
        "oem_provider": provider,
        "oem_provider_crc": f"0x{provider_crc:08x}",
        "justification": "EXACT_FEATURE_IMAGE_BOOTED_AND_ALL_PROVIDER_CRCS_MATCH",
    }
    matches = [item for item in selection.get("equivalent_provider_overlaps", [])
               if item == observed]
    if len(matches) != 1:
        return None
    return observed


def apply_runtime_module_selection(records: list[dict], selection: dict,
                                   report: dict) -> list[dict]:
    selected = selection["module_identity_evidence"]["selected_modules"]
    suppressed = selection["suppressed_modules"]
    runtime_inactive_modules = []
    runtime_suppressed_modules = []
    runtime_selected_modules = {}

    for module_name, evidence in selected.items():
        matches = [x for x in records
                   if x["module_name"] == module_name
                   and x["sha256"] == evidence["module_sha256"]]
        if len(matches) != 1:
            raise ValueError("runtime-selected module binary not unique: " + module_name)
        match = matches[0]
        if match["note_sha256"] != evidence["runtime_note_sha256"]:
            raise ValueError("runtime-selected GNU Note mismatch: " + module_name)
        runtime_selected_modules[module_name] = {
            "path": match["path"],
            "sha256": match["sha256"],
            "note_sha256": match["note_sha256"],
        }

    rust_evidence = suppressed["rust_binder"]
    rust_matches = [x for x in records
                    if x["module_name"] == "rust_binder"
                    and x["sha256"] == rust_evidence["module_sha256"]]
    if len(rust_matches) != 1:
        raise ValueError("attested rust_binder binary is not unique in OEM inventory")
    if report.get("stock_rust_binder_sha256") != rust_evidence["module_sha256"]:
        raise ValueError("runtime rust_binder suppression binary differs from stock audit")

    active = []
    for record in records:
        module_name = record["module_name"]
        if module_name == "rust_binder":
            if record["sha256"] != rust_evidence["module_sha256"]:
                raise ValueError("unexpected second rust_binder binary in runtime graph")
            runtime_suppressed_modules.append({
                "path": record["path"],
                "module_name": module_name,
                "sha256": record["sha256"],
                "imports": len(record["imported"]),
                "reason": rust_evidence["mechanism"],
            })
            continue
        if module_name in selected and record["sha256"] != selected[module_name]["module_sha256"]:
            runtime_inactive_modules.append({
                "path": record["path"],
                "module_name": module_name,
                "sha256": record["sha256"],
                "reason": "SAME_MODULE_NAME_DIFFERENT_BINARY_NOT_SELECTED_BY_RUNTIME_NOTE",
            })
            continue
        active.append(record)

    report["runtime_selection_status"] = "APPLIED_FAIL_CLOSED"
    report["runtime_selected_modules"] = runtime_selected_modules
    report["runtime_inactive_duplicate_modules"] = runtime_inactive_modules
    report["runtime_suppressed_modules"] = runtime_suppressed_modules
    report["runtime_selection_scope"] = selection["gate_scope"]
    report["runtime_selection_workflow_run_id"] = selection["standard_workflow"]["run_id"]
    report["runtime_selection_feature_image_sha256"] = selection["standard_workflow"]["image_sha256"]
    return active


def unpack_module(data: bytes, name: str) -> bytes:
    if name.endswith(".xz"):
        data = lzma.decompress(data, format=lzma.FORMAT_XZ, memlimit=250 * 1024 * 1024)
    elif name.endswith(".gz"):
        import gzip
        data = gzip.decompress(data)
    elif name.endswith(".zst"):
        proc = subprocess.run(["zstd", "-q", "-d", "-c", "--"], input=data,
                              capture_output=True, check=False)
        if proc.returncode:
            raise ValueError("zstd decompression failed")
        data = proc.stdout
    if len(data) > MAX_MODULE:
        raise ValueError("decompressed .ko exceeds 40 MiB")
    return data


def elf_sections(data: bytes) -> dict[str, bytes]:
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("requires ELF64 little-endian kernel module")
    fields = ELF64_HDR.unpack_from(data)
    e_machine, off, entsize, count, stridx = fields[2], fields[6], fields[11], fields[12], fields[13]
    if e_machine != 183 or entsize != 64 or count < 1 or count > 4096 or stridx >= count:
        raise ValueError("unexpected ELF arm64 section header")
    if off + count * entsize > len(data):
        raise ValueError("truncated section header table")
    sections = [SHDR.unpack_from(data, off + i * entsize) for i in range(count)]
    def block(header):
        offset, length = header[4], header[5]
        if offset + length > len(data):
            raise ValueError("section extends past end of ELF")
        return data[offset:offset+length]
    names = block(sections[stridx])
    result = {}
    for h in sections:
        name_off = h[0]
        if name_off >= len(names):
            raise ValueError("bad ELF string table index")
        end = names.find(b"\0", name_off)
        if end < 0:
            raise ValueError("unterminated ELF section name")
        name = names[name_off:end].decode("ascii", "strict")
        if name in result:
            raise ValueError("duplicate ELF section")
        if h[1] != 8:  # SHT_NOBITS doesn't occupy file bytes
            result[name] = block(h)
    return result


def imported_versions(sections: dict[str, bytes]) -> dict[str, int]:
    found = {}
    if "__versions" in sections:
        data = sections["__versions"]
        if len(data) % 64:
            raise ValueError("basic modversions records not 64 bytes")
        for off in range(0, len(data), 64):
            crc = struct.unpack_from("<I", data, off)[0]
            name = data[off+8:off+64].split(b"\0", 1)[0].decode("ascii", "strict")
            if not SYMBOL.fullmatch(name) or name in found:
                raise ValueError("invalid or duplicate basic CRC symbol")
            found[name] = crc
    if "__version_ext_names" in sections or "__version_ext_crcs" in sections:
        if "__version_ext_names" not in sections or "__version_ext_crcs" not in sections:
            raise ValueError("incomplete extended modversions sections")
        names = sections["__version_ext_names"]
        raw = sections["__version_ext_crcs"]
        if not names.endswith(b"\0") or len(raw) % 4:
            raise ValueError("invalid extended modversions data")
        # The extended names section may include NUL alignment padding after
        # its final terminated name. Padding is not a phantom CRC symbol.
        unpadded = names.rstrip(b"\0")
        padding = len(names) - len(unpadded)
        if not unpadded or not 1 <= padding <= 8:
            raise ValueError("invalid extended modversions names padding")
        fields = unpadded.split(b"\0")
        if not all(fields):
            raise ValueError("empty extended CRC symbol")
        keys = [n.decode("ascii", "strict") for n in fields]
        if len(keys) != len(raw) // 4:
            raise ValueError("extended names and CRC counts differ")
        ext_seen = set()
        for i, name in enumerate(keys):
            if not SYMBOL.fullmatch(name) or name in ext_seen:
                raise ValueError("invalid or duplicate extended CRC symbol")
            ext_seen.add(name)
            crc = struct.unpack_from("<I", raw, i * 4)[0]
            # Linux may include the same symbol in both basic and extended
            # tables. Accept it only if its CRC is byte-for-byte identical.
            if name in found and found[name] != crc:
                raise ValueError("conflicting basic/extended CRC for " + name)
            found[name] = crc
    if not found:
        raise ValueError("module has no basic or extended modversions")
    return found


def module_vermagic(sections: dict[str, bytes]) -> str:
    for field in sections.get(".modinfo", b"").split(b"\0"):
        if field.startswith(b"vermagic="):
            return field[len(b"vermagic="):].decode("ascii", "strict").split(" ", 1)[0]
    raise ValueError("module has no vermagic")


def symvers(path: Path) -> dict[str, int]:
    result = {}
    for line in path.read_text().splitlines():
        row = line.split()
        if len(row) < 4:
            raise ValueError("malformed Module.symvers line")
        crc, name, provider = row[:3]
        if provider != "vmlinux":
            continue  # Core-kernel ABI only; external module providers need separate proof
        if not re.fullmatch(r"0x[0-9a-fA-F]{8}", crc) or not SYMBOL.fullmatch(name):
            raise ValueError("bad kernel export CRC")
        value = int(crc, 16)
        if name in result and result[name] != value:
            raise ValueError("duplicate vmlinux export")
        result[name] = value
    if len(result) < 100:
        raise ValueError("too few GKI kernel exports")
    return result



# ELF symbol descriptors for exported module CRCs (separate from import CRC tables).
SYMENT = struct.Struct("<IBBHQQ")
STRICT_SHORT_VERMAGIC = re.compile(
    r"^([0-9]+\.[0-9]+\.[0-9]+-android[0-9]+-[0-9]+)-g[0-9a-f]+-abogki[0-9]+(-4k)$"
)


def compatible_vermagic(module_release: str, full_release: str) -> str:
    """Return exact/stock-short form; never accept an arbitrary KMI prefix."""
    if module_release == full_release:
        return "exact"
    match = STRICT_SHORT_VERMAGIC.fullmatch(full_release)
    if match and module_release == match.group(1) + match.group(2):
        return "stock_short"
    raise ValueError("vermagic mismatch: " + module_release)


def module_export_crcs(data: bytes) -> dict[str, int]:
    """Read __ksymtab symbol exports and their actual __kcrctab CRC bytes.

    The ELF symbol __crc_<name> st_value is the relative offset into
    the named __kcrctab section for ET_REL modules. Never derive a
    provider's CRC from a consumer's expected CRC or a symbol name.
    """
    fields = ELF64_HDR.unpack_from(data)
    offset, entsize, count = fields[6], fields[11], fields[12]
    if data[:4] != b"\x7fELF" or data[4:6] != b"\x02\x01" or fields[1] != 1:
        raise ValueError("module provider must be ELF64 arm64 ET_REL")
    if entsize != 64 or count < 1 or count > 4096 or offset + count * entsize > len(data):
        raise ValueError("invalid provider section headers")
    headers = [SHDR.unpack_from(data, offset + i * entsize) for i in range(count)]
    symbol_tables = [h for h in headers if h[1] == 2]  # SHT_SYMTAB
    if not symbol_tables:
        if any(name.startswith("__ksymtab") for name in elf_sections(data)):
            raise ValueError("export sections without ELF symbol table")
        return {}
    if len(symbol_tables) != 1:
        raise ValueError("ambiguous ELF symbol table")
    table = symbol_tables[0]
    if table[9] != SYMENT.size or table[5] % SYMENT.size or table[6] >= count:
        raise ValueError("invalid ELF symbol entries")
    strings = headers[table[6]]
    if strings[1] != 3 or strings[4] + strings[5] > len(data):  # SHT_STRTAB
        raise ValueError("bad ELF symbol string table")
    names = data[strings[4]:strings[4]+strings[5]]
    if table[4] + table[5] > len(data):
        raise ValueError("bad ELF symbol table bounds")
    # Find section names through the validated ELF section header index.
    str_header = headers[fields[13]]
    shnames = data[str_header[4]:str_header[4] + str_header[5]]
    exports: set[str] = set()
    crc_locations: dict[str, tuple[int, int]] = {}
    for off in range(table[4], table[4] + table[5], SYMENT.size):
        name_offset, info, _other, index, value, _size = SYMENT.unpack_from(data, off)
        if index == 0 or name_offset >= len(names):
            continue
        end = names.find(b"\0", name_offset)
        if end < 0:
            raise ValueError("unterminated ELF symbol name")
        identifier = names[name_offset:end].decode("ascii", "strict")
        if info & 0xf == 3:  # STT_SECTION, not an actual exported function
            continue
        if identifier.startswith("__ksymtab_"):
            symbol = identifier[len("__ksymtab_"):]
            if symbol in ("gpl", "strings", "unused", "unused_gpl", "unused_gpl_future"):
                continue
            if not SYMBOL.fullmatch(symbol) or symbol in exports:
                raise ValueError("invalid or duplicate OEM provider export")
            exports.add(symbol)
        elif identifier.startswith("__crc_"):
            symbol = identifier[len("__crc_"):]
            if not SYMBOL.fullmatch(symbol) or symbol in crc_locations:
                raise ValueError("duplicate or invalid OEM provider CRC symbol")
            if index >= count or headers[index][1] != 1:
                raise ValueError("provider CRC must reside in a file-backed section")
            h = headers[index]
            if h[0] >= len(shnames):
                raise ValueError("invalid provider CRC section name")
            section_name = shnames[h[0]:shnames.find(b"\0", h[0])].decode("ascii", "strict")
            if not section_name.startswith("__kcrctab") or value + 4 > h[5]:
                raise ValueError("provider CRC not in __kcrctab bounds")
            crc_locations[symbol] = (h[4] + value, index)
    resolved = {}
    for symbol in exports:
        if symbol not in crc_locations:
            raise ValueError("missing provider CRC for " + symbol)
        crc_off, _index = crc_locations[symbol]
        if crc_off + 4 > len(data):
            raise ValueError("truncated provider CRC")
        resolved[symbol] = struct.unpack_from("<I", data, crc_off)[0]
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stock-zip", type=Path, required=True)
    parser.add_argument("--stock-report", type=Path, required=True)
    parser.add_argument("--candidate-report", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--symvers", type=Path, required=True)
    parser.add_argument("--runtime-selection", type=Path)
    parser.add_argument("--feature-image", type=Path)
    parser.add_argument("--feature-abi-report", type=Path)
    parser.add_argument("--feature-metadata", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    report = {"schema": 1, "gate": "BLOCKED", "eligible_for_fastboot_boot": False,
              "flashable": False, "lkg_unchanged": True, "failed_modules": [],
              "unresolved_kernel_imports": [], "crc_mismatches": [],
              "reason": "unverified"}
    try:
        stock = json.loads(a.stock_report.read_text())
        gki = json.loads(a.candidate_report.read_text())
        metadata = dict(line.split("=", 1) for line in a.metadata.read_text().splitlines() if "=" in line)
        if stock.get("status") != "NEW_OTA_CANDIDATE" or stock.get("source_provenance") != "BOOT_KERNEL_MARKER_AND_README_AGREE":
            raise ValueError("stock OTA not independently identity-marked")
        if not stock.get("kernel_marker_verified") or stock.get("header_version") != 4:
            raise ValueError("stock boot has no recognized kernel marker / v4 header")
        if gki.get("ota_source_id") != stock.get("ota_source_id") or metadata.get("STOCK_INPUT_SHA256") != stock.get("ota_source_id"):
            raise ValueError("stock and GKI build input provenance mismatch")
        if metadata.get("SOURCE_GKI_COMMIT") != gki.get("candidate_commit"):
            raise ValueError("GKI source commit differs from compiled candidate")
        if metadata.get("STOCK_BUILD") != stock.get("build") or metadata.get("STOCK_KMI") != stock.get("kmi"):
            raise ValueError("GKI candidate metadata not from matching OTA")
        release = metadata.get("KERNEL_RELEASE", "")
        if not release or release != stock.get("uname"):
            raise ValueError("GKI candidate kernel release does not equal OEM module vermagic release")
        runtime_selection = load_runtime_selection(a.runtime_selection)
        if runtime_selection is not None:
            validate_runtime_selection(
                runtime_selection, stock, gki, a.symvers,
                a.feature_image, a.feature_abi_report, a.feature_metadata)
        exports = symvers(a.symvers)
        if sha(a.stock_zip.read_bytes()) != stock.get("ota_source_id"):
            raise ValueError("stock zip bytes changed after initial audit")
        with zipfile.ZipFile(a.stock_zip) as stock_zip:
            oem_members = [i for i in stock_zip.infolist() if i.filename.rsplit("/", 1)[-1] == "oem-modules.zip"]
            count_member = [i for i in stock_zip.infolist() if i.filename.rsplit("/", 1)[-1] == "oem-modules-count.txt"]
            if len(oem_members) != 1 or len(count_member) != 1:
                raise ValueError("new OTA must contain OEM/GKI modules and count manifest")
            if oem_members[0].file_size > MAX_COMPRESSED_ARCHIVE:
                raise ValueError("OEM module archive oversized")
            wanted_count = int(stock_zip.read(count_member[0]).decode("ascii", "strict").strip().split("=", 1)[1])
            raw = stock_zip.read(oem_members[0])
            vendor_boot_entries = [i for i in stock_zip.infolist()
                                   if i.filename == "vendor_boot.img" and not i.is_dir()]
            if len(vendor_boot_entries) != 1 or vendor_boot_entries[0].file_size > 128 * 1024 * 1024:
                raise ValueError("missing, duplicate or oversized stock vendor_boot.img")
            vendor_boot_bytes = stock_zip.read(vendor_boot_entries[0])
            early_modules = extract_vendor_boot_modules(vendor_boot_bytes)
            if not (1 <= wanted_count <= MAX_MODULES):
                raise ValueError("invalid OEM modules manifest count")
        import io
        with zipfile.ZipFile(io.BytesIO(raw)) as oem_zip:
            files = [i for i in oem_zip.infolist() if not i.is_dir() and KO_NAME.search(i.filename)]
            if len(files) != wanted_count:
                raise ValueError("OEM module inventory incomplete or count mismatch")
            # First parse every module: complete provider inventory BEFORE resolving
            # any consumer. This handles modules regardless of ZIP ordering.
            records = []
            providers = {}
            short_vermagic_modules = 0
            full_vermagic_modules = 0
            dlkm_bytes_sha256 = set()
            early_byte_identical_aliases = 0
            early_accepted_modules = 0
            early_import_count = 0
            for member in files:
                name = member.filename
                try:
                    if ".." in name.split("/") or member.file_size > MAX_MODULE:
                        raise ValueError("unsafe OEM module entry")
                    data = unpack_module(oem_zip.read(member), name)
                    dlkm_bytes_sha256.add(sha(data))
                    sections = elf_sections(data)
                    mode = compatible_vermagic(module_vermagic(sections), release)
                    if mode == "stock_short":
                        short_vermagic_modules += 1
                    else:
                        full_vermagic_modules += 1
                    imported = imported_versions(sections)
                    provided = module_export_crcs(data)
                    if name.rsplit("/", 1)[-1] == "rust_binder.ko":
                        if "stock_rust_binder_sha256" in report:
                            raise ValueError("duplicate independent stock rust_binder.ko")
                        fields = [x[len(b"scmversion="):] for x in
                                  sections.get(".modinfo", b"").split(b"\0")
                                  if x.startswith(b"scmversion=")]
                        if len(fields) > 1:
                            raise ValueError("ambiguous Rust Binder scmversion field")
                        revision = fields[0].decode("ascii", "strict") if fields else ""
                        if revision and not re.fullmatch(r"g?[0-9a-f]{12,40}", revision):
                            raise ValueError("invalid Rust Binder source revision marker")
                        report["stock_rust_binder_sha256"] = sha(data)
                        report["stock_rust_binder_scmversion"] = revision or "NOT_RECORDED"
                        report["stock_rust_binder_imports"] = len(imported)
                    identity = module_identity(name, data, sections)
                    identity.update(imported=imported, provided=provided)
                    records.append(identity)
                except Exception as exc:
                    report["failed_modules"].append({"name": name, "reason": str(exc)[:180]})
            # The stock vendor_boot (same SHA-bound OTA archive) carries early
            # provider modules that do NOT occur in vendor/system DLKM ZIP.
            # Only byte-identical binaries are provable aliases; no filename- or
            # matching-CRC shortcut may silently collapse different modules.
            for path, data in early_modules:
                name = "vendor_boot/" + path
                if sha(data) in dlkm_bytes_sha256:
                    early_byte_identical_aliases += 1
                    continue
                try:
                    if not 64 <= len(data) <= MAX_MODULE:
                        raise ValueError("invalid early module size")
                    sections = elf_sections(data)
                    mode = compatible_vermagic(module_vermagic(sections), release)
                    if mode == "stock_short":
                        short_vermagic_modules += 1
                    else:
                        full_vermagic_modules += 1
                    imported = imported_versions(sections)
                    provided = module_export_crcs(data)
                    identity = module_identity(name, data, sections)
                    identity.update(imported=imported, provided=provided)
                    records.append(identity)
                    early_accepted_modules += 1
                    early_import_count += len(imported)
                except Exception as exc:
                    report["failed_modules"].append({"name": name, "reason": str(exc)[:180]})
            inventory_imports_before_runtime_selection = sum(len(x["imported"]) for x in records)
            if runtime_selection is not None:
                records = apply_runtime_module_selection(records, runtime_selection, report)

            providers = {}
            for record in records:
                for symbol, crc in record["provided"].items():
                    providers.setdefault(symbol, []).append((record["path"], crc))

            total_imports = 0
            core_imports = 0
            oem_imports = 0
            ambiguous = []
            ambiguous_details = []
            ambiguous_same_crc = 0
            ambiguous_split_crc = 0
            runtime_equivalent_overlaps = []
            dependencies = {}
            for record in records:
                name = record["path"]
                imported = record["imported"]
                total_imports += len(imported)
                for symbol, expected_crc in imported.items():
                    candidates = providers.get(symbol, [])
                    if symbol in exports:
                        # Duplicate vmlinux/OEM providers remain ambiguous by default.
                        # The exact OS4.0.6 runtime-selected graph has one observed
                        # overlap whose consumer/provider paths and all CRCs are pinned.
                        if candidates:
                            overlap = (resolve_runtime_equivalent_overlap(
                                runtime_selection, name, symbol, expected_crc,
                                exports[symbol], candidates)
                                if runtime_selection is not None else None)
                            if overlap is not None:
                                runtime_equivalent_overlaps.append(overlap)
                                core_imports += 1
                                continue
                            ambiguous.append(f"{name}:{symbol}:vmlinux+OEM")
                            if len(ambiguous_details) < 50:
                                ambiguous_details.append({
                                    "consumer": name,
                                    "symbol": symbol,
                                    "expected_crc": f"0x{expected_crc:08x}",
                                    "vmlinux_crc": f"0x{exports[symbol]:08x}",
                                    "providers": [{
                                        "module": provider,
                                        "actual_crc": f"0x{crc:08x}",
                                        "crc_matches": crc == expected_crc,
                                    } for provider, crc in candidates[:12]],
                                    "provider_crc_variants": len({crc for _provider, crc in candidates}),
                                    "kind": "vmlinux+OEM",
                                })
                            continue
                        core_imports += 1
                        if exports[symbol] != expected_crc:
                            report["crc_mismatches"].append(f"{name}:{symbol}:vmlinux")
                    elif len(candidates) == 1:
                        provider, crc = candidates[0]
                        if provider == name:
                            ambiguous.append(f"{name}:{symbol}:self-provider")
                            continue
                        oem_imports += 1
                        edge = provider + " -> " + name
                        dependencies[edge] = dependencies.get(edge, 0) + 1
                        if crc != expected_crc:
                            report["crc_mismatches"].append(f"{name}:{symbol}:{provider}")
                    elif len(candidates) > 1:
                        # A matching CRC proves a *signature*, NOT which of
                        # multiple module binaries the real loader selected.
                        # Never promote or silently choose one provider here.
                        ambiguous.append(f"{name}:{symbol}:multiple-OEM-providers")
                        versions = {crc for _provider, crc in candidates}
                        if len(versions) == 1:
                            ambiguous_same_crc += 1
                        else:
                            ambiguous_split_crc += 1
                        if len(ambiguous_details) < 50:
                            ambiguous_details.append({
                                "consumer": name, "symbol": symbol,
                                "expected_crc": f"0x{expected_crc:08x}",
                                "providers": [{"module": provider,
                                               "actual_crc": f"0x{crc:08x}",
                                               "crc_matches": crc == expected_crc}
                                              for provider, crc in candidates[:12]],
                                "provider_crc_variants": len(versions)
                            })
                    else:
                        report["unresolved_kernel_imports"].append(f"{name}:{symbol}")
            if runtime_selection is not None:
                expected_overlaps = runtime_selection.get("equivalent_provider_overlaps", [])
                if len(runtime_equivalent_overlaps) != len(expected_overlaps):
                    raise ValueError("runtime equivalent provider overlap evidence was not fully consumed")
                if {json.dumps(x, sort_keys=True) for x in runtime_equivalent_overlaps} != {
                        json.dumps(x, sort_keys=True) for x in expected_overlaps}:
                    raise ValueError("runtime equivalent provider overlap identity drift")
            report["runtime_equivalent_provider_overlaps"] = runtime_equivalent_overlaps
            report["ambiguous_providers"] = ambiguous
            report["ambiguous_provider_details"] = ambiguous_details
            report["ambiguous_same_crc"] = ambiguous_same_crc
            report["ambiguous_split_crc"] = ambiguous_split_crc
            report["unresolved_rust_mangled"] = sum(
                symbol.rsplit(":", 1)[-1].startswith("_R")
                for symbol in report["unresolved_kernel_imports"])
            report["unresolved_rust_binder"] = sum(
                "rust_binder.ko:" in symbol
                for symbol in report["unresolved_kernel_imports"])
            report["candidate_rust_mangled_exports"] = sum(
                symbol.startswith("_R") for symbol in exports)
            report["provider_graph_edge_count"] = len(dependencies)
            report["provider_graph_example_edges"] = [
                {"edge": edge, "imports": count}
                for edge, count in list(sorted(dependencies.items()))[:40]
            ]
        report.update(stock_build=stock["build"], stock_input_sha256=stock["ota_source_id"],
                      candidate_commit=gki["candidate_commit"], kernel_release=release,
                      module_count=len(files), imports_checked=total_imports,
                      inventory_imports_before_runtime_selection=inventory_imports_before_runtime_selection,
                      vendor_boot_modules_seen=len(early_modules),
                      vendor_boot_modules_in_graph=early_accepted_modules,
                      vendor_boot_identical_dlkm_aliases=early_byte_identical_aliases,
                      vendor_boot_module_imports=early_import_count,
                      core_imports_checked=core_imports, oem_imports_checked=oem_imports,
                      short_vermagic_modules=short_vermagic_modules,
                      full_vermagic_modules=full_vermagic_modules,
                      verified_oem_export_symbols=sum(len(v) for v in providers.values()),
                      vmlinux_exports=len(exports),
                      module_source="SHA_BOUND_DLKM_AND_VENDOR_BOOT_V4")
        if (report["failed_modules"] or report["unresolved_kernel_imports"]
                or report["crc_mismatches"] or report["ambiguous_providers"]
                or total_imports == 0 or core_imports == 0):
            raise ValueError("OEM .ko CRC/vermagic/provider graph has errors or unresolved imports")
        if runtime_selection is not None:
            report.update(
                gate="CRC_VERMAGIC_AND_RUNTIME_SELECTION_MATCH_CANDIDATE",
                eligible_for_fastboot_boot=True,
                eligible_for_persistent_kernel_payload=False,
                formal_oem_gate=("PASS_RUNTIME_SELECTED_EXACT_OS406" if stock["build"] == "OS4.0.6.0.XBLCNXM" else "PASS_RUNTIME_SELECTED_EXACT_OS408"),
                reason=("Static OEM CRC/vermagic graph passes after applying only the exact "
                        f"human-attested {stock['build']} runtime module selection: C Binder replaces "
                        "suppressed rust_binder, and GNU Note identity selects vendor "
                        "node_cache/zram/zsmalloc. Persistent boot equivalence remains a separate gate."),
            )
        else:
            report.update(gate="CRC_AND_VERMAGIC_MATCH_CANDIDATE", eligible_for_fastboot_boot=True,
                          reason="Static module version CRC check passed; OEM boot still needs human fastboot boot and runtime validation")
    except Exception as exc:
        report["reason"] = str(exc)[:300]
        print("::warning::OTA OEM ABI gate BLOCKED: " + report["reason"])
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    print("OTA_OEM_MODULE_GATE=" + report["gate"])
    print("OTA_TEST_BOOT_ELIGIBLE=" + str(report["eligible_for_fastboot_boot"]).lower())
    # A blocked compatibility report is valid evidence; no boot build is allowed.
    return 0


if __name__ == "__main__":
    sys.exit(main())
