"""Clearer guidance added in 0.3.0a6: contexts, exact identifiers, saved reports and consoles.

Everything here is synthetic. Sockets are in memory; no engine is contacted.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from local_ai_doctor import __main__ as cli
from local_ai_doctor import cli_text, probe, report_html

from test_probe import MemorySocket, http, model_response


ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8765/v1"
LOCALHOST = "http://localhost:8765/v1"


class Sockets:
    """Hand out one prepared in-memory socket per connection, in order."""

    def __init__(self, *sockets):
        self.waiting = list(sockets)
        self.used = []

    def __call__(self, *_):
        self.used.append(self.waiting.pop(0))
        return self.used[-1]

    @property
    def addresses(self):
        return [address for item in self.used for address in item.addresses]


class CommandLineCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def profile(self, context="windows", model="demo"):
        path = self.directory / f"{context}.config.json"
        path.write_text(json.dumps({
            "config_version": 1, "context": context, "endpoint": {"url": URL, "expected_model": model},
        }), encoding="utf-8")
        return str(path)

    def snapshot(self, context, status="ok", **fields):
        path = self.directory / f"{context}-{status}.json"
        path.write_text(json.dumps(cli._check_result(status, context=context, **fields)), encoding="utf-8")
        return path

    def run_cli(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = cli.main([str(arg) for arg in args])
        return code, output.getvalue(), errors.getvalue()


class DeclaredContextTest(CommandLineCase):
    def test_a_label_for_the_other_system_is_refused_before_any_request(self):
        for actual, declared in (("windows", "wsl"), ("wsl", "windows")):
            for language in cli_text.LANGUAGES:
                with self.subTest(actual=actual, language=language), \
                        patch.object(cli, "execution_context", return_value=actual), \
                        patch.object(probe.socket, "socket", side_effect=AssertionError("unexpected request")):
                    code, output, _ = self.run_cli("check", "--config", self.profile(declared), "--json", "--lang", language)
                    result = json.loads(output)
                    self.assertEqual((code, result["status"], result["network_used"]), (2, "invalid_config", False))
                    self.assertEqual(result["detail"], cli_text.TEXT[language]["reasons"]["context_mismatch"])

    def test_matching_and_undetermined_systems_still_run(self):
        for actual, declared in (("windows", "windows"), ("wsl", "wsl"), ("linux", "wsl"), ("macos", "windows")):
            with self.subTest(actual=actual), patch.object(cli, "execution_context", return_value=actual), \
                    patch.object(probe.socket, "socket", side_effect=Sockets(MemorySocket(model_response("demo")))):
                self.assertEqual(self.run_cli("check", "--config", self.profile(declared), "--json")[0], 0)


class SimilarModelTest(CommandLineCase):
    def inspect(self, expected, *listed):
        with patch.object(probe.socket, "socket", side_effect=Sockets(MemorySocket(model_response(*listed)))):
            return probe.inspect_endpoint(URL, expected)

    def test_only_a_single_tag_or_letter_case_variant_is_suggested(self):
        for expected, listed, similar in (
            ("qwen3", ("qwen3:latest", "other"), "qwen3:latest"),
            ("qwen3:latest", ("qwen3",), "qwen3"),
            ("Vendor/Model", ("vendor/model",), "vendor/model"),
            ("qwen", ("qwen3:latest",), None),
            ("qwen3", ("qwen3:8b",), None),
            ("QWEN3", ("qwen3", "qwen3:latest"), None),
        ):
            with self.subTest(expected=expected, listed=listed):
                result = self.inspect(expected, *listed)
                self.assertEqual(result["status"], "model_missing", "A similar name is never a match.")
                self.assertEqual(result["similar_model"], similar)

    def test_the_whole_list_is_searched_not_only_the_displayed_part(self):
        names = [f"a{index:03}" for index in range(150)] + ["zeta:latest"]
        self.assertEqual(self.inspect("zeta", *names)["similar_model"], "zeta:latest")

    def test_suggestion_is_shown_as_text_but_never_saved_in_json(self):
        for language in cli_text.LANGUAGES:
            for flags in ((), ("--json",)):
                with patch.object(cli, "execution_context", return_value="windows"), \
                        patch.object(probe.socket, "socket", side_effect=Sockets(MemorySocket(model_response("demo:latest")))):
                    code, output, _ = self.run_cli("check", "--config", self.profile(), "--lang", language, *flags)
                self.assertEqual(code, 1)
                self.assertEqual("demo:latest" in output, not flags)


class LocalhostTest(unittest.TestCase):
    def ask(self, *sockets, endpoint=LOCALHOST):
        opened = Sockets(*sockets)
        with patch.object(probe.socket, "socket", side_effect=opened):
            return probe.inspect_endpoint(endpoint, "demo"), opened

    def test_ipv6_is_tried_only_after_an_ipv4_refusal(self):
        result, opened = self.ask(MemorySocket(outcome=ConnectionRefusedError()), MemorySocket(model_response("demo")))
        self.assertEqual((result["status"], result["endpoint"]), ("ok", "http://[::1]:8765/v1"))
        self.assertEqual([address[0] for address in opened.addresses], ["127.0.0.1", "::1"])
        self.assertIn(b"Host: [::1]:8765\r\n", opened.used[1].requests[0])

    def test_catalog_follows_the_same_rule(self):
        opened = Sockets(MemorySocket(outcome=ConnectionRefusedError()), MemorySocket(model_response("demo")))
        with patch.object(probe.socket, "socket", side_effect=opened):
            self.assertEqual(probe.fetch_model_catalog(LOCALHOST)["model_ids"], ("demo",))

    def test_two_refusals_keep_the_ipv4_result(self):
        result, _ = self.ask(MemorySocket(outcome=ConnectionRefusedError()), MemorySocket(outcome=OSError()))
        self.assertEqual((result["reason"], result["endpoint"]), ("connect_refused", URL))

    def test_any_other_outcome_or_literal_address_makes_one_attempt(self):
        for first, endpoint in (
            (MemorySocket(outcome=TimeoutError()), LOCALHOST),
            (MemorySocket(http(status="404 Missing")), LOCALHOST),
            (MemorySocket(outcome=ConnectionRefusedError()), URL),
        ):
            with self.subTest(endpoint=endpoint, outcome=first.outcome):
                self.assertEqual(len(self.ask(first, endpoint=endpoint)[1].used), 1)


class TolerantHeadersTest(unittest.TestCase):
    def test_optional_blanks_and_an_empty_encoding_are_accepted(self):
        body = json.dumps({"data": [{"id": "demo"}]}).encode()
        for headers in ({"Content-Length": f"{len(body)} \t"}, {"Content-Encoding": ""}):
            with self.subTest(headers=headers), \
                    patch.object(probe.socket, "socket", side_effect=Sockets(MemorySocket(http(body, headers=headers, length=False)))):
                self.assertEqual(probe.inspect_endpoint(URL, "demo")["status"], "ok")


    def test_contradictory_lengths_are_refused(self):
        body = json.dumps({"data": [{"id": "demo"}]}).encode()
        twice = f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body
        chunked = http(b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body),
                       headers={"Transfer-Encoding": "chunked", "Content-Length": str(len(body))}, length=False)
        for response in (twice, chunked):
            with patch.object(probe.socket, "socket", side_effect=Sockets(MemorySocket(response))):
                self.assertEqual(probe.inspect_endpoint(URL, "demo")["reason"], "invalid_http_response")


class SilentServiceTest(unittest.TestCase):
    def test_an_open_but_silent_port_is_explained(self):
        for language in cli_text.LANGUAGES:
            details = {cli._check_result("not_api", context="wsl", reason=reason, language=language)["detail"]
                       for reason in (None, "http_timeout", "http_interrupted")}
            self.assertEqual(len(details), 3, details)


class SavedReportTest(CommandLineCase):
    def test_files_saved_by_windows_powershell_are_readable(self):
        # In Windows PowerShell 5.1, ">" writes UTF-16 with a byte order mark.
        for name, encode in (("le", lambda text: b"\xff\xfe" + text.encode("utf-16-le")),
                             ("be", lambda text: b"\xfe\xff" + text.encode("utf-16-be"))):
            with self.subTest(name):
                sides = [self.snapshot(context) for context in ("windows", "wsl")]
                for path in sides:
                    path.write_bytes(encode(path.read_text(encoding="utf-8")))
                self.assertEqual(self.run_cli("report", "--input", sides[0])[0], 0)
                self.assertEqual(self.run_cli("compare", "--windows", sides[0], "--wsl", sides[1])[0], 0)

    def test_text_comparison_names_the_unreadable_file(self):
        code, output, _ = self.run_cli("compare", "--windows", self.snapshot("windows"), "--wsl", self.directory / "none.json")
        self.assertEqual(code, 2)
        self.assertIn("windows: ok\n", output)
        self.assertIn("wsl: invalid_report\n", output)

    def test_swapped_files_are_pointed_out(self):
        windows, wsl = self.snapshot("windows"), self.snapshot("wsl")
        for language in cli_text.LANGUAGES:
            code, _, errors = self.run_cli("compare", "--windows", wsl, "--wsl", windows, "--lang", language)
            self.assertEqual((code, errors), (2, cli_text.TEXT[language]["swapped"] + "\n"))

    def test_nt_object_paths_are_refused_like_other_device_paths(self):
        with patch.object(cli.os, "open", side_effect=AssertionError("unexpected file access")):
            for path in ("\\??\\C:\\report.json", "/??/C:/report.json", "\\\\?\\C:\\report.json",
                         "\\\\server\\share\\report.json", "//server/share/report.json"):
                with self.subTest(path=path), self.assertRaises(cli.InvalidInput):
                    cli._read_json_file(path)


class UnexpectedFailureTest(CommandLineCase):
    def test_an_internal_error_returns_two_without_details(self):
        with patch.object(cli, "_run_check", side_effect=RuntimeError("private detail")):
            code, output, errors = self.run_cli("check", "--config", "any.json")
        self.assertEqual((code, output, errors), (2, "", cli_text.TEXT["en"]["check_failed"] + "\n"))


class HtmlAdviceTest(unittest.TestCase):
    def test_transient_and_redirect_answers_do_not_blame_the_address(self):
        for language in cli_text.LANGUAGES:
            pages = {}
            for code in (200, 302, 429, 500, 503):
                snapshot = cli._check_result("not_api", context="windows", http_status=code)
                pages[code] = report_html.render_report({**snapshot, "language": language}).replace(str(code), "")
            generic = report_html._STATUS["not_api"][3 if language == "fr" else 4]
            for code in (302, 429, 500):
                self.assertNotIn(report_html._e(generic), pages[code])
            self.assertEqual(pages[500], pages[503])
            self.assertEqual(len(set(pages.values())), 4)


class ConsoleTest(unittest.TestCase):
    def run_module(self, encoding, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "local_ai_doctor", *args], cwd=ROOT, capture_output=True, timeout=30,
            env={**os.environ, "PYTHONIOENCODING": encoding, "PYTHONUTF8": "0"},
        )

    def test_limited_code_pages_never_change_the_exit_code(self):
        for encoding in ("cp850", "cp932", "ascii"):
            for args, expected in ((("check", "--config", "missing.json"), 2), (("demo",), 0), (("--help",), 0)):
                with self.subTest(encoding=encoding, args=args):
                    done = self.run_module(encoding, "--lang", "fr", *args)
                    self.assertEqual((done.returncode, done.stderr), (expected, b""))

    def test_help_documents_the_exit_codes(self):
        for language in cli_text.LANGUAGES:
            for args in ((), ("check",), ("compare",), ("report",)):
                output = self.run_module("utf-8", *args, "--lang", language, "--help").stdout.decode("utf-8")
                for line in cli_text.TEXT[language]["exit_codes"].splitlines():
                    self.assertIn(line, output)


if __name__ == "__main__":
    unittest.main()
