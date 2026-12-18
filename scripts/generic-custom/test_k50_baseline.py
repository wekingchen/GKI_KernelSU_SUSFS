import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import k50_baseline as b


class BaselineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.key = "a" * 64
        env = patch.dict(os.environ, GITHUB_REPOSITORY="owner/repo", GITHUB_RUN_ID="20",
                         GITHUB_REF="refs/heads/dev", GITHUB_EVENT_NAME="workflow_dispatch",
                         GITHUB_STEP_SUMMARY=str(self.d / "summary"), GITHUB_OUTPUT=str(self.d / "out"),
                         KERNEL_ROOT=str(self.d))
        env.start()
        self.addCleanup(env.stop)
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("baseline.key", self.key)
            z.writestr("mode.txt", b.BASE)
            for name in b.OUTPUTS:
                z.writestr(name, "CONFIG_MODVERSIONS=y" if name == "final.config" else "data")
        self.blob = data.getvalue()
        self.item = dict(name="K50Pro-verified-" + self.key, expired=False, id=3,
                         workflow_run=dict(id=10, head_branch="dev"),
                         digest="sha256:" + hashlib.sha256(self.blob).hexdigest())

    def api(self, path):
        if path.startswith("artifacts?"):
            return json.dumps(dict(artifacts=[self.item]))
        if path == "artifacts/3/zip":
            return self.blob
        raise AssertionError(path)

    def run_restore(self, error=None):
        with patch.object(b, "EVIDENCE", self.d), patch.object(b, "fingerprint", return_value=self.key), \
             patch.object(b, "api", self.api), patch.object(b, "source", side_effect=error):
            b.main("restore")
        return (self.d / "out").exists()

    def test_hit(self):
        self.assertTrue(self.run_restore())
        self.assertEqual((self.d / "baseline.origin").read_text(), "10")
        self.assertEqual((self.d / "out").read_text(), "hit=true\n")
        self.assertTrue(all((self.d / n).is_file() for n in b.OUTPUTS))

    def test_misses(self):
        for field, value in [("expired", True), ("digest", "broken"), ("name", "other"),
                             ("workflow_run", dict(id=20, head_branch="dev")),
                             ("workflow_run", dict(id=10, head_branch="test"))]:
            with patch.dict(self.item, {field: value}):
                self.assertFalse(self.run_restore())
        self.assertFalse(self.run_restore(OSError("log unavailable")))
        self.assertFalse(self.run_restore(ValueError("log rejected")))
        self.assertFalse((self.d / "Module.symvers").exists())

    def test_wrong_key(self):
        with self.assertRaises(ValueError):
            b.unpack(self.blob, self.item["digest"], "b" * 64, self.d)

    def test_auto_sync_branch(self):
        with patch.dict(os.environ, GITHUB_REF="refs/heads/sync"):
            self.assertFalse(self.run_restore())

    def test_hash(self):
        f = self.d / "common/scripts/mkcompile_h"
        f.parent.mkdir(parents=True)
        def compute(t):
            f.write_text(f'UTS_VERSION="#1 SMP PREEMPT {t}"')
            with patch.dict(os.environ, KBUILD_BUILD_TIMESTAMP=t):
                return b.tree_hash(self.d)
        first = compute("time1")
        self.assertEqual(first, compute("time2"))
        (self.d / "untracked.c").write_text("new")
        self.assertNotEqual(first, compute("time2"))
        second = compute("time2")
        (self.d / "clang").write_bytes(b"new compiler")
        self.assertNotEqual(second, compute("time2"))

    def test_reject_foreign_or_failed(self):
        run = dict(id=10, head_branch="dev", head_repository=dict(full_name="owner/repo"),
                   path=b.WORKFLOW, event="workflow_dispatch", conclusion="success")
        for field, value in [("path", "different.yml"), ("conclusion", "failure"),
                             ("head_repository", dict(full_name="someone/fork"))]:
            with patch.object(b, "api", return_value=json.dumps({**run, field: value})):
                with self.assertRaises(ValueError):
                    b.source(10)
