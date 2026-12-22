"""Model-catalog regressions: exclusively synthetic HTTP and in-memory sockets."""

import json
import socket
import unittest
from unittest.mock import patch

from local_ai_doctor import __main__ as cli
from local_ai_doctor import probe


class FakeCatalogSocket:
    def __init__(self, body):
        self.remaining = b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n" + body
        self.addresses = []
        self.requests = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def settimeout(self, _):
        return None

    def connect(self, address):
        self.addresses.append(address)

    def sendall(self, request):
        self.requests.append(request)

    def recv_into(self, buffer):
        count = min(len(self.remaining), len(buffer))
        buffer[:count], self.remaining = self.remaining[:count], self.remaining[count:]
        return count


class ModelCatalogTest(unittest.TestCase):
    def checked(self, body, model="fixture-org/alternate:dev"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        fake = FakeCatalogSocket(body)
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS prohibited")), \
             patch.object(probe.socket, "socket", return_value=fake) as open_socket:
            result = probe.inspect_endpoint("http://[::1]:18999/v1", model)
        open_socket.assert_called_once_with(socket.AF_INET6, socket.SOCK_STREAM)
        self.assertEqual(fake.addresses, [("::1", 18999, 0, 0)])
        self.assertEqual(len(fake.requests), 1)
        self.assertTrue(fake.requests[0].startswith(b"GET /v1/models HTTP/1.1\r\nHost: [::1]:18999\r\n"))
        self.assertNotIn(model.encode("ascii"), fake.requests[0])
        self.assertEqual(result["http_status"], 200)
        return result

    def test_native_shape_is_not_an_absent_model_or_a_fallback_request(self):
        result = self.checked({"models": [{"name": "local-model-from-native-response"}]})
        self.assertEqual((result["status"], result["reason"]), ("not_api", "model_catalog_shape"))
        self.assertNotIn("local-model-from-native-response", repr(result))

    def test_incomplete_catalogue_cannot_certify_absence(self):
        for malformed_row in ({}, {"id": None}, {"id": "unsafe response text"}, "opaque server text"):
            with self.subTest(malformed_row=malformed_row):
                result = self.checked({"data": [{"id": "fixture/other:dev"}, malformed_row]})
                self.assertEqual((result["status"], result["reason"]), ("not_api", "model_catalog_incomplete"))
                self.assertEqual(result["available_models"], [])

    def test_exact_match_still_succeeds_when_other_rows_are_unusable(self):
        result = self.checked({"data": [
            {"id": "unusable row with spaces"},
            {"id": "fixture-org/alternate:dev", "owned_by": "fictional-provider"},
        ]})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["available_models"], ["fixture-org/alternate:dev"])

    def test_explicit_empty_and_complete_nonmatching_catalogues_certify_absence(self):
        self.assertEqual(self.checked({"data": []})["status"], "model_missing")
        result = self.checked({"data": [{"id": "fixture-org/alternate:DEV"}]})
        self.assertEqual(result["status"], "model_missing", "Match must remain case-sensitive.")

    def test_ambiguous_duplicate_json_members_cannot_give_positive_or_negative_evidence(self):
        for body in (
            b'{"data":[],"data":[{"id":"fixture-org/alternate:dev"}]}',
            b'{"data":[{"id":"unknown-id","id":"fixture-org/alternate:dev"}]}',
        ):
            with self.subTest(body=body):
                result = self.checked(body)
                self.assertEqual((result["status"], result["reason"]), ("not_api", "model_catalog_shape"))
                self.assertNotIn("unknown-id", repr(result))

    def test_public_cli_has_fixed_hints_without_catalog_or_reason_fields(self):
        for reason, clue in (("model_catalog_shape", "data[].id"),
                             ("model_catalog_incomplete", "absence du modèle")):
            with self.subTest(reason=reason):
                result = cli._check_result("not_api", context="wsl", http_status=200, reason=reason, language="fr")
                self.assertEqual(set(result), cli.RESULT_KEYS)
                self.assertEqual(result["context"], "wsl")
                self.assertEqual(result["http_status"], 200)
                self.assertIn(clue, result["detail"])
                self.assertNotIn(reason, json.dumps(result))
        arbitrary = cli._check_result("not_api", context="wsl", http_status=200,
                                      reason="server-supplied-private-text")
        self.assertNotIn("server-supplied-private-text", json.dumps(arbitrary))


if __name__ == "__main__":
    unittest.main()
