import importlib.util
from pathlib import Path
import tempfile
import unittest
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("layout", HERE / "compare-k50pro-layout.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class LayoutTest(unittest.TestCase):
    def test_missing_layout_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x"
            p.write_text("not found")
            with self.assertRaises(ValueError):
                mod.read_layout(p, "rq")

    def test_actual_member_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x"
            p.write_text("struct rq {\n\tint a; /* 0 4 */\n\tint b; /* 4 4 */\n\t/* size: 8, cachelines: 1 */\n};\n")
            size, fields, _ = mod.read_layout(p, "rq")
            self.assertEqual(size, 8)
            self.assertEqual(fields["int b"], [(4, None, 4)])

    def test_reserve_union_whitespace_and_offsets(self):
        base = "struct task_group {\n u64 android_kabi_reserved1; /* 416 8 */\n};\n"
        for offset in (0, 416):
            candidate = (
                "struct task_group {\n union {\n"
                f"  struct k50_cfs_bw *k50_bw; /* {offset} 8 */\n"
                "  struct {\n"
                f"   u64 android_kabi_reserved1; /* {offset} 8 */\n"
                "  }; /* 416 8 */\n } ; /* 416 8 */\n};\n"
            )
            self.assertTrue(mod.reserve_slot(base, candidate)["pass"])
            self.assertFalse(mod.reserve_slot(base, candidate.replace("} ; /* 416 8 */", "} ; /* 424 8 */"))["pass"])
            self.assertFalse(mod.reserve_slot(base, candidate.replace("k50_bw;", "other;"))["pass"])
            self.assertFalse(mod.reserve_slot(base, candidate.replace("union {", "struct {"))["pass"])

    def test_real_pahole_duplicate_relative_rendering(self):
        fixtures = HERE / "fixtures/k50pro-layout"
        a = (fixtures / "baseline-task_group.txt").read_text()
        b = (fixtures / "candidate-task_group.txt").read_text()
        result = mod.reserve_slot(a, b)
        self.assertTrue(result["pass"], result)
        self.assertTrue(result["relative_reprint"])
        self.assertEqual(result["union"], [[400, None, 8], None])
        self.assertFalse(mod.reserve_slot(a, b.replace("/*   400     8 */", "/*   408     8 */"))["pass"])
        self.assertFalse(mod.reserve_slot(a, b.replace("\n\t};\n\n\tu64", "\n\t}; /* 408 8 */\n\n\tu64"))["pass"])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "a").write_text(a)
            (p / "b").write_text(b)
            size_a, fields_a, _ = mod.read_layout(p / "a", "task_group")
            size_b, fields_b, _ = mod.read_layout(p / "b", "task_group")
            self.assertEqual((size_a, fields_a), (size_b, fields_b))
