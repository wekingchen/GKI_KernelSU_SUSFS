import importlib.util
from pathlib import Path
import subprocess
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ak3_package", HERE / "k50pro-package-anykernel.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class InstallerGateTests(unittest.TestCase):
    def run_gate(self, slot="_b", target="/dev/block/sdc72", actual="/dev/block/sdc72",
                 boot="1", device="matisse", release=mod.RELEASE, rom="OS2.0.6.0.ULKCNXM",
                 android="14", size="67108864", home="/tmp/anykernel", fallback="b"):
        gate = mod.INSTALL.split("# AK3 launchers", 1)[1].split("check_hash() {", 1)[0]
        gate = "# AK3 launchers" + gate
        gate = gate.replace('[ -b "$directory/boot$slot" ]', 'true')
        gate = gate.replace('[ -b "$BLOCK" ]', 'true')
        shim = """
BOOTMODE=false
BLOCK=/mock/target
AKHOME="$TEST_HOME"
abort() { echo "$*"; exit 1; }
ui_print() { echo "$*"; }
getprop() {
  case "$1" in
    sys.boot_completed) echo "$TEST_BOOT" ;;
    ro.product.device) echo "$TEST_DEVICE" ;;
    ro.boot.slot_suffix) echo "$TEST_SLOT" ;;
    ro.boot.slot) echo "$TEST_FALLBACK" ;;
    ro.mi.os.version.incremental) echo "$TEST_ROM" ;;
    ro.build.version.release) echo "$TEST_ANDROID" ;;
  esac
}
uname() { echo "$TEST_RELEASE"; }
readlink() { case "$2" in /mock/target) echo "$TEST_ACTUAL";; *) echo "$TEST_TARGET";; esac; }
blockdev() { echo "$TEST_SIZE"; }
"""
        import os
        env = dict(os.environ, TEST_HOME=home, TEST_BOOT=boot, TEST_DEVICE=device,
                   TEST_SLOT=slot, TEST_FALLBACK=fallback, TEST_ROM=rom, TEST_ANDROID=android,
                   TEST_RELEASE=release, TEST_TARGET=target, TEST_ACTUAL=actual, TEST_SIZE=size)
        return subprocess.run(["bash", "-c", shim+gate], capture_output=True, text=True, env=env)

    def test_active_a_and_b_and_slot_fallback(self):
        self.assertEqual(self.run_gate().returncode, 0)
        self.assertEqual(self.run_gate(slot="_a", target="/dev/block/sdc71", actual="/dev/block/sdc71").returncode, 0)
        self.assertEqual(self.run_gate(slot="", fallback="a").returncode, 0)

    def test_rom_release_and_partition_size_not_hardcoded(self):
        result = self.run_gate(rom="OS2.0.7.0.ULKCNXM", android="15",
                               release="5.10.209-android12-9-custom", size="83886080",
                               target="/dev/block/sdd1", actual="/dev/block/sdd1")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("WARNING", result.stdout)

    def test_wrong_device_baseline_slot_target_or_unready_rejected(self):
        for kw in (dict(device="pandora"), dict(release="5.10.210-android12-9-custom"),
                   dict(release="5.10.209-android12-90-custom"), dict(slot="_c"),
                   dict(slot="", fallback=""), dict(actual="/dev/block/sdc71"),
                   dict(boot=""), dict(size="0"), dict(size="bad"),
                   dict(home="/postinstall/tmp/anykernel")):
            with self.subTest(kw=kw):
                self.assertNotEqual(self.run_gate(**kw).returncode, 0)

    def test_integrity_guards_retained(self):
        for needle in ("ro.product.device", "ro.boot.slot_suffix", "slot_select=active",
                       "original_hash", "@IMAGE_SHA@", "Boot readback verified.",
                       'check_hash "$BLOCK" "$original_hash"', 'Boot dump size mismatch'):
            self.assertIn(needle, mod.INSTALL)
        self.assertNotIn("flash_generic", mod.INSTALL)
        self.assertNotIn("write_boot", mod.INSTALL)
        self.assertLess(mod.INSTALL.index('check_hash "$BOOTIMG"'), mod.INSTALL.index("\nflash_boot\n"))
