"""Validate checked-in examples offline; no service, credentials, or network."""

import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
RESULT_KEYS = {
    "result_version", "mode", "context", "status", "duration_ms",
    "http_status", "network_used", "detail", "endpoint_fingerprint",
    "expected_model_fingerprint",
}


def load_example(name):
    with (EXAMPLES / name).open(encoding="utf-8") as source:
        return json.load(source)


class ExamplesTest(unittest.TestCase):
    def test_examples_are_loopback_configurations_with_declared_contexts(self):
        for context in ("windows", "wsl"):
            with self.subTest(context=context):
                config = load_example(f"{context}.config.json")
                self.assertEqual(set(config), {"config_version", "context", "endpoint"})
                self.assertEqual(config["config_version"], 1)
                self.assertEqual(config["context"], context)
                endpoint = config["endpoint"]
                self.assertEqual(set(endpoint), {"url", "expected_model", "timeout_ms"})
                url = urlsplit(endpoint["url"])
                self.assertEqual(url.scheme, "http")
                self.assertEqual(url.hostname, "127.0.0.1")
                self.assertEqual(url.port, 8765)
                self.assertEqual(url.path, "/v1")
                self.assertFalse(any((url.username, url.password, url.query, url.fragment)))
                self.assertEqual(endpoint["expected_model"], "example-qwen")
                self.assertLessEqual(100, endpoint["timeout_ms"])
                self.assertLessEqual(endpoint["timeout_ms"], 5000)

    def test_demo_result_is_explicitly_synthetic(self):
        result = load_example("demo.result.json")
        self.assertEqual(set(result), RESULT_KEYS)
        self.assertEqual(result["result_version"], 1)
        self.assertEqual(result["mode"], "demo")
        self.assertIsNone(result["context"])
        self.assertEqual(result["status"], "ok")
        self.assertIs(result["network_used"], False)
        self.assertIsNone(result["endpoint_fingerprint"])
        self.assertIsNone(result["expected_model_fingerprint"])
        self.assertEqual(result["http_status"], 200)
        self.assertGreaterEqual(result["duration_ms"], 0)


if __name__ == "__main__":
    unittest.main()
