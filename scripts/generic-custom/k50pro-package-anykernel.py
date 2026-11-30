#!/usr/bin/env python3
"""Device-specific AK3 with active-slot and KMI guards."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

RELEASE = "5.10.209-android12-9-gf0826289c516"

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def require(value, message):
    if not value:
        raise ValueError(message)

INSTALL = r"""### K50 Pro DroidSpaces Full -- active boot slot only
properties() { '
kernel.string=K50 Pro DroidSpaces Full (matisse, active boot slot)
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=0
do.check_boot_version=0
device.name1=matisse
device.name2=
device.name3=
device.name4=
device.name5=
supported.versions=
supported.patchlevels=
supported.vendorpatchlevels=
keycheck.timeout=10
'; }
block=boot
is_slot_device=1
slot_select=active
ramdisk_compression=auto
patch_vbmeta_flag=0
no_magisk_check=1

. tools/ak3-core.sh

# AK3 launchers may not export BOOTMODE; use actual Android state.
ui_print "Checking live Android and active boot target..."
[ "$(getprop sys.boot_completed)" = 1 ] || abort "Android is not fully booted."
case "$AKHOME" in
    /postinstall|/postinstall/*) abort "OTA postinstall mode is not supported." ;;
esac
[ "$(getprop ro.product.device)" = matisse ] || abort "Wrong device: matisse required."
release=$(uname -r)
case "$release" in
    5.10.209-android12-9|5.10.209-android12-9-*|5.10.209-android12-9+*) ;;
    *) abort "Wrong kernel baseline: 5.10.209-android12-9 required." ;;
esac
slot=$(getprop ro.boot.slot_suffix)
if [ -z "$slot" ]; then
    case "$(getprop ro.boot.slot)" in a) slot=_a ;; b) slot=_b ;; esac
fi
case "$slot" in _a|_b) ;; *) abort "Cannot determine active A/B slot." ;; esac
target=""
for directory in /dev/block/by-name /dev/block/bootdevice/by-name; do
    if [ -b "$directory/boot$slot" ]; then
        target=$(readlink -f "$directory/boot$slot") || abort "Cannot resolve active boot."
        break
    fi
done
[ -n "$target" ] && [ -b "$BLOCK" ] || abort "Active boot partition unavailable."
actual=$(readlink -f "$BLOCK") || abort "Cannot resolve installer target."
[ "$actual" = "$target" ] || abort "Installer target does not match active boot slot."
partition_size=$(blockdev --getsize64 "$BLOCK") || abort "Cannot read partition size."
case "$partition_size" in ''|*[!0-9]*) abort "Invalid boot partition size." ;; esac
[ "$partition_size" -gt 0 ] || abort "Invalid boot partition size."
rom=$(getprop ro.mi.os.version.incremental)
android=$(getprop ro.build.version.release)
if [ "$rom" != OS2.0.6.0.ULKCNXM ] || [ "$android" != 14 ] || [ "$release" != 5.10.209-android12-9-gf0826289c516 ]; then
    ui_print "WARNING: ROM/release differs from the real-device validated combination."
    ui_print "Matching kernel baseline is not proof of OEM module compatibility. Keep a current boot backup."
fi
ui_print "Target: boot$slot ($partition_size bytes)"
check_hash() {
    local line
    line=$(sha256sum "$1") || abort "Cannot hash $1"
    [ "@@{line%% *}" = "$2" ] || abort "Checksum mismatch: $1"
}
original_hash=$(sha256sum "$BLOCK") || abort "Cannot hash existing boot."
original_hash="@@{original_hash%% *}"
check_hash "$AKHOME/Image" @IMAGE_SHA@
ui_print "Verified matisse, active boot$slot and payload."
split_boot
[ "$(wc -c < "$BOOTIMG")" = "$partition_size" ] || abort "Boot dump size mismatch."
check_hash "$BOOTIMG" "$original_hash"
check_hash "$BLOCK" "$original_hash"
# Single partition only; keep existing ramdisk, no overlays.
flash_boot
sync || abort "Sync failed; restore the verified active boot backup before reboot."
[ -s "$AKHOME/boot-new.img" ] || abort "Missing repacked boot; restore backup before reboot."
new_size=$(wc -c < "$AKHOME/boot-new.img") || abort "Cannot measure repacked boot."
new_hash=$(sha256sum "$AKHOME/boot-new.img") || abort "Cannot hash repacked boot."
readback=$(head -c "$new_size" "$BLOCK" | sha256sum) || abort "Cannot verify written boot; restore backup before reboot."
[ "@@{readback%% *}" = "@@{new_hash%% *}" ] || abort "Boot readback mismatch; restore backup before reboot."
ui_print "Boot readback verified."
ui_print "K50 Pro installed on active boot$slot only."
ui_print "Keep the pre-install boot$slot backup available for fastboot rollback."
""".replace("@@{", "$"+"{")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("template", type=Path)
    p.add_argument("materials", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    m = a.materials
    exports = json.loads((m/"exports.json").read_text())
    layout = json.loads((m/"layout.json").read_text())
    require(exports["baseline_exports"] == exports["candidate_exports"] == 7171, "Wrong export counts")
    require(not any(exports[k] for k in ("added","removed","changed")), "ABI regression")
    require(layout["result"] == "LAYOUT_MATCH" and len(layout["types"]) == 7 and all(x["pass"] for x in layout["types"].values()), "Layout gate failed")
    manifest = json.loads((m/"kernel-manifest.json").read_text())
    image_sha = sha(m/"Image")
    require(image_sha == manifest["sha256"]["Image"] and sha(m/"Image.gz") == manifest["sha256"]["Image.gz"], "Candidate checksum mismatch")
    install = INSTALL.replace("@IMAGE_SHA@", image_sha)
    require((m/"kernel.release").read_text().strip() == RELEASE, "Wrong release")
    require(not (a.template/"Image").exists(), "Unexpected preexisting AK3 Image")
    require((a.template/"anykernel.sh").is_file() and (a.template/"tools/ak3-core.sh").is_file(), "Missing AK3 scripts")
    require((a.template/"META-INF/com/google/android/update-binary").is_file(), "Missing AK3 backend")
    for item in a.template.iterdir():
        require(item.name in {"Image","anykernel.sh","tools","META-INF","ramdisk","patch","modules","LICENSE","LICENSE.md","README.md","README","version","banner"}, "Unexpected template entry: "+item.name)
    for name in ("ramdisk","patch","modules"):
        folder = a.template/name
        if folder.exists():
            require(all(x.name == "placeholder" for x in folder.rglob("*") if x.is_file()), "Unexpected overlay: "+name)
    for item in a.template.rglob("*"):
        require(not item.is_symlink(), "Symlink in installer template")
    core = (a.template/"tools/ak3-core.sh").read_text()
    require("flash_boot()" in core and "split_boot()" in core and "magiskboot repack" in core and "setup_ak;" in core, "Unexpected AK3 core")
    (a.template/"anykernel.sh").write_text(install)
    shutil.copyfile(m/"Image", a.template/"Image")
    subprocess.run(["bash","-n",str(a.template/"anykernel.sh")],check=True)
    require("flash_generic" not in INSTALL and "write_boot" not in INSTALL, "Unexpected extra write path")
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(a.output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for item in sorted(a.template.rglob("*")):
            if item.is_file():
                z.write(item, item.relative_to(a.template))
    with zipfile.ZipFile(a.output) as z:
        require(z.testzip() is None, "ZIP integrity failure")
        require(hashlib.sha256(z.read("Image")).hexdigest() == image_sha, "Packed Image mismatch")
        require(z.read("anykernel.sh").decode() == install, "Packed script mismatch")
        print("ZIP entries:", *z.namelist(), sep="\n")
    print("EXPERIMENT_ZIP_SHA256="+sha(a.output))
    print("PACKAGING=PASS; BACK UP CURRENT BOOT BEFORE INSTALL")

if __name__ == "__main__":
    main()
