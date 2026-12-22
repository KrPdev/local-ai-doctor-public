"""GUI logic can be exercised without Tk, a display, or a network."""

import contextlib
import io
import unittest
from unittest.mock import Mock, patch

from local_ai_doctor import gui
from local_ai_doctor.__main__ import InvalidInput


class GuiLogicTest(unittest.TestCase):
    def test_running_context_comes_from_os_and_kernel(self):
        self.assertEqual(gui.execution_context("win32", "10", ""), "windows")
        self.assertEqual(gui.execution_context("linux", "6.6.87-microsoft-standard-WSL2", ""), "wsl")
        self.assertEqual(gui.execution_context("linux", "6.8.1", "Ubuntu Linux"), "linux")
        self.assertEqual(gui.execution_context("darwin", "", ""), "macos")

    def test_file_profile_cannot_change_where_the_check_occurs(self):
        profile = Mock(return_value=("windows", "http://127.0.0.1:8765/v1", "synthetic", 0.75))
        probe = Mock(return_value={"status": "ok", "http_status": 200})
        request = gui.SubmittedInput("file", config_path="one-selected-file.json")
        self.assertEqual(gui.run_diagnostic(request, "wsl", load_profile=profile, probe=probe).status,
                         "context_mismatch")
        probe.assert_not_called()
        result = gui.run_diagnostic(request, "windows", load_profile=profile, probe=probe)
        self.assertEqual(result, gui.Diagnosis("ok", 200))
        probe.assert_called_once_with("http://127.0.0.1:8765/v1", "synthetic", timeout=0.75)
        self.assertEqual(profile.call_count, 2)

    def test_invalid_file_does_not_probe_and_reports_fixed_failure(self):
        probe = Mock()
        profile = Mock(side_effect=InvalidInput())
        request = gui.SubmittedInput("file", config_path="one-selected-file.json")
        self.assertEqual(gui.run_diagnostic(request, "windows", load_profile=profile, probe=probe).status,
                         "invalid_config")
        probe.assert_not_called()

    def test_manual_uses_shared_loopback_validation(self):
        request = gui.SubmittedInput("manual", endpoint="https://invalid.example/v1", expected_model="synthetic")
        with patch("local_ai_doctor.probe.socket.socket") as opening:
            self.assertEqual(gui.run_diagnostic(request, "wsl").status, "invalid_config")
        opening.assert_not_called()

    def test_privacy_discards_raw_probe_contents(self):
        request = gui.SubmittedInput("manual", endpoint="http://127.0.0.1:8765/v1", expected_model="synthetic")
        probe = Mock(return_value={
            "status": "not_api", "http_status": 401, "endpoint": "secret_endpoint",
            "expected_model": "secret_model", "detail": "secret_detail", "available_models": ["secret_list"],
        })
        result = gui.run_diagnostic(request, "wsl", probe=probe)
        self.assertEqual((result.status, result.http_status, result.hint), ("not_api", 401, "auth_required"))
        for language in ("fr", "en"):
            result_text = gui.result_text(result, "wsl", language)
            self.assertEqual(result_text[0], "HTTP 401")
            self.assertNotIn("secret", repr(result_text))
        probe.assert_called_once()

    def test_wsl_unreachable_guidance_does_not_claim_windows_is_down(self):
        result = gui.Diagnosis("unreachable")
        self.assertIn("only in Windows", gui.result_text(result, "wsl", "en")[3])
        self.assertIn("No generation was tested", gui.result_text(gui.Diagnosis("ok"), "windows", "en")[3])

    def test_unreachable_diagnosis_keeps_model_unknown_and_offers_recovery(self):
        for lang, legacy_start_advice in (
            ("fr", "Démarre le serveur du moteur s’il est arrêté"),
            ("en", "Start the engine’s server if it isn’t running"),
        ):
            for context in ("windows", "wsl"):
                with self.subTest(lang=lang, context=context):
                    _, models, model, advice = gui.result_text(gui.Diagnosis("unreachable"), context, lang)
                    t = gui.STRINGS[lang]
                    self.assertEqual((models, model), (t["no_test"], t["no_test"]))
                    self.assertNotIn(legacy_start_advice, advice)
                    self.assertIn(t["unreachable"], advice)
                    self.assertIn("port", advice)
                    self.assertEqual(t["unreachable_wsl"] in advice, context == "wsl")

    def test_only_one_job_and_only_main_thread_consumes_the_result(self):
        scheduled = []

        class FakeThread:
            def __init__(self, *, target, daemon):
                if not daemon:
                    raise AssertionError("worker should not keep app open")
                scheduled.append(target)

            def start(self):
                pass

        handler = Mock(return_value=gui.Diagnosis("ok"))
        job = gui.DiagnosticJob(handler=handler, thread_factory=FakeThread)
        entry = gui.SubmittedInput("manual", endpoint="http://127.0.0.1:8765/v1", expected_model="demo")
        self.assertTrue(job.start(entry, "windows"))
        self.assertFalse(job.start(entry, "wsl"))
        self.assertIsNone(job.take())
        handler.assert_not_called()
        scheduled.pop()()
        self.assertEqual(job.take(), gui.Diagnosis("ok"))
        self.assertFalse(job.busy)
        handler.assert_called_once_with(entry, "windows")

    def test_gui_factory_runs_on_supported_window_without_starting_a_probe(self):
        class FakeTclError(Exception):
            pass

        root = Mock()
        native = Mock(Tk=Mock(return_value=root), TclError=FakeTclError)
        factory = Mock()
        with patch("local_ai_doctor.probe.socket.socket") as opening:
            self.assertEqual(gui.main(["--lang", "en"], ui_provider=lambda: (native, Mock(), Mock()),
                                      context_provider=lambda: "windows", window_factory=factory), 0)
        opening.assert_not_called()
        root.mainloop.assert_called_once()
        self.assertEqual(factory.call_args.args[2:], ("windows", "en"))

    def test_return_is_bound_only_on_explicit_diagnose_control(self):
        window = object.__new__(gui.DoctorWindow)
        window.root = Mock()
        window.diagnose_button = Mock()
        window.file_button = Mock()
        window.address_entry = Mock()
        window.model_entry = Mock()
        window.modes = [Mock(), Mock()]
        window._start = Mock()
        window._bind_shortcuts()

        window.root.bind.assert_called_once_with("<Control-o>", window._choose_shortcut)
        window.diagnose_button.bind.assert_called_once_with("<Return>", window._start_shortcut)
        for widget in (window.file_button, window.address_entry, window.model_entry, *window.modes):
            widget.bind.assert_not_called()
        window._start.assert_not_called()

        handler = window.diagnose_button.bind.call_args.args[1]
        self.assertEqual(handler(Mock()), "break")
        window._start.assert_called_once_with()

    def test_tk_missing_or_no_display_returns_cli_fallback_without_echoing_details(self):
        class FakeTclError(Exception):
            pass

        def missing_tk():
            raise ImportError("private path")

        native = Mock(Tk=Mock(side_effect=FakeTclError("private display")), TclError=FakeTclError)
        for provider in (missing_tk, lambda: (native, Mock(), Mock())):
            with self.subTest(provider=provider):
                captured = io.StringIO()
                with contextlib.redirect_stderr(captured):
                    self.assertEqual(gui.main([], ui_provider=provider, context_provider=lambda: "wsl"), 2)
                self.assertIn("python3 -m local_ai_doctor check", captured.getvalue())
                self.assertNotIn("private", captured.getvalue())
