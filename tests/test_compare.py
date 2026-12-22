"""Offline tests for compare; the inputs are synthetic check-shaped dictionaries."""

from copy import deepcopy
import json
import unittest

from local_ai_doctor.compare import ACTION_HINTS, compare_snapshots


ENDPOINT = "1" * 64
OTHER_ENDPOINT = "2" * 64
MODEL = "a" * 64
OTHER_MODEL = "b" * 64


def snapshot(context, status="ok", endpoint=ENDPOINT, model=MODEL):
    return {
        "result_version": 1,
        "mode": "check",
        "context": context,
        "status": status,
        "network_used": status != "invalid_config",
        "endpoint_fingerprint": endpoint,
        "expected_model_fingerprint": model,
    }


class CompareSnapshotsTest(unittest.TestCase):
    def compare(self, windows=None, wsl=None):
        return compare_snapshots(
            snapshot("windows") if windows is None else windows,
            snapshot("wsl") if wsl is None else wsl,
        )

    def test_both_responded_with_same_expected_model(self):
        report = self.compare()
        self.assertEqual(report["status"], "reachable_both")
        self.assertEqual(report["reachability"], "both")
        self.assertEqual(report["endpoint_relation"], "same")
        self.assertEqual(report["model_relation"], "same")
        self.assertIn("matching_addresses_not_same_service", report["actions"])
        self.assertIn("test_clients_separately", report["actions"])
        self.assertIs(report["network_used"], False)

    def test_only_one_responds_without_claims_about_cause(self):
        for left, right in (
            (snapshot("windows"), snapshot("wsl", "unreachable")),
            (snapshot("windows", "unreachable"), snapshot("wsl")),
        ):
            with self.subTest(left=left["status"]):
                report = self.compare(left, right)
                self.assertEqual(report["status"], "unreachable_one")
                self.assertEqual(report["reachability"], "one")
                self.assertIn("recheck_unreachable_context", report["actions"])
                self.assertNotIn("firewall", json.dumps(report).lower())

    def test_neither_or_config_invalid_are_different(self):
        down = self.compare(snapshot("windows", "unreachable"), snapshot("wsl", "unreachable"))
        invalid = self.compare(snapshot("windows", "invalid_config"), snapshot("wsl", "unreachable"))
        self.assertEqual((down["status"], down["reachability"]), ("unreachable_both", "neither"))
        self.assertEqual((invalid["status"], invalid["reachability"]), ("invalid_config", "unknown"))
        self.assertEqual(invalid["actions"], ["review_configuration"])

    def test_http_response_does_not_prove_a_model_api(self):
        report = self.compare(wsl={**snapshot("wsl", "not_api"), "http_status": 200})
        self.assertEqual((report["status"], report["reachability"]), ("api_not_confirmed", "both"))
        self.assertEqual(report["right"]["status"], "not_api")

    def test_differing_endpoints_are_explicit_even_if_both_respond(self):
        report = self.compare(wsl=snapshot("wsl", endpoint=OTHER_ENDPOINT))
        self.assertEqual(report["status"], "reachable_both")
        self.assertEqual(report["endpoint_relation"], "different")
        self.assertIn("review_configured_endpoints", report["actions"])

    def test_same_expected_model_required_and_mismatch_detected(self):
        no_expectation = self.compare(wsl=snapshot("wsl", model=None))
        self.assertEqual(no_expectation["status"], "model_expectation_required")
        self.assertEqual(no_expectation["model_relation"], "unknown")
        mismatch = self.compare(wsl=snapshot("wsl", model=OTHER_MODEL))
        self.assertEqual(mismatch["status"], "model_mismatch")
        self.assertEqual(mismatch["reachability"], "both")
        self.assertEqual(mismatch["model_relation"], "different")

    def test_missing_model_is_distinct_from_different_expectation(self):
        report = self.compare(wsl=snapshot("wsl", "model_missing"))
        self.assertEqual(report["status"], "model_missing")
        self.assertEqual(report["right"]["status"], "model_missing")
        self.assertEqual(report["reachability"], "both")
        self.assertIn("verify_model_registration", report["actions"])

    def test_context_labels_required_and_input_order_retained(self):
        for left, right in (
            (snapshot("windows"), snapshot("windows")),
            (snapshot("windows"), snapshot(None)),
        ):
            self.assertEqual(self.compare(left, right)["status"], "context_mismatch")
        swapped = self.compare(snapshot("wsl"), snapshot("windows"))
        self.assertEqual(swapped["status"], "reachable_both")
        self.assertEqual(swapped["left"]["context"], "wsl")

    def test_demonstration_and_malformed_inputs_are_not_reachability_evidence(self):
        for report in (
            {"result_version": 1, "mode": "demo", "status": "healthy"},
            dict(snapshot("wsl"), status=["ok"]),
            dict(snapshot("wsl"), result_version=True),
            dict(snapshot("wsl"), network_used=False),
            dict(snapshot("wsl"), context="private-label"),
            dict(snapshot("wsl"), endpoint_fingerprint="http://not-a-digest"),
            {"x" + str(i): None for i in range(33)},
            [],
        ):
            with self.subTest(report=report):
                result = self.compare(wsl=report)
                self.assertEqual(result["status"], "invalid_report")
                self.assertEqual(result["reachability"], "unknown")

    def test_no_raw_contents_or_fingerprints_are_copied(self):
        sensitive = dict(
            snapshot("wsl"),
            detail="Bearer do-not-copy",
            url="http://127.0.0.1:1234/private",
            models=["private_model_name"],
        )
        original = deepcopy(sensitive)
        result = self.compare(wsl=sensitive)
        self.assertEqual(sensitive, original, "The library does not modify user input.")
        encoded = json.dumps(result)
        for private in (ENDPOINT, MODEL, "Bearer", "private_model_name", "http://"):
            self.assertNotIn(private, encoded)
        self.assertEqual(set(result["right"]), {"status", "context"})
        self.assertTrue(all(action in ACTION_HINTS for action in result["actions"]))


if __name__ == "__main__":
    unittest.main()
