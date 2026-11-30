#!/usr/bin/env python3
"""Exercise the actual locked checkout function against a local Git remote."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILDER = (ROOT / "build-r62-features.sh").read_text()
CHECKOUT = BUILDER.split("checkout_locked() {", 1)[1].split("\n}\n", 1)[0]
CHECKOUT = "checkout_locked() {" + CHECKOUT + "\n}\n"

class NoMountHistoryTest(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *map(str, args)], text=True).strip()

    def test_locked_checkout_and_count(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            remote = root / "nomount"
            self.git("init", "-q", "-b", "dev", remote)
            for i in range(3):
                (remote / "source").write_text(str(i))
                self.git("-C", remote, "add", "source")
                self.git("-C", remote, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", str(i))
            sha = self.git("-C", remote, "rev-parse", "HEAD")
            self.git("-C", remote, "tag", "v2.3.1")
            for mode, count in (("full", "3"), ("shallow", "1")):
                dst = root / mode
                subprocess.run(["bash", "-euc", CHECKOUT + 'checkout_locked "$1" v2.3.1 tag "$2" "$3" "$4"', "_", remote.as_uri(), sha, str(dst), mode], check=True)
                self.assertEqual(self.git("-C", dst, "rev-parse", "HEAD"), sha)
                self.assertEqual(self.git("-C", dst, "rev-list", "--count", "HEAD"), count)
                self.assertEqual(self.git("-C", dst, "rev-parse", "--is-shallow-repository"), "false" if mode == "full" else "true")

    def test_routes_and_metadata(self):
        self.assertIn('NOMOUNT_HISTORY_MODE="${XIAOMI_OS4_NOMOUNT_HISTORY_MODE:-full}"', BUILDER)
        self.assertIn('NOMOUNT_COMMIT_COUNT="$(git -C "$SRC/NoMount" rev-list --count HEAD)"', BUILDER)
        self.assertIn('"$NOMOUNT_HISTORY_MODE" != "${LKG_NOMOUNT_HISTORY_MODE:-shallow}"', BUILDER)
        lkg = (ROOT.parent.parent / ".github/workflows/xiaomi-sm8850-os4-lkg.yml").read_text()
        self.assertIn('XIAOMI_OS4_NOMOUNT_HISTORY_MODE="${LKG_NOMOUNT_HISTORY_MODE:-shallow}"', lkg)
        cross = (ROOT / "run-cross-ota-lkg.sh").read_text()
        self.assertIn('bash "$WORK/pinned-source/scripts/xiaomi-os4/build-r62-features.sh"', cross)

if __name__ == "__main__":
    unittest.main()
