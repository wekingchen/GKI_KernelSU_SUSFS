### AnyKernel3 Ramdisk Mod Script
## Xiaomi 17 Pro / pandora / OS4.0.8 / exact run #43

properties() { '
kernel.string=Xiaomi 17 Pro OS4.0.8 / #43 persistent test candidate
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=0
device.name1=pandora
device.name2=
device.name3=
device.name4=
device.name5=
supported.versions=17
supported.patchlevels=
supported.vendorpatchlevels=
'; }

BLOCK=boot;
IS_SLOT_DEVICE=1;
SLOT_SELECT=active;
RAMDISK_COMPRESSION=auto;
PATCH_VBMETA_FLAG=0;
NO_VBMETA_PARTITION_PATCH=1;
NO_MAGISK_CHECK=1;

. tools/ak3-core.sh;

build="$(getprop ro.mi.os.version.incremental 2>/dev/null)"
[ "$build" = "OS4.0.8.0.XBLCNXM" ] || abort "Unsupported OS build: $build"
[ "$(getprop ro.product.device)" = pandora ] || abort "Wrong device"
[ "$SLOT" = _a ] && [ "$(getprop ro.boot.slot_suffix)" = _a ] || abort "Only verified active slot A is supported"
case "$BLOCK" in
  /dev/block/*/boot_a) ;;
  *) abort "Target is not the verified boot_a partition: $BLOCK";;
esac

# Guard the exact audited repack output before the pinned AK3 core can write.
magiskboot() {
  "$BIN/magiskboot" "$@" || return $?
  if [ "$1" = repack ]; then
    [ "$#" -eq 3 ] && [ "$3" = "$AKHOME/boot-new.img" ] || abort "Unexpected repack arguments"
    [ "$(wc -c < "$3" | tr -d ' ')" = 100663296 ] || abort "Repacked size drift"
    actual="$("$BIN/busybox" sha256sum "$3" | awk '{print $1}')"
    [ "$actual" = "73d6c3ebd9670f338ffa4e95527073b2393b2dc7ff272306f1c47ef2db3ed8b5" ] || abort "Repacked boot SHA differs from audited host result"
    ui_print "Repacked boot SHA verified; exact #43 payload."
  fi
  return 0
}

[ "$("$BIN/busybox" sha256sum "$AKHOME/Image" | awk '{print $1}')" = "8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5" ] || abort "Candidate Image hash mismatch"

split_boot;
[ "$(wc -c < "$BOOTIMG" | tr -d ' ')" = 100663296 ] || abort "Unexpected stock boot size"
source_sha="$("$BIN/busybox" sha256sum "$BOOTIMG" | awk '{print $1}')"
[ "$source_sha" = "1b73c648be2797548e9dcda88046be70bd8b023590c54f3dd15c1d6ec28ee82f" ] || abort "Active boot is not the audited stock OS4.0.8 boot_a"
if [ -f "$SPLITIMG/cmdline.txt" ]; then
  current_cmdline="$(cat "$SPLITIMG/cmdline.txt")"
else
  current_cmdline="$(grep '^cmdline=' "$SPLITIMG/header" | cut -d= -f2-)"
fi
[ -z "$current_cmdline" ] || abort "Stock cmdline differs from audit"

# Use the exact token order from the successfully tested fastboot image.
patch_cmdline "pandora_rust_binder_eexist=" "pandora_rust_binder_eexist=1";
patch_cmdline "module_blacklist=" "module_blacklist=kernelsu";
if [ -f "$SPLITIMG/cmdline.txt" ]; then
  final_cmdline="$(cat "$SPLITIMG/cmdline.txt")"
else
  final_cmdline="$(grep '^cmdline=' "$SPLITIMG/header" | cut -d= -f2-)"
fi
[ "$final_cmdline" = "pandora_rust_binder_eexist=1 module_blacklist=kernelsu" ] || abort "Cmdline differs from tested #43"
# No ramdisk/module/vbmeta partition payload is provided.
unset magisk_patched
ui_print "Stock boot SHA verified; #43 persistent test (not LKG)."
flash_boot;
