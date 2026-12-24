"""Opt-in CLI integration checks against disposable literal loopback fixtures.

Set LOCAL_AI_DOCTOR_LOOPBACK_TESTS=1 before running unittest discovery. All
HTTP bytes and config contexts here are synthetic; no actual runtime, Windows
host, WSL instance, API credential or non-loopback listener is exercised.
"""

from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import socket
from socketserver import BaseRequestHandler, TCPServer
import subprocess
import sys
import tempfile
import threading
import unittest

from local_ai_doctor.system_context import execution_context


_ROOT = Path(__file__).resolve().parents[1]
_MODEL = "fixture-runtime/model:local"
_OTHER_MODEL = "fixture-catalog/extra:tiny"
_PRIVATE_TEXT = "fixture-secret-never-print"
_LOOPBACK = "127.0.0.1"
_IPV6_LOOPBACK = "::1"
_TOGGLE = "LOCAL_AI_DOCTOR_LOOPBACK_TESTS"
_CHECK_KEYS = frozenset({
    "result_version", "mode", "context", "status", "duration_ms", "http_status",
    "network_used", "detail", "endpoint_fingerprint", "expected_model_fingerprint",
})


def _catalog(*models, owner="fixture-owner"):
    # Compatible GET /v1/models envelope, but entirely invented IDs and metadata.
    return json.dumps({
        "object": "list",
        "data": [
            {"id": model, "object": "model", "created": 1700000000, "owned_by": owner}
            for model in models
        ],
    }).encode("utf-8")


class _FixtureHandler(BaseRequestHandler):
    def handle(self):
        self.request.settimeout(1.0)
        rows = []
        try:
            with self.request.makefile("rb") as request:
                for _ in range(16):
                    line = request.readline(4097)
                    if line in (b"", b"\r\n"):
                        break
                    rows.append(line.rstrip(b"\r\n"))
                    if len(line) > 4096:
                        break
            self.server.requests.append(tuple(rows))
            code, headers, body, hold_open = self.server.response
            fields = {
                "Content-Type": "application/json",
                "Content-Length": str(len(body) + (5 if hold_open else 0)),
                "Connection": "close",
                "X-Fixture-Sentinel": _PRIVATE_TEXT,
                **headers,
            }
            # Intentional fixture reason phrase: it must not appear in reports.
            head = (
                f"HTTP/1.1 {code} {_PRIVATE_TEXT}\r\n"
                + "".join(f"{key}: {value}\r\n" for key, value in fields.items())
                + "\r\n"
            )
            self.request.sendall(head.encode("ascii") + body)
            if hold_open:
                self.server.release.wait(timeout=10)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            # A bounded CLI can drop a response while the fixture is writing it.
            pass


class _IPv6Server(TCPServer):
    address_family = socket.AF_INET6


@unittest.skipUnless(os.environ.get(_TOGGLE) == "1", f"set {_TOGGLE}=1 for loopback fixtures")
class LoopbackCliTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="doctor-loopback-test-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    @contextmanager
    def _listener(self, code, body, *, headers=None, ipv6=False, hold_open=False):
        server_type, host = (_IPv6Server, _IPV6_LOOPBACK) if ipv6 else (TCPServer, _LOOPBACK)
        try:
            server = server_type((host, 0), _FixtureHandler)
        except PermissionError:
            self.skipTest("This environment does not allow an ephemeral loopback listener.")
        except OSError as error:
            if ipv6 and error.errno in {errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL, errno.EPROTONOSUPPORT}:
                self.skipTest("IPv6 loopback is not available.")
            raise
        with server:
            server.requests = []
            server.release = threading.Event()
            endpoint_host = f"[{host}]" if ipv6 else host
            authority = f"{endpoint_host}:{server.server_address[1]}"
            extra_headers = dict(headers or {})
            if "Location" in extra_headers:
                extra_headers["Location"] = extra_headers["Location"].replace("{authority}", authority)
            server.response = (code, extra_headers, body, hold_open)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            try:
                yield f"http://{authority}/v1", server
            finally:
                server.release.set()
                server.shutdown()
                thread.join(timeout=3)
                if thread.is_alive():
                    self.fail("Synthetic loopback listener did not shut down.")

    def _cli(self, *args):
        return subprocess.run(
            [sys.executable, "-E", "-s", "-B", "-X", "utf8", "-m", "local_ai_doctor", *args],
            cwd=_ROOT, check=False, capture_output=True, encoding="utf-8", timeout=10,
        )

    def _checked_report(self, endpoint, context, *, status, code, expected=_MODEL, timeout_ms=1500):
        # Doctor refuses a label for the other system. Run the check under this
        # system's own label, then relabel the synthetic report as requested.
        actual = execution_context()
        declared = actual if actual in ("windows", "wsl") else context
        label = f"{declared}.config.json"
        # Start with the project's advertised config templates, changing only synthetic values.
        config = json.loads((_ROOT / "examples" / label).read_text(encoding="utf-8"))
        self.assertEqual(config["context"], declared)
        config["endpoint"].update(url=endpoint, expected_model=expected, timeout_ms=timeout_ms)
        path = self.scratch / label
        path.write_text(json.dumps(config), encoding="utf-8")
        check = self._cli("check", "--config", str(path), "--json")
        self.assertEqual(check.returncode, {"ok": 0, "invalid_config": 2}.get(status, 1))
        self.assertEqual(check.stderr, "")
        for private in (_MODEL, _OTHER_MODEL, _PRIVATE_TEXT, endpoint, str(path), "fixture-owner"):
            self.assertNotIn(private, check.stdout)
        value = json.loads(check.stdout)
        self.assertEqual(set(value), _CHECK_KEYS)
        self.assertEqual(value["result_version"], 1)
        self.assertEqual(value["mode"], "check")
        self.assertEqual(value["context"], declared)
        value["context"] = context
        self.assertEqual(value["status"], status)
        self.assertEqual(value["http_status"], code)
        self.assertIs(value["network_used"], status != "invalid_config")
        if status != "invalid_config":
            self.assertIsInstance(value["duration_ms"], int)
            self.assertRegex(value["endpoint_fingerprint"], r"^[0-9a-f]{64}$")
            self.assertRegex(value["expected_model_fingerprint"], r"^[0-9a-f]{64}$")
        else:
            self.assertIsNone(value["duration_ms"])
            self.assertIsNone(value["endpoint_fingerprint"])
            self.assertIsNone(value["expected_model_fingerprint"])
        report_path = self.scratch / f"{context}.report.json"
        report_path.write_text(json.dumps(value), encoding="utf-8")
        return report_path, value

    def _assert_one_probe(self, server, endpoint):
        self.assertEqual(len(server.requests), 1)
        first, *headers = server.requests[0]
        self.assertEqual(first, b"GET /v1/models HTTP/1.1")
        self.assertCountEqual(headers, [
            f"Host: {endpoint[7:-3]}".encode("ascii"),
            b"Accept: application/json",
            b"Accept-Encoding: identity",
            b"Connection: close",
        ])

    def test_two_independent_runtime_style_configs_keep_v1_comparison(self):
        with self._listener(200, _catalog(_MODEL)) as (left_endpoint, left_server):
            with self._listener(200, _catalog(_OTHER_MODEL, _MODEL, owner="fixture-local-runner")) as (
                right_endpoint, right_server
            ):
                left, _ = self._checked_report(left_endpoint, "windows", status="ok", code=200)
                right, _ = self._checked_report(right_endpoint, "wsl", status="ok", code=200)
                compare = self._cli("compare", "--windows", str(left), "--wsl", str(right), "--json")
        self.assertEqual(compare.returncode, 0)
        self.assertEqual(compare.stderr, "")
        summary = json.loads(compare.stdout)
        self.assertEqual(summary["compare_version"], 1)
        self.assertEqual(summary["mode"], "compare")
        self.assertIs(summary["network_used"], False)
        self.assertEqual(summary["status"], "reachable_both")
        self.assertEqual(summary["left"], {"context": "windows", "status": "ok"})
        self.assertEqual(summary["right"], {"context": "wsl", "status": "ok"})
        self.assertEqual(summary["reachability"], "both")
        self.assertEqual(summary["endpoint_relation"], "different")
        self.assertEqual(summary["model_relation"], "same")
        self.assertNotIn(_MODEL, compare.stdout)
        self.assertNotIn(left_endpoint, compare.stdout)
        self.assertNotIn(right_endpoint, compare.stdout)
        self.assertNotIn("fingerprint", compare.stdout)
        self._assert_one_probe(left_server, left_endpoint)
        self._assert_one_probe(right_server, right_endpoint)

    def test_exact_model_absent_from_compatible_catalog(self):
        with self._listener(200, _catalog(_OTHER_MODEL)) as (endpoint, server):
            self._checked_report(endpoint, "wsl", status="model_missing", code=200)
        self._assert_one_probe(server, endpoint)

    def test_status_distinguishes_authentication_forbidden_and_route_not_found(self):
        for code, hint in ((401, "authentication"), (403, "denied access"), (404, "not found")):
            with self.subTest(http_status=code):
                with self._listener(code, b'{"error":"fixture-secret-never-print"}') as (endpoint, server):
                    _, report = self._checked_report(endpoint, "wsl", status="not_api", code=code)
                self.assertIn(hint, report["detail"])
                self._assert_one_probe(server, endpoint)

    def test_http_seen_even_if_body_exceeds_deadline(self):
        with self._listener(200, b'{"data":[', hold_open=True) as (endpoint, server):
            _, report = self._checked_report(endpoint, "windows", status="not_api", code=200, timeout_ms=800)
        self.assertIn("deadline", report["detail"])
        self._assert_one_probe(server, endpoint)

    def test_redirect_is_not_followed_even_when_target_is_loopback(self):
        with self._listener(200, _catalog(_MODEL)) as (trap_endpoint, trap):
            with self._listener(302, b"", headers={"Location": trap_endpoint + "/models"}) as (endpoint, server):
                self._checked_report(endpoint, "wsl", status="not_api", code=302)
        self.assertEqual(trap.requests, [])
        self._assert_one_probe(server, endpoint)

    def test_no_listening_socket_yields_unreachable_without_http_status(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as bound:
            try:
                bound.bind((_LOOPBACK, 0))
            except PermissionError:
                self.skipTest("This environment does not allow an ephemeral loopback bind.")
            endpoint = f"http://{_LOOPBACK}:{bound.getsockname()[1]}/v1"
            self._checked_report(endpoint, "wsl", status="unreachable", code=None)

    def test_ipv6_literal_uses_ipv6_loopback_if_available(self):
        with self._listener(200, _catalog(_MODEL), ipv6=True) as (endpoint, server):
            self._checked_report(endpoint, "wsl", status="ok", code=200)
        self._assert_one_probe(server, endpoint)

    def test_wrong_local_config_suffix_sends_no_request(self):
        with self._listener(200, _catalog(_MODEL)) as (endpoint, server):
            self._checked_report(endpoint + "/models", "windows", status="invalid_config", code=None)
        self.assertEqual(server.requests, [])

