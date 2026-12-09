#!/usr/bin/env python3
import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("policy", Path(__file__).with_name("k50pro_retry_policy.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
SHA = "a" * 40
RUN = 20


def job(name, jid, conclusion, attempt=1):
    return dict(name=name, id=jid, run_id=RUN, run_attempt=attempt, head_sha=SHA,
                status="completed", conclusion=conclusion)


def step(name, number, status, conclusion=None):
    return dict(name=name, number=number, status=status, conclusion=conclusion,
                completed_at="2026-12-08T00:00:00Z" if status == "completed" else None)


class Policy(unittest.TestCase):
    def setUp(self):
        self.info = dict(id=RUN, head_sha=SHA, run_attempt=1, status="completed", conclusion="failure")
        jobs = [job(n, i + 1, c) for i, (n, c) in enumerate(m.OTHER.items())]
        self.bad = job(m.NAMES["baseline-layout-probe"], 10, "failure")
        self.bad["steps"] = [step("GKI LTO", 47, "completed", "success"),
                             step("编译内核", 48, "in_progress"),
                             step("ABI", 49, "pending"),
                             step("整理编译失败日志", 52, "pending")]
        self.good = job(m.NAMES["joint-probe"], 11, "success")
        jobs.extend([self.bad, self.good])
        self.payload = dict(total_count=len(jobs), jobs=jobs)
        self.artifacts = dict(total_count=1, artifacts=[
            dict(name="K50Pro-DroidSpaces-evidence-joint-probe", expired=False, size_in_bytes=900)])

    def candidate(self):
        return m.retry_candidate(self.info, self.payload, self.artifacts, RUN, SHA)

    def test_exact_run20_signature(self):
        self.assertEqual(self.candidate(), 10)
        self.assertTrue(m.missing_log("gh: HTTP 404 (BlobNotFound)", b""))
        self.assertTrue(m.missing_log("gh: Not Found (HTTP 404)", b""))

    def test_compile_error_not_retried(self):
        self.bad["steps"][1] = step("编译内核", 48, "completed", "failure")
        self.assertIsNone(self.candidate())

    def test_timeout_cancel_and_second_attempt_not_retried(self):
        for conclusion in ("cancelled", "timed_out", "success"):
            self.info["conclusion"] = conclusion
            self.assertIsNone(self.candidate())
        self.info.update(conclusion="failure", run_attempt=2)
        self.assertIsNone(self.candidate())

    def test_abi_failure_or_two_failed_jobs_not_retried(self):
        self.payload["jobs"][4]["conclusion"] = "failure"
        self.assertIsNone(self.candidate())
        self.payload["jobs"][4]["conclusion"] = "skipped"
        self.good["conclusion"] = "failure"
        self.assertIsNone(self.candidate())

    def test_missing_or_partial_artifact_not_retried(self):
        self.artifacts["artifacts"][0]["expired"] = True
        self.assertIsNone(self.candidate())
        self.artifacts["artifacts"][0]["expired"] = False
        self.artifacts["artifacts"].append(dict(name="K50Pro-DroidSpaces-evidence-baseline-layout-probe",
                                                expired=False, size_in_bytes=1))
        self.artifacts["total_count"] = 2
        self.assertIsNone(self.candidate())

    def test_log_errors_are_not_interchangeable(self):
        for error in ("HTTP 403", "HTTP 429", "HTTP 503", "timeout", "connection reset", ""):
            self.assertFalse(m.missing_log(error, b""))
        self.assertFalse(m.missing_log("HTTP 404", b"compiler error\n"))
        self.assertFalse(m.missing_log("HTTP 503, HTTP 404", b""))

    def test_github_cli_xml_body_404_is_not_a_compiler_log(self):
        xml = (b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?>'
               b'<Error><Code>BlobNotFound</Code><Message>The specified blob does not exist.\n'
               b'RequestId:abc\nTime:2026-12-08T16:10:12Z</Message></Error>')
        self.assertTrue(m.missing_log("gh: HTTP 404", xml))
        self.assertFalse(m.missing_log("gh: HTTP 403", xml))
        self.assertFalse(m.missing_log("timeout", xml))
        self.assertFalse(m.missing_log("HTTP 404", xml + b"\ncompiler error"))
        self.assertFalse(m.missing_log("HTTP 404", xml.replace(b"BlobNotFound", b"AccessDenied")))
        self.assertFalse(m.missing_log("HTTP 404", b'<Error><Code>BlobNotFound</Code><Other/></Error>'))
        self.assertFalse(m.missing_log("HTTP 404", b'<!DOCTYPE x><Error><Code>BlobNotFound</Code></Error>'))

    def test_latest_attempt_preserves_successful_sibling(self):
        second = job(self.bad["name"], 12, "success", 2)
        self.payload["jobs"].append(second)
        self.payload["total_count"] += 1
        self.assertEqual(m.successful_kernel_ids(self.payload, RUN, SHA, 2), [12, 11])
        with self.assertRaises(ValueError):
            m.successful_kernel_ids(self.payload, RUN, SHA, 1)
        second["head_sha"] = "b" * 40
        with self.assertRaises(ValueError):
            m.successful_kernel_ids(self.payload, RUN, SHA, 2)

    def test_duplicate_older_attempt_rejected_even_if_latest_listed_first(self):
        second = job(self.bad["name"], 12, "success", 2)
        clone = copy.deepcopy(self.bad)
        clone["id"] = 22
        self.payload["jobs"] = [second, *self.payload["jobs"], clone]
        self.payload["total_count"] += 2
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            m.successful_kernel_ids(self.payload, RUN, SHA, 2)

    def test_duplicate_or_incomplete_jobs_rejected(self):
        self.payload["total_count"] += 1
        with self.assertRaises(ValueError):
            self.candidate()
        clone = copy.deepcopy(self.bad)
        clone["id"] = 22
        self.payload["jobs"].append(clone)
        with self.assertRaises(ValueError):
            self.candidate()


if __name__ == "__main__":
    unittest.main()
