import importlib.util
from pathlib import Path
import subprocess
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("verify_test_kernel", HERE / "k50pro-verify-test-kernel.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class LegacyLz4Test(unittest.TestCase):
    def test_real_lz4_roundtrip(self):
        raw = b"ARM64 kernel sample" * 1024
        packed = subprocess.run(["lz4", "-l", "-c"], input=raw, check=True, stdout=subprocess.PIPE).stdout
        data = packed + len(raw).to_bytes(4, "little")
        self.assertEqual(mod.decode_kernel_lz4(data, len(raw)), raw)
        for bad in (data[:-1], b"bad!" + data[4:], data[:-4] + b"\0"*4):
            with self.assertRaises(ValueError):
                mod.decode_kernel_lz4(bad, len(raw))
