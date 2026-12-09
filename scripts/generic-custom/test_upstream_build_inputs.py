#!/usr/bin/env python3
"""Regression coverage for upstream dependency-only changes."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("inputs", Path(__file__).with_name("upstream_build_inputs.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

BUILD = ".github/workflows/build.yml"
SCRIPT = "scripts/susfs_fixes/apply.sh"
PATCH = "security_patch/new.patch"
A = ["100644", "blob", "a" * 40]
B = ["100644", "blob", "b" * 40]


class UpstreamBuildInputs(unittest.TestCase):
    def setUp(self):
        self.old = {BUILD: A, SCRIPT: A}
        self.state, changed, _ = mod.prepare({}, self.old, self.old)
        self.assertTrue(changed)

    def test_migration_requires_real_build_even_when_build_yml_unchanged(self):
        self.assertTrue(mod.prepare({"schema": 1}, self.old, self.old)[1])
        self.assertFalse(mod.prepare(self.state, self.old, self.old)[1])

    def test_shared_script_change_with_same_workflow_triggers(self):
        new = {**self.old, SCRIPT: B}
        state, changed, paths = mod.prepare(self.state, new, new)
        self.assertTrue(changed)
        self.assertEqual(paths, [SCRIPT])
        self.assertNotEqual(state[mod.KEY]["sha256"], self.state[mod.KEY]["sha256"])
        self.assertFalse(mod.prepare(state, new, new)[1])

    def test_patch_addition_and_deletion_trigger(self):
        added = {**self.old, PATCH: B}
        state, changed, paths = mod.prepare(self.state, added, added)
        self.assertTrue(changed)
        self.assertEqual(paths, [PATCH])
        self.assertEqual(mod.prepare(state, self.old, self.old)[1:], (True, [PATCH]))

    def test_stale_mirror_rejected(self):
        new = {**self.old, SCRIPT: B}
        with self.assertRaisesRegex(ValueError, "not synchronized"):
            mod.prepare(self.state, new, self.old)
        with self.assertRaisesRegex(ValueError, "not synchronized"):
            mod.prepare(self.state, {BUILD: A}, self.old)

    def test_docs_and_fork_only_files_do_not_trigger(self):
        upstream = {**self.old, "docs/readme.md": B, "web/index.html": B}
        mirror = {**upstream, "scripts/generic-custom/private.sh": B}
        self.assertFalse(mod.prepare(self.state, upstream, mirror)[1])

    def test_foreign_version_tables_do_not_trigger_or_require_mirror(self):
        foreign = {path: A for path in mod.FOREIGN_VERSION_TABLES}
        legacy = {mod.KEY: mod.fingerprint({**self.old, **foreign})}
        upstream = {**self.old, **{path: B for path in foreign}}
        state, changed, paths = mod.prepare(legacy, upstream, {**self.old, **foreign})
        self.assertFalse(changed)
        self.assertEqual(paths, [])
        self.assertEqual(state[mod.KEY]["entries"], self.old)
        self.assertEqual(mod.validate(legacy[mod.KEY]), self.old)
        # A corrupt legacy entry must not be hidden by scope projection.
        legacy[mod.KEY]["entries"][next(iter(foreign))] = B
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            mod.prepare(legacy, upstream, upstream)

    def test_actual_k50_table_and_unknown_tables_remain_monitored(self):
        for path in ("data/android12/5.10.json", "data/future/shared.json"):
            with self.subTest(path=path):
                old = {**self.old, path: A}
                state, _, _ = mod.prepare({}, old, old)
                new = {**old, path: B}
                self.assertEqual(mod.prepare(state, new, new)[1:], (True, [path]))
                with self.assertRaisesRegex(ValueError, "not synchronized"):
                    mod.prepare(state, new, old)

    def test_modes_and_new_root_inputs_count(self):
        new = {**self.old, SCRIPT: ["100755", "blob", A[2]], "future-patches/x.patch": B}
        self.assertEqual(mod.prepare(self.state, new, new)[2],
                         ["future-patches/x.patch", SCRIPT])

    def test_corrupt_state_does_not_pass(self):
        state = {mod.KEY: {**self.state[mod.KEY], "sha256": "0" * 64}}
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            mod.prepare(state, self.old, self.old)

    def test_git_tree_reads_real_modes_and_blob_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", "-C", tmp, *args], text=True).strip()
            git("init", "-q")
            git("config", "user.name", "test")
            git("config", "user.email", "test@example.invalid")
            for name in (BUILD, SCRIPT):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("initial\n")
            git("add", ".")
            git("commit", "-qm", "initial")
            old = mod.tree_entries("HEAD", root)
            state, _, _ = mod.prepare({}, old, old)
            (root / SCRIPT).write_text("changed\n")
            git("add", ".")
            git("commit", "-qm", "script update")
            new = mod.tree_entries("HEAD", root)
            self.assertEqual(old[BUILD], new[BUILD])
            self.assertEqual(mod.prepare(state, new, new)[2], [SCRIPT])

    def test_scheduler_checks_inputs_before_noop_and_after_build(self):
        pipeline = (ROOT / "scripts/generic-custom/run_auto_sync.sh").read_text()
        self.assertIn('upstream_build_inputs.py prepare', pipeline)
        self.assertIn('upstream_build_inputs.py check', pipeline)
        self.assertIn('"$UPSTREAM_CHANGED" == false && "$INPUTS_CHANGED" == false', pipeline)
        self.assertLess(pipeline.index("upstream_build_inputs.py prepare"),
                        pipeline.index('workflow run kernel-custom-fork.yml'))
        self.assertGreater(pipeline.index("upstream_build_inputs.py check"),
                           pipeline.index("verify_fork_build_log.py"))
        wf = (ROOT / ".github/workflows/generic-custom-auto-sync.yml").read_text()
        for path in ("scripts/**", "security_patch/**", "config/**", "zram/**", "data/**"):
            self.assertIn(path, wf)
        subprocess.run(["bash", "-n", str(ROOT / "scripts/generic-custom/run_auto_sync.sh")], check=True)
        subprocess.run(["ruby", "-ryaml", "-e", "YAML.parse_file(ARGV[0])",
                        str(ROOT / ".github/workflows/generic-custom-auto-sync.yml")], check=True)


if __name__ == "__main__":
    unittest.main()
