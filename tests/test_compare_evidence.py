"""Offline regression: only confirmed HTTP contributes to comparative reachability."""

import unittest

from local_ai_doctor.compare import compare_snapshots


def check(context, status, code=None):
    return {
        "result_version": 1,
        "mode": "check",
        "context": context,
        "status": status,
        "network_used": True,
        "http_status": code,
        "endpoint_fingerprint": "1" * 64,
        "expected_model_fingerprint": "2" * 64,
    }


class CompareHttpEvidenceTest(unittest.TestCase):
    def test_bad_http_without_status_has_no_confirmed_response(self):
        report = compare_snapshots(check("windows", "ok", 200), check("wsl", "not_api"))
        self.assertEqual(report["status"], "api_not_confirmed")
        self.assertEqual(report["reachability"], "one")
        self.assertEqual(report["right"], {"context": "wsl", "status": "not_api"})
        self.assertIn("review_endpoint_api", report["actions"])

    def test_missing_status_on_both_is_not_reported_as_proven_transport_failure(self):
        report = compare_snapshots(check("windows", "not_api"), check("wsl", "unreachable"))
        self.assertEqual(report["status"], "api_not_confirmed")
        self.assertEqual(report["reachability"], "neither")

    def test_known_not_api_http_status_counts_without_proving_api(self):
        for status in (200, 401, 403, 404):
            with self.subTest(status=status):
                report = compare_snapshots(check("windows", "ok", 200), check("wsl", "not_api", status))
                self.assertEqual(report["status"], "api_not_confirmed")
                self.assertEqual(report["reachability"], "both")

    def test_legacy_valid_model_checks_do_not_require_new_evidence_fields(self):
        left = check("windows", "ok")
        right = check("wsl", "model_missing")
        left.pop("http_status")
        right.pop("http_status")
        report = compare_snapshots(left, right)
        self.assertEqual(report["status"], "model_missing")
        self.assertEqual(report["reachability"], "both")

    def test_unreachable_and_wrong_api_with_observed_code_keep_distinct_evidence(self):
        report = compare_snapshots(check("windows", "unreachable"), check("wsl", "not_api", 404))
        self.assertEqual(report["status"], "unreachable_one")
        self.assertEqual(report["reachability"], "one")

    def test_untrusted_http_status_values_never_supply_evidence(self):
        for value in (True, 99, 600, "200", [200]):
            with self.subTest(value=value):
                report = compare_snapshots(check("windows", "ok", 200), check("wsl", "not_api", value))
                self.assertEqual(report["status"], "invalid_report")
                self.assertEqual(report["reachability"], "unknown")
                self.assertEqual(report["left"], {"context": "windows", "status": "ok"})


if __name__ == "__main__":
    unittest.main()
