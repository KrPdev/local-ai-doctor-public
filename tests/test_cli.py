"""CLI tests use only temporary explicit inputs and stubbed loopback probes."""

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local_ai_doctor import __main__ as cli


URL = "http://127.0.0.1:8765/v1"
MODEL = "Qwen/Example-3"


class CliTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        # Synthetic profiles for both systems are exercised from whichever one runs the tests.
        context = patch.object(cli, "execution_context", return_value="linux")
        context.start()
        self.addCleanup(context.stop)

    def json_file(self, name, value):
        path = self.directory / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def config(self, context="windows", **endpoint_overrides):
        endpoint = {"url": URL, "expected_model": MODEL}
        endpoint.update(endpoint_overrides)
        return self.json_file(context + "-config.json", {
            "config_version": 1, "context": context, "endpoint": endpoint,
        })

    def run_cli(self, *args):
        output = io.StringIO()
        errors = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = cli.main(list(args))
        return code, output.getvalue(), errors.getvalue()

    def stub_response(self, status):
        return {
            "status": status, "endpoint": URL, "expected_model": MODEL,
            "available_models": ["service-returned-secret-value"],
            "detail": "arbitrary-remote-details",
        }

    def check(self, path, status):
        with patch.object(cli, "inspect_endpoint", return_value=self.stub_response(status)) as probe:
            code, out, err = self.run_cli("check", "--config", path, "--json")
        return code, json.loads(out), err, probe

    def test_check_sets_default_timeout_and_redacts_stdout(self):
        code, result, errors, probe = self.check(self.config(), "ok")
        self.assertEqual(code, 0)
        self.assertEqual(errors, "")
        probe.assert_called_once_with(URL, MODEL, timeout=1.5)
        self.assertEqual(result["context"], "windows")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["network_used"])
        self.assertRegex(result["endpoint_fingerprint"], r"^[0-9a-f]{64}$")
        self.assertRegex(result["expected_model_fingerprint"], r"^[0-9a-f]{64}$")
        wire = json.dumps(result)
        for value in (URL, MODEL, "service-returned-secret-value", "arbitrary-remote-details"):
            self.assertNotIn(value, wire)

    def test_post_connect_without_http_does_not_claim_a_response_or_publish_reason(self):
        for reason in ("http_timeout", "http_interrupted", "invalid_http_response"):
            with self.subTest(reason=reason):
                probe = {**self.stub_response("not_api"), "http_status": None, "reason": reason}
                with patch.object(cli, "inspect_endpoint", return_value=probe):
                    exit_code, wire, err = self.run_cli("check", "--config", self.config(), "--json", "--lang", "fr")
                result = json.loads(wire)
                self.assertEqual((exit_code, result["status"], result["http_status"]), (1, "not_api", None))
                self.assertIn("Aucun code HTTP valide", result["detail"])
                self.assertNotIn(reason, wire + err)

    def test_keeps_only_fixed_http_diagnoses_and_safe_numeric_codes(self):
        for code, reason, text in (
            (401, None, "authentification"),
            (403, None, "refuse l’accès"),
            (404, None, "route"),
            (200, "response_timeout", "délai a expiré"),
            (200, "response_interrupted", "lecture a été interrompue"),
            (404, "arbitrary-remote-details", "route"),
        ):
            with self.subTest(code=code, reason=reason):
                probe = {**self.stub_response("not_api"), "http_status": code, "reason": reason}
                with patch.object(cli, "inspect_endpoint", return_value=probe):
                    exit_code, wire, err = self.run_cli("check", "--config", self.config(), "--json", "--lang", "fr")
                result = json.loads(wire)
                self.assertEqual((exit_code, result["status"], result["http_status"]), (1, "not_api", code))
                self.assertIn(text, result["detail"])
                self.assertNotIn("arbitrary-remote-details", wire + err)
                self.assertNotIn(MODEL, wire + err)
        for invalid in ("401", True, 999):
            self.assertIsNone(cli._check_result("not_api", http_status=invalid)["http_status"])

    def test_check_other_diagnostic_statuses_exit_one(self):
        for status in ("unreachable", "not_api", "model_missing"):
            with self.subTest(status=status):
                code, result, _, probe = self.check(self.config("wsl", timeout_ms=750), status)
                self.assertEqual(code, 1)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["context"], "wsl")
                probe.assert_called_once_with(URL, MODEL, timeout=0.75)

    def test_invalid_config_and_unknown_keys_never_probe(self):
        cases = []
        for index, variant in enumerate((
            {"manual_api_key": "must-not-appear"}, {"timeout_ms": True},
            {"timeout_ms": 5001}, {"expected_model": "includes spaces"},
        )):
            endpoint = {"url": URL, "expected_model": MODEL}
            endpoint.update(variant)
            cases.append(self.json_file("bad-%d.json" % index, {
                "config_version": 1, "context": "windows", "endpoint": endpoint,
            }))
        for path in cases:
            with self.subTest(path=path):
                code, result, _, probe = self.check(path, "ok")
                self.assertEqual(code, 2)
                self.assertEqual(result["status"], "invalid_config")
                self.assertFalse(result["network_used"])
                self.assertNotIn("must-not-appear", json.dumps(result))
                probe.assert_not_called()

    def test_bounded_input_duplicate_keys_and_directory_never_probe(self):
        large = self.directory / "large.json"
        large.write_text(" " * (cli.MAX_CONFIG_BYTES + 1), encoding="utf-8")
        duplicate = self.directory / "duplicate.json"
        duplicate.write_text('{"config_version":1,"config_version":1}', encoding="utf-8")
        for path in (str(large), str(duplicate), str(self.directory), "//badhost/test.json"):
            with self.subTest(path=path):
                code, result, _, probe = self.check(path, "ok")
                self.assertEqual(code, 2)
                self.assertEqual(result["status"], "invalid_config")
                probe.assert_not_called()

    @unittest.skipUnless(hasattr(os, "mkfifo"), "named FIFO is POSIX-specific")
    def test_fifo_is_rejected_without_blocking(self):
        path = self.directory / "not-a-config"
        os.mkfifo(path)
        code, result, _, probe = self.check(str(path), "ok")
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "invalid_config")
        probe.assert_not_called()

    def test_probe_invalid_target_config_never_echoes_submitted_values(self):
        path = self.config(url="http://token-value@example.invalid/v1")
        code, result, _, probe = self.check(path, "invalid_config")
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "invalid_config")
        self.assertFalse(result["network_used"])
        self.assertIsNone(result["endpoint_fingerprint"])
        self.assertIsNone(result["expected_model_fingerprint"])
        self.assertNotIn("token-value", json.dumps(result))
        probe.assert_called_once()

    def test_demo_is_synthetic_and_offline(self):
        with patch.object(cli, "inspect_endpoint") as probe:
            code, output, _ = self.run_cli("demo", "--json")
        self.assertEqual(code, 0)
        result = json.loads(output)
        self.assertEqual(result["mode"], "demo")
        self.assertIsNone(result["context"])
        self.assertFalse(result["network_used"])
        probe.assert_not_called()

    def test_compare_two_explicit_snapshots_without_probing(self):
        _, windows, _, _ = self.check(self.config(), "ok")
        _, wsl, _, _ = self.check(self.config("wsl"), "ok")
        windows["detail"] = "file-contained-secret-value"
        win_path = self.json_file("windows-result.json", windows)
        wsl_path = self.json_file("wsl-result.json", wsl)
        with patch.object(cli, "inspect_endpoint") as probe:
            code, output, _ = self.run_cli("compare", "--windows", win_path, "--wsl", wsl_path, "--json")
        self.assertEqual(code, 0)
        result = json.loads(output)
        self.assertEqual(result["mode"], "compare")
        self.assertEqual(result["status"], "reachable_both")
        self.assertFalse(result["network_used"])
        self.assertEqual(result["endpoint_relation"], "same")
        self.assertEqual(result["model_relation"], "same")
        self.assertNotIn("file-contained-secret-value", output)
        self.assertNotIn(windows["expected_model_fingerprint"], output)
        probe.assert_not_called()

    def test_compare_preserves_each_valid_counterpart_when_the_other_file_is_invalid(self):
        _, windows, _, _ = self.check(self.config(), "ok")
        _, wsl, _, _ = self.check(self.config("wsl"), "model_missing")
        windows["detail"] = wsl["detail"] = "valid-report-private-text"
        win_path = self.json_file("test-retain-windows.json", windows)
        wsl_path = self.json_file("test-retain-wsl.json", wsl)
        malformed = self.directory / "test-retain-malformed.json"
        malformed.write_text('{"detail":"malformed-private-text",', encoding="utf-8")
        missing = str(self.directory / "unavailable-private-name.json")

        with patch.object(cli, "inspect_endpoint") as probe:
            cases = (
                (win_path, str(malformed), "left", {"context": "windows", "status": "ok"}),
                (missing, wsl_path, "right", {"context": "wsl", "status": "model_missing"}),
            )
            for windows_in, wsl_in, kept, expected in cases:
                with self.subTest(kept=kept):
                    code, output, errors = self.run_cli("compare", "--windows", windows_in, "--wsl",
                                                        wsl_in, "--json")
                    self.assertEqual(code, 2)
                    self.assertEqual(errors, "")
                    result = json.loads(output)
                    self.assertEqual(result["status"], "invalid_report")
                    self.assertEqual(result["reachability"], "unknown")
                    self.assertEqual(result[kept], expected)
                    rejected = "right" if kept == "left" else "left"
                    self.assertEqual(result[rejected], {"context": None, "status": "invalid_report"})
                    for secret in ("valid-report-private-text", "malformed-private-text",
                                   "unavailable-private-name", windows["endpoint_fingerprint"]):
                        self.assertNotIn(secret, output + errors)
            probe.assert_not_called()

    def test_check_keeps_only_an_allowlisted_context_from_structurally_invalid_config(self):
        invalid_settings = (
            ({"config_version": 1, "context": "wsl", "endpoint": {}}, "wsl"),
            ({"config_version": 2, "context": "windows", "endpoint": {"unexpected": True}}, "windows"),
            ({"config_version": 1, "context": "windows", "endpoint": {"url": URL, "expected_model": MODEL},
              "private-name": "private-setting"}, "windows"),
            ({"config_version": 1, "context": "private-context", "endpoint": {}}, None),
            ({"config_version": 1, "context": ["windows"], "endpoint": {}}, None),
            ({"config_version": 1, "endpoint": {}}, None),
        )
        for index, (config, expected_context) in enumerate(invalid_settings):
            with self.subTest(index=index):
                path = self.json_file("invalid-context-%d.json" % index, config)
                code, result, errors, probe = self.check(path, "ok")
                self.assertEqual(code, 2)
                self.assertEqual(errors, "")
                self.assertEqual(result["status"], "invalid_config")
                self.assertEqual(result["context"], expected_context)
                self.assertFalse(result["network_used"])
                self.assertIsNone(result["endpoint_fingerprint"])
                self.assertIsNone(result["expected_model_fingerprint"])
                for secret in (URL, MODEL, "private-context", "private-setting"):
                    self.assertNotIn(secret, json.dumps(result))
                probe.assert_not_called()

    def test_compare_keeps_invalid_configuration_status_when_context_is_known(self):
        failed = self.json_file("failed-wsl-settings.json", {
            "config_version": 1, "context": "wsl", "endpoint": {},
        })
        failed_code, invalid, _, no_probe = self.check(failed, "ok")
        self.assertEqual(failed_code, 2)
        no_probe.assert_not_called()
        _, windows, _, _ = self.check(self.config(), "ok")
        wsl_path = self.json_file("invalid-wsl.json", invalid)
        win_path = self.json_file("valid-win.json", windows)
        with patch.object(cli, "inspect_endpoint") as probe:
            code, output, errors = self.run_cli("compare", "--windows", win_path, "--wsl", wsl_path, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(errors, "")
        result = json.loads(output)
        self.assertEqual(result["status"], "invalid_config")
        self.assertEqual(result["right"], {"context": "wsl", "status": "invalid_config"})
        self.assertEqual(result["left"], {"context": "windows", "status": "ok"})
        probe.assert_not_called()

    def test_compare_rejects_demo_reports_and_swapped_contexts(self):
        demo_path = self.json_file("demo.json", cli._demo_result())
        _, wsl, _, _ = self.check(self.config("wsl"), "ok")
        wrong_context = self.json_file("wsl.json", wsl)
        with patch.object(cli, "inspect_endpoint") as probe:
            for windows_path in (demo_path, wrong_context):
                code, output, _ = self.run_cli("compare", "--windows", windows_path, "--wsl",
                                              wrong_context, "--json")
                self.assertEqual(code, 2)
                self.assertEqual(json.loads(output)["status"], "invalid_report")
        probe.assert_not_called()

    def test_report_stdout_is_safe_html_offline(self):
        _, status, _, _ = self.check(self.config(), "ok")
        status["detail"] = "<script>raw-report-data</script>"
        path = self.json_file("check-input.json", status)
        with patch.object(cli, "inspect_endpoint") as probe:
            code, output, error = self.run_cli("report", "--input", path, "--lang", "en")
        self.assertEqual(code, 0)
        self.assertEqual(error, "")
        self.assertIn("Check passed", output)
        self.assertNotIn("raw-report-data", output)
        self.assertNotIn(status["endpoint_fingerprint"], output)
        probe.assert_not_called()

    def test_report_malformed_path_prints_no_private_input(self):
        with patch.object(cli, "inspect_endpoint") as probe:
            code, output, error = self.run_cli("report", "--input", "no-such-private-name.json")
        self.assertEqual(code, 2)
        self.assertEqual(output, "")
        self.assertNotIn("no-such-private-name", error)
        probe.assert_not_called()

    def test_comparison_html_preserves_confirmed_http_evidence_without_raw_fields(self):
        left = cli._check_result("ok", context="windows", http_status=200)
        right = cli._check_result("not_api", context="wsl", http_status=401)
        win_path = self.json_file("compare-win.json", left)
        wsl_path = self.json_file("compare-wsl.json", right)
        with patch.object(cli, "inspect_endpoint") as probe:
            code, out, _ = self.run_cli("compare", "--windows", win_path, "--wsl", wsl_path, "--json")
            self.assertEqual(code, 0)
            report = json.loads(out)
            self.assertEqual(report["reachability"], "both")
            self.assertEqual(report["right"]["http_status"], 401)
            report["right"]["detail"] = "untrusted-side-data"
            path = self.json_file("comparison-result.json", report)
            code, html, _ = self.run_cli("report", "--input", path, "--lang", "en")
            self.assertEqual(code, 0)
            self.assertIn("<dd>401</dd>", html)
            self.assertIn("2 of 2", html)
            self.assertNotIn("untrusted-side-data", html)

            report["right"]["http_status"] = True
            path = self.json_file("comparison-bad-code.json", report)
            code, html, _ = self.run_cli("report", "--input", path)
            self.assertEqual(code, 2)
            self.assertEqual(html, "")
        probe.assert_not_called()

    def test_version_identifies_private_alpha_without_network(self):
        stdout = io.StringIO()
        with patch.object(cli, "inspect_endpoint") as probe:
            with contextlib.redirect_stdout(stdout), self.assertRaises(SystemExit) as caught:
                cli.main(["--version"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("0.3.0a5", stdout.getvalue())
        probe.assert_not_called()

    def test_english_by_default_and_explicit_french_before_or_after_subcommand(self):
        en = self.run_cli("demo", "--json")
        fr_global = self.run_cli("--lang", "fr", "demo", "--json")
        fr_local = self.run_cli("demo", "--json", "--lang=fr")
        self.assertEqual(fr_global, fr_local)
        default, french = json.loads(en[1]), json.loads(fr_local[1])
        self.assertEqual(default.pop("detail"), "Synthetic example only; no request was made.")
        self.assertIn("Exemple fictif", french.pop("detail"))
        self.assertEqual(default, french)
        self.assertIs(default["network_used"], False)
        report = self.json_file("bilingual-demo.json", cli._demo_result())
        self.assertIn('lang="en"', self.run_cli("report", "--input", report)[1])
        self.assertIn('lang="fr"', self.run_cli("report", "--input", report, "--lang", "fr")[1])
        self.assertEqual(self.run_cli("demo", "--lang", "fr", "--json", "--lang", "en"), en)

    def test_help_language_is_localized_without_echoing_arguments(self):
        for options, message in (((), "show a synthetic offline example"),
                                 (("--lang", "fr"), "afficher un exemple fictif hors ligne")):
            with self.subTest(options=options):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as result:
                    cli.main([*options, "--help"])
                self.assertEqual(result.exception.code, 0)
                self.assertIn(message, out.getvalue())

    def test_invalid_arguments_are_not_echoed(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            cli.main(["check", "--config", "unused.json", "--secret", "private-arg-value"])
        self.assertEqual(caught.exception.code, 2)
        self.assertNotIn("private-arg-value", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
