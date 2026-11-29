"""Regression checks for the approval-bound OTA recheck input."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


class OtaRecheckTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.evidence = b'{"status":"CAPTURED_READ_ONLY"}\n'
        self.digest = hashlib.sha256(self.evidence).hexdigest()
        (self.directory / "diagnostic-evidence.json").write_bytes(self.evidence)
        identity = dict(review="REVIEW_REQUIRED", source_run_id=314,
                        stock_build="OS4.0.8.0.XBLCNXM", stock_input_sha256="a" * 64,
                        evidence_status="CAPTURED_READ_ONLY")
        self.review = dict(identity, schema="pandora-ota-diagnostic-review-v1",
                           payload_sha256=self.digest, safe_to_flash=False,
                           oem_gate_unlocked=False, lkg_promotion=False)
        self.plan = dict(identity, schema="pandora-ota-v2-recovery-plan-v1",
                         evidence_sha256=self.digest, oem_gate="BLOCKED",
                         automatic_patch_allowed=False, fastboot_boot_authorized=False,
                         persistent_install_authorized=False, lkg_promotion_authorized=False,
                         actions=[{"code": "VENDOR_BOOT_PROVIDER_GRAPH"}, {"code": "POST_FIX_RUNTIME_GATES"}])

    def validate(self, source="314", action="VENDOR_BOOT_PROVIDER_GRAPH"):
        (self.directory / "diagnostic-review.json").write_text(json.dumps(self.review))
        (self.directory / "diagnostic-recovery-plan.json").write_text(json.dumps(self.plan))
        script = Path(__file__).with_name("validate-ota-v2-recheck.sh")
        return subprocess.run(["bash", str(script), str(self.directory), source,
                               self.digest, action], capture_output=True, text=True)

    def test_bound_known_parser_recheck(self):
        outcome = self.validate()
        self.assertEqual(outcome.returncode, 0, outcome.stderr)

    def test_changed_evidence_bytes_or_source_never_recheck(self):
        self.assertNotEqual(self.validate(source="315").returncode, 0)
        (self.directory / "diagnostic-evidence.json").write_bytes(self.evidence + b" ")
        self.assertNotEqual(self.validate().returncode, 0)

    def test_partial_or_mixed_runtime_case_never_recheck(self):
        self.review["evidence_status"] = "PARTIAL_READ_ONLY"
        self.assertNotEqual(self.validate().returncode, 0)
        self.review["evidence_status"] = "CAPTURED_READ_ONLY"
        self.plan["actions"].append({"code": "RUST_BINDER_RUNTIME_ROUTE"})
        self.assertNotEqual(self.validate().returncode, 0)

    def test_changed_stock_source_or_new_permission_never_recheck(self):
        self.plan["stock_input_sha256"] = "b" * 64
        self.assertNotEqual(self.validate().returncode, 0)
        self.plan["stock_input_sha256"] = self.review["stock_input_sha256"]
        self.plan["fastboot_boot_authorized"] = True
        self.assertNotEqual(self.validate().returncode, 0)


if __name__ == "__main__":
    unittest.main()
