import importlib.util
from pathlib import Path
import subprocess
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ak3_package", HERE / "k50pro-package-anykernel.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class LiveEnvironmentTests(unittest.TestCase):
    def run_gate(self, boot, zygote, secondary, data_ok=True, postinstall=False):
        gate = mod.INSTALL.split("# AK3 launchers", 1)[1].split('[ "$(getprop ro.product.device)"', 1)[0]
        gate = "# AK3 launchers" + gate
        gate = gate.replace("[ -d /data/adb ]", "true" if data_ok else "false")
        gate = gate.replace("[ ! -d /postinstall/tmp ]", "false" if postinstall else "true")
        shim = """
BOOTMODE=false
abort() { echo "$*"; exit 1; }
ui_print() { echo "$*"; }
getprop() {
  case "$1" in
    sys.boot_completed) echo "$1_BOOT" ;;
    init.svc.zygote) echo "$1_ZYGOTE" ;;
    init.svc.zygote_secondary) echo "$1_SECONDARY" ;;
  esac
}
""".replace("$1_BOOT", boot).replace("$1_ZYGOTE", zygote).replace("$1_SECONDARY", secondary)
        return subprocess.run(["bash", "-c", shim+gate], capture_output=True, text=True).returncode

    def test_manager_bootmode_false(self):
        self.assertEqual(self.run_gate("1", "running", "stopped"), 0)
        self.assertEqual(self.run_gate("1", "stopped", "running"), 0)
    def test_recovery_and_unready_fail_closed(self):
        self.assertNotEqual(self.run_gate("", "", ""), 0)
        self.assertNotEqual(self.run_gate("1", "stopped", ""), 0)
        self.assertNotEqual(self.run_gate("1", "running", "", data_ok=False), 0)
        self.assertNotEqual(self.run_gate("1", "running", "", postinstall=True), 0)
    def test_guards_retained(self):
        for needle in ("ro.product.device", "OS2.0.6.0.ULKCNXM", "ro.boot.slot_suffix", "/dev/block/sdc72", "67108864", "original_hash", "@IMAGE_SHA@", "Boot readback verified."):
            self.assertIn(needle, mod.INSTALL)
        self.assertNotIn("flash_generic", mod.INSTALL)
        self.assertNotIn("write_boot", mod.INSTALL)
        self.assertLess(mod.INSTALL.index('check_hash "$BOOTIMG"'), mod.INSTALL.index("\nflash_boot\n"))
