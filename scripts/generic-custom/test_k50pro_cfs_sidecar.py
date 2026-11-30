import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cfs_sidecar", HERE / "k50pro-droidspaces-cfs-sidecar.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class CfsSidecarTests(unittest.TestCase):
    def test_anchors_fail_closed(self):
        self.assertEqual(mod.one("abc", "b", "x"), "axc")
        for text in ("", "bb"):
            with self.assertRaises(ValueError):
                mod.one(text, "b", "x")

    def test_probe_never_allows_packaging(self):
        wf = (HERE.parents[1] / ".github/workflows/build-fork-custom.yml").read_text()
        self.assertIn("baseline-layout-probe|joint-probe", wf)
        self.assertIn("inputs.k50pro_profile != ''", wf)
        self.assertIn("K50PRO_PROBE_ONLY=true", wf)
