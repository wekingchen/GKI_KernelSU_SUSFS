import importlib.util
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pids_slot", HERE / "k50pro-droidspaces-pids-slot.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class PidsSlotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {
            "include/linux/cgroup_subsys.h": "SUBSYS(net_prio)\nSUBSYS(pids)\n",
            "net/core/netprio_cgroup.c": "struct cgroup_subsys net_prio_cgrp_subsys;\n",
            "kernel/cgroup/pids.c": "int x = pids_cgrp_id;\nstruct cgroup_subsys pids_cgrp_subsys = {};\n",
            "kernel/cgroup/Makefile": "obj-$(CONFIG_CGROUP_PIDS) += pids.o\n",
            "net/core/Makefile": "obj-$(CONFIG_CGROUP_NET_PRIO) += netprio_cgroup.o\n",
            "kernel/cgroup/cgroup.c": "\tRCU_INIT_POINTER(init_task.cgroups, &init_css_set);\n\n\tfor_each_subsys(ss, i) {\n",
        }
        for path, text in self.files.items():
            p = self.root / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

    def test_preserves_enum_and_replaces_implementation(self):
        mod.patch(self.root)
        self.assertEqual((self.root / "include/linux/cgroup_subsys.h").read_text(), self.files["include/linux/cgroup_subsys.h"])
        self.assertIn("net_prio_cgrp_id", (self.root / "kernel/cgroup/pids.c").read_text())
        self.assertIn('cgroup_subsys_name[net_prio_cgrp_id] = "pids";', (self.root / "kernel/cgroup/cgroup.c").read_text())
        self.assertNotIn("netprio_cgroup.o", (self.root / "net/core/Makefile").read_text())
        self.assertIn("obj-$(CONFIG_CGROUP_NET_PRIO) += pids.o", (self.root / "kernel/cgroup/Makefile").read_text())

    def test_missing_anchor_does_not_partially_patch(self):
        (self.root / "kernel/cgroup/cgroup.c").write_text("unexpected")
        with self.assertRaises(ValueError):
            mod.patch(self.root)
        self.assertEqual((self.root / "kernel/cgroup/pids.c").read_text(), self.files["kernel/cgroup/pids.c"])

    def test_exported_netprio_symbols_require_review(self):
        (self.root / "net/core/netprio_cgroup.c").write_text("EXPORT_SYMBOL_GPL(foo);")
        with self.assertRaises(ValueError):
            mod.patch(self.root)
