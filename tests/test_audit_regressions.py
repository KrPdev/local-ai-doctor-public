"""Regressions found by the 0.3.0a5 audit.

Loopback cases use an ephemeral port on this machine only. No engine, account,
model or external service is contacted, and no launcher is opened.
"""

import contextlib
import html
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from local_ai_doctor import __main__ as cli
from local_ai_doctor import cli_text, gui, probe
from local_ai_doctor import launcher_discovery as discovery

from test_gui_presets import Variable, widget
from test_probe import MemorySocket, model_response


ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8765/v1"


def closed_port():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as bound:
            bound.bind(("127.0.0.1", 0))
            return bound.getsockname()[1]
    except PermissionError:
        raise unittest.SkipTest("This environment does not allow an ephemeral loopback bind.") from None


class RefusedConnectionTest(unittest.TestCase):
    """Windows retries a refused SYN for about two seconds before reporting it."""

    def test_closed_port_is_a_refusal_within_the_example_timeout(self):
        endpoint = f"http://127.0.0.1:{closed_port()}/v1"
        self.assertEqual(probe.fetch_model_catalog(endpoint, timeout=1.5)["reason"], "connect_refused")
        self.assertEqual(probe.inspect_endpoint(endpoint, "demo", timeout=1.5)["reason"], "connect_refused")

    def test_window_timeout_still_sees_a_refusal_without_the_socket_option(self):
        endpoint = f"http://127.0.0.1:{closed_port()}/v1"
        with patch.object(probe, "_report_refusal_promptly", return_value=None):
            result = gui.run_diagnostic(gui.SubmittedInput("manual", endpoint=endpoint, expected_model="demo"), "windows")
        self.assertEqual((result.status, result.reason), ("unreachable", "connect_refused"))

    def test_catalog_and_diagnosis_use_the_same_window_timeout(self):
        seen = []
        with patch.object(gui, "fetch_model_catalog", side_effect=lambda url, timeout: seen.append(timeout)):
            gui._load_catalog(URL, "windows")
        checked = Mock(return_value={"status": "ok", "http_status": 200, "reason": None})
        gui.run_diagnostic(gui.SubmittedInput("manual", endpoint=URL, expected_model="demo"), "windows", probe=checked)
        self.assertEqual(seen, [checked.call_args.kwargs["timeout"]])


class ModelIdentifierTest(unittest.TestCase):
    def test_variant_suffixes_are_listed_and_matched_exactly(self):
        variants = ("vendor/model-7b@q4_k_m", "vendor/model-7b@q8_0", "model+adapter")
        with patch.object(probe.socket, "socket", side_effect=lambda *_: MemorySocket(model_response(*variants))):
            catalog = probe.fetch_model_catalog(URL)
            found = probe.inspect_endpoint(URL, variants[0])
            other = probe.inspect_endpoint(URL, "vendor/model-7b")
        self.assertEqual((catalog["status"], catalog["reason"]), ("ok", None))
        self.assertEqual(catalog["model_ids"], tuple(sorted(variants)))
        self.assertEqual(found["status"], "ok")
        self.assertEqual(other["status"], "model_missing", "A base name must not match one of its variants.")

    def test_json_profile_accepts_the_same_identifiers_as_the_probe(self):
        self.assertIsNotNone(cli.SAFE_MODEL.fullmatch("vendor/model-7b@q4_k_m"))


class InputFeedbackTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "profile.json"
        # Synthetic profiles for both systems are exercised from whichever one runs the tests.
        context = patch.object(cli, "execution_context", return_value="linux")
        context.start()
        self.addCleanup(context.stop)

    def check(self, language="en", **endpoint):
        values = {"url": URL, "expected_model": "demo", **endpoint}
        self.path.write_text(json.dumps({"config_version": 1, "context": "windows", "endpoint": values}), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main(["check", "--config", str(self.path), "--json", "--lang", language])
        return code, json.loads(output.getvalue())

    def test_command_line_names_the_invalid_field_without_echoing_it(self):
        with patch.object(probe.socket, "socket", side_effect=AssertionError("unexpected request")):
            for language in cli_text.LANGUAGES:
                details = set()
                for field in ({"url": "http://127.0.0.1:8765"}, {"expected_model": "private name"}, {"timeout_ms": 9}):
                    code, result = self.check(language, **field)
                    self.assertEqual((code, result["status"], result["network_used"]), (2, "invalid_config", False))
                    self.assertNotIn("private name", json.dumps(result))
                    details.add(result["detail"])
                self.assertEqual(len(details), 3, details)
                self.assertNotIn(cli_text.TEXT[language]["statuses"]["invalid_config"], details)

    def test_window_tells_an_invalid_model_from_an_invalid_address(self):
        for endpoint, model, key in (("http://127.0.0.1:8765", "demo", "invalid_address"), (URL, "two words", "invalid_model")):
            with self.subTest(key=key):
                result = gui.run_diagnostic(gui.SubmittedInput("manual", endpoint=endpoint, expected_model=model), "windows")
                for language in gui.LANGUAGES:
                    self.assertEqual(gui.result_text(result, "windows", language)[3], gui.STRINGS[language][key])

    def test_one_trailing_slash_is_tolerated_in_a_profile_and_in_the_window(self):
        with patch.object(probe.socket, "socket", side_effect=lambda *_: MemorySocket(model_response("demo"))):
            self.assertEqual(self.check(url=URL + "/")[1]["status"], "ok")
            result = gui.run_diagnostic(gui.SubmittedInput("manual", endpoint=URL + "/", expected_model="demo"), "windows")
        self.assertEqual(result.status, "ok")
        self.assertEqual(self.check(url=URL + "//")[1]["status"], "invalid_config")


class CommandLineReasonTest(unittest.TestCase):
    def test_refused_timed_out_and_failed_connections_read_differently(self):
        for language in cli_text.LANGUAGES:
            details = {cli._check_result("unreachable", context="wsl", reason=reason, language=language)["detail"]
                       for reason in (None, "connect_refused", "connect_timeout", "connect_failed")}
            self.assertEqual(len(details), 4)

    def test_http_failures_are_not_reduced_to_the_same_sentence(self):
        cases = ((429, "rate_limited"), (503, "server_error"), (302, "redirect_not_followed"), (204, "unexpected_http_status"),
                 (200, "response_too_large"), (200, "unsupported_content_encoding"), (200, "response_incomplete"))
        for language in cli_text.LANGUAGES:
            generic = cli_text.TEXT[language]["statuses"]["not_api"]
            details = [cli._check_result("not_api", context="wsl", http_status=code, reason=reason, language=language)["detail"]
                       for code, reason in cases]
            self.assertNotIn(generic, details)
            self.assertEqual(len(set(details)), len(cases))

    def test_both_languages_explain_the_same_reasons(self):
        self.assertEqual(set(cli_text.TEXT["en"]["reasons"]), set(cli_text.TEXT["fr"]["reasons"]))


class HtmlReportEncodingTest(unittest.TestCase):
    def test_redirected_report_survives_any_console_code_page(self):
        for encoding in ("cp1252", "cp850", "cp932"):
            with self.subTest(encoding=encoding):
                done = subprocess.run(
                    [sys.executable, "-B", "-m", "local_ai_doctor", "report", "--input", "examples/demo.result.json", "--lang", "fr"],
                    cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": encoding, "PYTHONUTF8": "0"}, capture_output=True, timeout=30,
                )
                self.assertEqual((done.returncode, done.stderr), (0, b""))
                self.assertIn("Données fictives. Aucun service n’a été interrogé.", html.unescape(done.stdout.decode("ascii")))


class DesktopFolderTest(unittest.TestCase):
    PROGRAMS = r"C:\Users\Example\AppData\Local\Programs"

    def test_per_user_install_folder_is_eligible_for_desktop_engines_only(self):
        for engine, name in (("Ollama", "Ollama"), ("LM Studio", "LM Studio")):
            folder = self.PROGRAMS + "\\" + name
            self.assertEqual(discovery._folder_path(folder, engine), folder)
        for engine in ("PolyStrata", "Strata"):
            self.assertIsNone(discovery._folder_path(self.PROGRAMS + r"\Ollama", engine))

    def test_the_rest_of_appdata_stays_out_of_reach(self):
        for folder in (self.PROGRAMS, r"C:\Users\Example\AppData\Local", r"C:\Users\Example\AppData\Roaming\Ollama",
                       r"C:\Users\Example\AppData\Local\Programs\Ollama\secrets", r"C:\Data\AppData\Local\Programs\Ollama"):
            with self.subTest(folder=folder):
                self.assertIsNone(discovery._folder_path(folder, "Ollama"))

    def test_the_hidden_appdata_folder_itself_does_not_block_that_location(self):
        def lstat(path):
            hidden = stat.FILE_ATTRIBUTE_HIDDEN if path.endswith(("AppData", "Masked")) else 0
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=hidden)
        with patch.object(discovery, "_drive_type", return_value=3), patch.object(discovery.os, "lstat", side_effect=lstat):
            self.assertTrue(discovery._safe_directory(self.PROGRAMS + r"\Ollama"))
            self.assertFalse(discovery._safe_directory(self.PROGRAMS + r"\Masked"))


class WindowLayoutTest(unittest.TestCase):
    def test_portable_window_does_not_show_commands_that_need_python(self):
        def window():
            ttk = SimpleNamespace(**{name: widget for name in (
                "Frame", "Label", "Radiobutton", "Entry", "Button", "LabelFrame", "Combobox")})
            return gui.DoctorWindow(widget(), (SimpleNamespace(StringVar=Variable), ttk, Mock()), "windows", "en",
                                    job=Mock(busy=False), catalog_job=Mock(busy=False), language_saver=Mock())
        self.assertEqual(set(window()._command_fields), {"windows", "wsl", "report"})
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(window()._command_fields, {})

    def test_every_control_can_be_reached_on_a_short_screen(self):
        try:
            ui = gui._load_tk()
            root = ui[0].Tk()
        except Exception as error:
            raise unittest.SkipTest("Tk or a display is unavailable.") from error
        self.addCleanup(root.destroy)
        root.withdraw()
        with patch.object(root, "winfo_screenheight", return_value=720):
            window = gui.open_window(root, ui, "windows", "fr", language_saver=Mock())
            root.update_idletasks()
        self.assertLessEqual(root.winfo_reqheight(), 720)
        area = next(child for child in root.winfo_children() if child.winfo_class() == "Canvas")
        content = root.nametowidget(area.itemcget(area.find_all()[0], "window"))
        self.assertGreater(content.winfo_reqheight(), 720)
        self.assertGreaterEqual(float(area.cget("scrollregion").split()[3]), content.winfo_reqheight())
        self.assertTrue(str(window.start_favorite_button).startswith(str(content)))

        # Keyboard focus must bring each control fully into the visible part.
        root.geometry("+-4000+0")
        root.deiconify()
        root.update()
        self.assertLess(area.winfo_height(), content.winfo_height())
        waiting, controls = [content], []
        while waiting:
            item = waiting.pop()
            waiting.extend(item.winfo_children())
            if item.winfo_ismapped() and item.winfo_class() in ("TButton", "TEntry", "TCombobox", "TRadiobutton"):
                controls.append(item)
        self.assertGreater(len(controls), 10)
        for control in controls + controls[::-1]:
            control.event_generate("<FocusIn>")
            root.update()
            top = control.winfo_rooty() - area.winfo_rooty()
            self.assertGreaterEqual(top, 0, control)
            self.assertLessEqual(top + control.winfo_height(), area.winfo_height(), control)


class PublishedLinksTest(unittest.TestCase):
    def test_download_links_do_not_use_the_released_account_name(self):
        for name in ("README.md", "README.fr.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("github.com/Kripto156/", text)
            self.assertIn("https://github.com/KrPdev/local-ai-doctor-public/releases/tag/v", text)


if __name__ == "__main__":
    unittest.main()
