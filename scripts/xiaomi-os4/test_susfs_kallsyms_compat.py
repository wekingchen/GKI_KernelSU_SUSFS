import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("compat", Path(__file__).with_name("susfs-kallsyms-compat.py"))
compat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compat)

SOURCE = '''#include <string.h>
static const char * const ksu_susfs_prefixes[] = {"prefix", 0};
int check(const char *name, int option) {
    if (option) {
        for (p = ksu_susfs_prefixes; *p; p++)
            if (!strncmp(name, *p, strlen(*p)))
                return 1;
    }
    const char *p = name;
    return *p == 0;
}
'''

# New upstream layout: the declaration already precedes its use.
DECLARED = '''#include <string.h>
#include <stdbool.h>
static const char * const ksu_susfs_prefixes[] = {"prefix", 0};
static int ksu_susfs_symbol_hide;
bool check(const char *name) {
    const char * const *p;

    if (ksu_susfs_symbol_hide)
        for (p = ksu_susfs_prefixes; *p; p++)
            if (!strcmp(name, *p))
                return true;
    return false;
}
'''

class KallsymsCompatibilityTests(unittest.TestCase):
    def test_exact_change_and_idempotence(self):
        fixed, status = compat.transform(SOURCE)
        self.assertEqual(status, "SCOPED_PREFIX_ITERATOR")
        self.assertEqual(fixed, SOURCE.replace("for (p =", "for (const char * const *p =", 1))
        self.assertEqual(compat.transform(fixed), (fixed, "UNCHANGED"))

    def test_old_source_is_unchanged(self):
        old = "int main(void) { return 0; }\n"
        self.assertEqual(compat.transform(old), (old, "UNCHANGED"))

    def test_unexpected_body_or_multiple_matches_are_rejected(self):
        for source in (SOURCE.replace("strncmp", "strcmp"), SOURCE + SOURCE):
            with self.assertRaises(ValueError):
                compat.transform(source)

    def test_declared_upstream_is_unchanged_and_compiles(self):
        self.assertEqual(compat.transform(DECLARED), (DECLARED, "UPSTREAM_ITERATOR_DECLARED"))
        cc = shutil.which("clang") or shutil.which("cc")
        self.assertIsNotNone(cc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kallsyms.c"
            path.write_text(DECLARED)
            subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            "-fsyntax-only", str(path)], check=True, capture_output=True, text=True)

    def test_exact_comparison_without_declaration_rejected(self):
        with self.assertRaises(ValueError):
            compat.transform(DECLARED.replace("    const char * const *p;\n", ""))

    def test_host_compiler_reproduces_and_resolves_error(self):
        cc = shutil.which("clang") or shutil.which("cc")
        self.assertIsNotNone(cc, "host C compiler required")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kallsyms.c"
            path.write_text(SOURCE)
            cmd = [cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", str(path)]
            failed = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("undeclared", failed.stderr)
            path.write_text(compat.transform(SOURCE)[0])
            subprocess.run(cmd, check=True, capture_output=True, text=True)

if __name__ == "__main__":
    unittest.main()
