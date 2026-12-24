"""Exercise the transport through in-memory sockets, never a live network."""

import json
import socket
import unittest
from unittest.mock import patch

from local_ai_doctor import probe


class MemorySocket:
    def __init__(self, response=b"", *, outcome=None, receive_limit=None):
        self.response = response
        self.outcome = outcome
        self.receive_limit = receive_limit
        self.addresses = []
        self.requests = []
        self.timeouts = []
        self.receives = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def connect(self, address):
        self.addresses.append(address)
        if self.outcome is not None:
            raise self.outcome

    def settimeout(self, value):
        self.timeouts.append(value)

    def sendall(self, request):
        self.requests.append(request)

    def recv_into(self, buffer):
        self.receives += 1
        limit = self.receive_limit if self.receive_limit is not None else len(buffer)
        n = min(len(buffer), len(self.response), limit)
        buffer[:n], self.response = self.response[:n], self.response[n:]
        return n


def http(body=b"", *, status="200 OK", headers=None, length=True):
    header = f"HTTP/1.1 {status}\r\n"
    if length:
        header += f"Content-Length: {len(body)}\r\n"
    for name, value in (headers or {}).items():
        header += f"{name}: {value}\r\n"
    return (header + "\r\n").encode("ascii") + body


def model_response(*ids):
    return http(json.dumps({"data": [{"id": name} for name in ids]}).encode())


class ProbeTest(unittest.TestCase):
    def send(self, response=b"", *, endpoint="http://127.0.0.1:8765/v1", model="demo"):
        fake = MemorySocket(response)
        with patch.object(probe.socket, "socket", return_value=fake) as open_socket:
            result = probe.inspect_endpoint(endpoint, model)
        return result, fake, open_socket

    def test_exact_single_request_and_sanitized_unique_sorted_models(self):
        result, fake, opening = self.send(
            model_response("zeta", "demo", "demo", "\x1b[31mhidden", "https://hidden", "other/../file"),
            endpoint="http://localhost:8765/v1",
        )
        self.assertEqual(
            set(result), {"status", "endpoint", "expected_model", "available_models", "detail",
                          "http_status", "reason", "similar_model"}
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["http_status"], 200)
        self.assertEqual(result["endpoint"], "http://127.0.0.1:8765/v1")
        self.assertEqual(result["expected_model"], "demo")
        self.assertEqual(result["available_models"], ["demo", "zeta"])
        opening.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM)
        self.assertEqual(fake.addresses, [("127.0.0.1", 8765)])
        self.assertEqual(len(fake.requests), 1)
        self.assertTrue(fake.requests[0].startswith(b"GET /v1/models HTTP/1.1\r\nHost: 127.0.0.1:8765\r\n"))
        self.assertTrue(fake.requests[0].endswith(b"\r\n\r\n"))
        self.assertNotIn(b"Authorization:", fake.requests[0])
        self.assertNotIn(b"demo", fake.requests[0])

    def test_ipv6_is_explicit_and_never_uses_name_resolution(self):
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS")):
            result, fake, opening = self.send(
                model_response("demo"), endpoint="http://[::1]:8999/v1"
            )
        self.assertEqual(result["status"], "ok")
        opening.assert_called_once_with(socket.AF_INET6, socket.SOCK_STREAM)
        self.assertEqual(fake.addresses, [("::1", 8999, 0, 0)])
        self.assertIn(b"Host: [::1]:8999\r\n", fake.requests[0])

    def test_rejects_noncanonical_addresses_without_echo_or_network(self):
        invalid = (
            "https://127.0.0.1:8765/v1",
            "http://127.0.0.1/v1",
            "http://127.0.0.1:0/v1",
            "http://127.0.0.1:65536/v1",
            "http://127.0.0.2:8765/v1",
            "http://127.1:8765/v1",
            "http://example.test:8765/v1",
            "http://127.0.0.1.example.test:8765/v1",
            "http://user:credential@127.0.0.1:8765/v1",
            "http://127.0.0.1:8765/v1?credential=secret",
            "http://127.0.0.1:8765/v1#",
            "http://127.0.0.1:8765/v1/",
            "http://127.0.0.1:8765/%76%31",
            "http://127.0.0.1:8765/v1\n",
            "http://[::1%25lo]:8765/v1",
            "http://[::ffff:127.0.0.1]:8765/v1",
        )
        with patch.object(probe.socket, "socket") as opening:
            for endpoint in invalid:
                with self.subTest(endpoint=endpoint):
                    result = probe.inspect_endpoint(endpoint, "demo")
                    self.assertEqual(result["status"], "invalid_config")
                    self.assertEqual(result["endpoint"], "")
            opening.assert_not_called()

    def test_invalid_model_and_timeout_fail_before_network(self):
        with patch.object(probe.socket, "socket") as opening:
            for invalid in ("", "line\ncontrol", "C:/opaque/file", "z" * 129):
                result = probe.inspect_endpoint("http://127.0.0.1:1/v1", invalid)
                self.assertEqual(result["status"], "invalid_config")
                self.assertEqual(result["expected_model"], "")
            for timeout in (0, -1, 5.01, float("inf"), float("nan"), True, "1.5"):
                result = probe.inspect_endpoint("http://127.0.0.1:1/v1", "demo", timeout)
                self.assertEqual(result["status"], "invalid_config")
            opening.assert_not_called()

    def test_redirect_is_never_followed_or_echoed(self):
        result, fake, opening = self.send(
            http(status="302 Found", headers={"Location": "http://other.invalid/private-path"})
        )
        self.assertEqual(result["status"], "not_api")
        self.assertNotIn("private-path", repr(result))
        self.assertEqual(len(fake.requests), 1)
        opening.assert_called_once()

    def test_known_http_status_preserves_auth_vs_missing_route_without_response_data(self):
        for code, text in (("401", "Unauthorized"), ("403", "Forbidden"), ("404", "Not Found")):
            with self.subTest(code=code):
                result, fake, opening = self.send(http(
                    b"dummy response body", status=f"{code} {text}",
                    headers={"X-Internal-Label": "dummy response header"},
                ))
                self.assertEqual(result["status"], "not_api")
                self.assertEqual(result["http_status"], int(code))
                self.assertNotIn("dummy response", repr(result))
                self.assertEqual(len(fake.requests), 1)
                opening.assert_called_once()

    def test_response_body_deadline_does_not_discard_observed_status(self):
        class BodyTimeoutSocket(MemorySocket):
            def recv_into(self, buffer):
                if not self.response:
                    raise socket.timeout("dummy lower-level detail")
                return super().recv_into(buffer)

        fake = BodyTimeoutSocket(http(length=False, headers={"Content-Length": "24"}))
        with patch.object(probe.socket, "socket", return_value=fake) as opening:
            result = probe.inspect_endpoint("http://127.0.0.1:8765/v1", "demo")
        self.assertEqual((result["status"], result["http_status"], result["reason"]),
                         ("not_api", 200, "response_timeout"))
        self.assertNotIn("dummy lower-level detail", repr(result))
        self.assertEqual(len(fake.requests), 1)
        opening.assert_called_once()

    def test_all_network_io_obeys_one_deadline(self):
        fake = MemorySocket(model_response("demo"), receive_limit=5)
        with patch.object(probe.socket, "socket", return_value=fake), patch.object(
            probe.time, "monotonic", side_effect=(10, 10.1, 10.2, 10.3, 11.6)
        ):
            result = probe.inspect_endpoint("http://127.0.0.1:8765/v1", "demo", timeout=1.5)
        self.assertEqual((result["status"], result["http_status"], result["reason"]),
                         ("not_api", None, "http_timeout"))
        self.assertEqual(fake.receives, 1)
        self.assertEqual(fake.timeouts, sorted(fake.timeouts, reverse=True))

    def test_connection_errors_do_not_echo_arbitrary_exception_text(self):
        fake = MemorySocket(outcome=ConnectionRefusedError("private diagnostic detail"))
        with patch.object(probe.socket, "socket", return_value=fake):
            result = probe.inspect_endpoint("http://127.0.0.1:1/v1", "demo")
        self.assertEqual(result["status"], "unreachable")
        self.assertIsNone(result["http_status"])
        self.assertEqual(result["reason"], "connect_refused")
        self.assertNotIn("private", repr(result))
        self.assertEqual(fake.requests, [])

    def test_connection_timeout_and_other_failures_never_look_like_refusal(self):
        for error, reason in (
            (TimeoutError("fixture"), "connect_timeout"),
            (OSError(10060, "Winsock fixture"), "connect_timeout"),
            (OSError(10061, "Winsock fixture"), "connect_refused"),
            (OSError("other fixture"), "connect_failed"),
        ):
            with self.subTest(reason=reason):
                fake = MemorySocket(outcome=error)
                with patch.object(probe.socket, "socket", return_value=fake):
                    result = probe.inspect_endpoint("http://127.0.0.1:8765/v1", "demo")
                self.assertEqual((result["status"], result["http_status"], result["reason"]),
                                 ("unreachable", None, reason))
                self.assertEqual(fake.requests, [])
                self.assertNotIn("fixture", repr(result))

    def test_connected_eof_reset_invalid_http_and_send_timeout_are_not_refusal(self):
        class ResetSocket(MemorySocket):
            def recv_into(self, buffer):
                raise ConnectionResetError("dummy reset")

        class SendTimeoutSocket(MemorySocket):
            def sendall(self, request):
                super().sendall(request)
                raise TimeoutError("dummy send timeout")

        for fake, reason in (
            (MemorySocket(b""), "http_interrupted"),
            (ResetSocket(), "http_interrupted"),
            (MemorySocket(b"arbitrary status line\r\n"), "invalid_http_response"),
            (SendTimeoutSocket(), "http_timeout"),
        ):
            with self.subTest(reason=reason):
                with patch.object(probe.socket, "socket", return_value=fake) as opening:
                    result = probe.inspect_endpoint("http://127.0.0.1:8765/v1", "demo")
                self.assertEqual((result["status"], result["http_status"], result["reason"]),
                                 ("not_api", None, reason))
                self.assertEqual(len(fake.requests), 1)
                self.assertNotIn("dummy", repr(result))
                opening.assert_called_once()

    def test_oversized_and_incomplete_body_are_not_parsed(self):
        for response in (
            http(b"{}", length=False, headers={"Content-Length": str(probe._MAX_BODY + 1)}),
            http(b"x" * (probe._MAX_BODY + 1), length=False),
            http(b"{}", length=False, headers={"Content-Length": "50"}),
            http(b"{}", headers={"Content-Encoding": "gzip"}),
        ):
            with self.subTest(response_prefix=response[:100]):
                with patch.object(probe.json, "loads", side_effect=AssertionError("JSON parse")):
                    result, _, _ = self.send(response)
                self.assertEqual(result["status"], "not_api")

    def test_invalid_shape_and_model_missing_are_distinct(self):
        for response in (http(b"{}"), http(b'{"data":[{}]}'), http(b"not json"), b"broken HTTP"):
            self.assertEqual(self.send(response)[0]["status"], "not_api")
        for response in (model_response("unrelated"), model_response()):
            result, _, _ = self.send(response)
            self.assertEqual(result["status"], "model_missing")

    def test_models_capped_without_losing_expected_match(self):
        result, _, _ = self.send(model_response(*(f"a{i:03}" for i in range(120)), "zz"), model="zz")
        self.assertEqual(result["status"], "ok")
        self.assertIn("zz", result["available_models"])
        self.assertEqual(len(result["available_models"]), 100)
