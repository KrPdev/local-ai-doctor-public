"""Model chooser: exercise the shared HTTP parser with an in-memory socket."""

import contextlib
import io
import json
import socket
import unittest
from unittest.mock import patch

from local_ai_doctor import probe


class FixtureSocket:
    def __init__(self, wire):
        self.wire = io.BytesIO(wire)
        self.connections = []
        self.requests = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def settimeout(self, value):
        if not 0 < value <= 5:
            raise AssertionError("Invalid fixture socket timeout")

    def connect(self, address):
        self.connections.append(address)

    def sendall(self, request):
        self.requests.append(request)

    def recv_into(self, buffer):
        data = self.wire.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def response(body=b"", code=200, headers=()):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode("utf-8")
    fields = (*headers, f"Content-Length: {len(body)}")
    head = (f"HTTP/1.1 {code} Fixture\r\n" + "\r\n".join(fields) + "\r\n\r\n").encode("ascii")
    return head + body


def served(*ids):
    return response({"data": [{"id": identifier} for identifier in ids]})


class ModelChooserTransportTests(unittest.TestCase):
    def fetch(self, wire, endpoint="http://127.0.0.1:8080/v1"):
        sock = FixtureSocket(wire)
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(probe.socket, "socket", return_value=sock) as connect, patch.object(
            probe.socket, "getaddrinfo", side_effect=AssertionError("Unexpected DNS")
        ), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            value = probe.fetch_model_catalog(endpoint)
        address = ("::1", 8080, 0, 0) if "[::1]" in endpoint else ("127.0.0.1", 8080)
        family = socket.AF_INET6 if "[::1]" in endpoint else socket.AF_INET
        authority = "[::1]:8080" if "[::1]" in endpoint else "127.0.0.1:8080"
        connect.assert_called_once_with(family, socket.SOCK_STREAM)
        self.assertEqual(sock.connections, [address])
        self.assertEqual(
            sock.requests,
            [f"GET /v1/models HTTP/1.1\r\nHost: {authority}\r\n"
             "Accept: application/json\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n".encode("ascii")],
        )
        self.assertTrue(sock.closed)
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", ""))
        self.assertEqual(set(value), {"status", "model_ids", "http_status", "reason"})
        return value

    def test_exact_case_deduplication_and_no_other_server_fields(self):
        value = self.fetch(response({"data": [
            {"id": "Vendor/Model:Tag", "description": "response-only"},
            {"id": "vendor/model:tag"},
            {"id": "Vendor/Model:Tag"},
        ], "other": "response-only"}, headers=("Set-Cookie: response-only",)))
        self.assertEqual(value, {
            "status": "ok", "model_ids": ("Vendor/Model:Tag", "vendor/model:tag"), "http_status": 200, "reason": None,
        })

    def test_ipv6_and_localhost_send_only_literal_loopback_requests(self):
        for endpoint in ("http://[::1]:8080/v1", "http://localhost:08080/v1"):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.fetch(served(), endpoint)["model_ids"], ())

    def test_invalid_urls_and_timeouts_do_not_open_a_socket(self):
        with patch.object(probe.socket, "socket", side_effect=AssertionError("Unexpected socket")):
            for endpoint in (
                "https://127.0.0.1:8080/v1", "http://127.0.0.1:0/v1", "http://127.0.0.1:8080",
                "http://127.0.0.1:65536/v1", "http://127.0.0.1:8080/v1?q=more", "http://192.0.2.1:8080/v1",
                "http://user@localhost:8080/v1", "http://localhost:8080/v1#fragment",
                "http://127.0.0.1.example:8080/v1", None,
            ):
                with self.subTest(endpoint=endpoint):
                    out = probe.fetch_model_catalog(endpoint)
                    self.assertEqual(out, {
                        "status": "invalid_config", "model_ids": (), "http_status": None, "reason": None,
                    })
            for timeout in (True, 0, 6, float("nan"), "1"):
                with self.subTest(timeout=timeout):
                    self.assertEqual(probe.fetch_model_catalog("http://127.0.0.1:8080/v1", timeout)["status"],
                                     "invalid_config")

    def test_redirect_sends_one_request_only_and_hides_location(self):
        value = self.fetch(response(code=302, headers=("Location: https://example.invalid/fixture",)))
        self.assertEqual(value, {"status": "not_api", "model_ids": (), "http_status": 302, "reason": "redirect_not_followed"})

    def test_auth_failure_sends_no_credentials_and_hides_body(self):
        for status, reason in (
            (401, "auth_required"), (403, "forbidden"), (404, "wrong_route"),
            (429, "rate_limited"), (503, "server_error"), (204, "unexpected_http_status"),
        ):
            with self.subTest(status=status):
                value = self.fetch(response(b"response-only", code=status))
                self.assertEqual(value, {
                    "status": "not_api", "model_ids": (), "http_status": status, "reason": reason,
                })

    def test_rejects_bad_json_and_ambiguous_shape(self):
        for body in (b'{"data":[],"data":[]}', b'{"data":false}', b"<html>fixture</html>", b'{"data":NaN}'):
            with self.subTest(body=body):
                value = self.fetch(response(body))
                self.assertEqual(value, {
                    "status": "not_api", "model_ids": (), "http_status": 200, "reason": "model_catalog_shape",
                })

    def test_skips_unsafe_rows_and_does_not_report_invalid_only_as_empty_success(self):
        invalid = ("http://example.invalid", "a/../b", "c:/a", "trailing ", "control\ntext", "\xe9", "a"*129, None)
        value = self.fetch(served(*invalid, "Good/Model:Exact"))
        self.assertEqual(value, {
            "status": "ok", "model_ids": ("Good/Model:Exact",), "http_status": 200,
            "reason": "model_catalog_incomplete",
        })
        only_invalid = self.fetch(served(*invalid))
        self.assertEqual(only_invalid, {
            "status": "not_api", "model_ids": (), "http_status": 200, "reason": "model_catalog_incomplete",
        })
        self.assertEqual(self.fetch(served()), {"status": "ok", "model_ids": (), "http_status": 200, "reason": None})

    def test_caps_unique_safe_ids(self):
        model_ids = tuple(f"model-{i:03d}" for i in range(120))
        value = self.fetch(served(*reversed(model_ids), model_ids[-1]))
        self.assertEqual(value["model_ids"], model_ids[:100])
        self.assertEqual(value["reason"], "model_catalog_truncated")

    def test_rejects_giant_or_encoded_response_without_ids(self):
        for wire, reason in (
            (response(b"x" * (probe._MAX_BODY + 1)), "response_too_large"),
            (response(b'{"data":[]}', headers=("Content-Encoding: gzip",)), "unsupported_content_encoding"),
            (b"HTTP/1.1 200 Fixture\r\nContent-Length: 21\r\n\r\n{}", "response_incomplete"),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(self.fetch(wire), {
                    "status": "not_api", "model_ids": (), "http_status": 200, "reason": reason,
                })

    def test_unreachable_and_timeout_do_not_expose_exception_text(self):
        endpoint = "http://127.0.0.1:8080/v1"
        class RefusedSocket(FixtureSocket):
            def connect(self, address):
                super().connect(address)
                raise ConnectionRefusedError("private fixture text")

        refused = RefusedSocket(b"")
        with patch.object(probe.socket, "socket", return_value=refused):
            value = probe.fetch_model_catalog(endpoint)
        self.assertEqual(value, {
            "status": "unreachable", "model_ids": (), "http_status": None, "reason": "connect_refused",
        })
        self.assertEqual(refused.requests, [])

        class TimeoutSocket(FixtureSocket):
            def recv_into(self, buffer):
                amount = super().recv_into(buffer)
                if amount == 0:
                    raise TimeoutError("private fixture text")
                return amount

        wire = b"HTTP/1.1 200 Fixture\r\nContent-Length: 21\r\n\r\n{}"
        with patch.object(probe.socket, "socket", return_value=TimeoutSocket(wire)):
            value = probe.fetch_model_catalog(endpoint)
        self.assertEqual(value, {
            "status": "not_api", "model_ids": (), "http_status": 200, "reason": "response_timeout",
        })

        no_http = TimeoutSocket(b"")
        with patch.object(probe.socket, "socket", return_value=no_http):
            value = probe.fetch_model_catalog(endpoint)
        self.assertEqual(value, {
            "status": "not_api", "model_ids": (), "http_status": None, "reason": "http_timeout",
        })
        self.assertEqual(len(no_http.requests), 1)

    def test_existing_diagnostic_preserves_partial_and_limit_behavior(self):
        endpoint = "http://127.0.0.1:8080/v1"
        with patch.object(probe.socket, "socket", return_value=FixtureSocket(served("yes", None))):
            found = probe.inspect_endpoint(endpoint, "yes")
        with patch.object(probe.socket, "socket", return_value=FixtureSocket(served("yes", None))):
            missing = probe.inspect_endpoint(endpoint, "no")
        self.assertEqual(found["status"], "ok")
        self.assertEqual(found["available_models"], ["yes"])
        self.assertEqual(missing["status"], "not_api")
        self.assertEqual(missing["reason"], "model_catalog_incomplete")
        ids = tuple(f"model-{i:03d}" for i in range(101))
        with patch.object(probe.socket, "socket", return_value=FixtureSocket(served(*ids))):
            last = probe.inspect_endpoint(endpoint, ids[-1])
        self.assertEqual(last["status"], "ok")
        self.assertEqual(last["available_models"], [*ids[:99], ids[-1]])
