"""Independent checks of the a3 audit fixes with fake Tk, jobs and launchers."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from local_ai_doctor import gui

from test_gui_launcher_discovery import combobox
from test_gui_presets import Variable, widget


POLY = r"C:\Synthetic\PolyStrata\Start.exe"
BASE = "http://127.0.0.1:8080/v1"
CUSTOM = "http://127.0.0.1:8380/v1"
REFUSED = {"status": "unreachable", "http_status": None, "reason": "connect_refused", "model_ids": ()}


class GuiAuditRegressionsTest(unittest.TestCase):
    def setUp(self):
        for target in ("os.scandir", "socket.socket", "socket.getaddrinfo", "subprocess.Popen", "os.system", "os.startfile"):
            patcher = patch(target, create=(target == "os.startfile"),
                            side_effect=AssertionError(f"unexpected real call to {target}"))
            forbidden = patcher.start()
            self.addCleanup(patcher.stop)
            self.addCleanup(forbidden.assert_not_called)
        guards = {
            "windows_launch_available": Mock(return_value=True),
            "validate_launcher_path": Mock(side_effect=lambda path: path),
            "start_launcher": Mock(),
            "get_favorite": Mock(return_value=None),
        }
        patcher = patch.multiple(gui, **guards)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.launch = guards["start_launcher"]
        self.validated_path = guards["validate_launcher_path"]

    @staticmethod
    def fake_job():
        job = Mock(busy=False, response=None)

        def start(_item, _context):
            job.busy = True
            job.response = None
            return True

        def take():
            if job.response is not None:
                job.busy = False
            return job.response

        job.start.side_effect = start
        job.take.side_effect = take
        return job

    def window(self, lang="en"):
        tk = SimpleNamespace(StringVar=Variable)
        ttk = SimpleNamespace(Combobox=combobox, **{name: widget for name in (
            "Frame", "Label", "Radiobutton", "Entry", "Button", "LabelFrame",
        )})
        w = gui.DoctorWindow(widget(), (tk, ttk, Mock()), "windows", lang,
                             job=self.fake_job(), catalog_job=self.fake_job(), find_launcher_job=self.fake_job())
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()
        return w

    @staticmethod
    def click(button):
        button.options["command"]()

    @staticmethod
    def choose(w, engine):
        w.preset_box.current(tuple(w.preset_box.options["values"]).index(engine))
        w.preset_box.bindings["<<ComboboxSelected>>"](Mock(widget=w.preset_box))

    def setup_launcher(self, w):
        self.choose(w, "PolyStrata")
        w.model.set("Test-ID:8b")
        w.dialogs.askopenfilename.return_value = POLY
        self.click(w.choose_launcher_button)
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()
        self.launch.assert_not_called()

    def run_gui_check(self, w, route, payload):
        if route == "catalog":
            self.click(w.load_models_button)
            w.catalog_job.response = payload
            w.root.after.call_args.args[1]()
            return w.catalog_state.get()
        self.click(w.diagnose_button)
        request, context = w.job.start.call_args.args
        probe = Mock(return_value=payload)
        w.job.response = gui.run_diagnostic(request, context, probe=probe)
        probe.assert_called_once()
        w.root.after.call_args.args[1]()
        return " ".join(v.get() for v in w.outputs)

    def test_only_confirmed_refusal_offers_a_separate_manual_start(self):
        for route in ("catalog", "diagnose"):
            with self.subTest(route=route):
                w = self.window()
                self.setup_launcher(w)
                self.run_gui_check(w, route, REFUSED)
                self.assertEqual(w.launch_engine_button.options["state"], "normal")
                self.launch.assert_not_called()
                if route == "catalog":
                    w.catalog_job.start.assert_called_once_with(BASE, "windows")
                    w.job.start.assert_not_called()
                else:
                    w.job.start.assert_called_once()
                    w.catalog_job.start.assert_not_called()
        self.click(w.launch_engine_button)
        self.click(w.launch_engine_button)
        self.launch.assert_called_once_with(POLY)
        w.job.start.assert_called_once()
        w.catalog_job.start.assert_not_called()

    def test_non_refusal_failures_and_observed_http_remove_prior_start_offer(self):
        cases = (
            ("unreachable", None, "connect_timeout"),
            ("unreachable", None, "connect_failed"),
            ("unreachable", None, None),
            ("unreachable", None, "private transport failure"),
            ("unreachable", 200, "connect_refused"),  # Contradictory transport evidence cannot arm Start.
            ("not_api", None, "http_timeout"),
            ("not_api", None, "http_interrupted"),
            ("not_api", None, "invalid_http_response"),
            ("not_api", 200, "response_timeout"),
            ("not_api", 200, "model_catalog_shape"),
            ("not_api", 401, "auth_required"),
            ("not_api", 403, "forbidden"),
            ("not_api", 404, "wrong_route"),
            ("not_api", 429, "rate_limited"),
            ("not_api", 503, "server_error"),
        )
        for route in ("catalog", "diagnose"):
            for status, code, reason in cases:
                with self.subTest(route=route, status=status, code=code, reason=reason):
                    w = self.window()
                    self.setup_launcher(w)
                    self.run_gui_check(w, route, REFUSED)
                    self.assertEqual(w.launch_engine_button.options["state"], "normal")
                    unsafe_text = r"C:\Synthetic\PrivateFixture\opaque.txt"
                    text = self.run_gui_check(w, route, {
                        "status": status, "http_status": code, "reason": reason,
                        "detail": unsafe_text, "model_ids": (),
                    })
                    self.assertEqual(w.launch_engine_button.options["state"], "disabled")
                    self.click(w.launch_engine_button)
                    self.launch.assert_not_called()
                    self.assertNotIn(unsafe_text, text)
                    self.assertNotIn("private transport failure", text)
                    if code is not None and status != "unreachable":
                        self.assertIn(f"HTTP {code}", text)
                    if reason is None or reason == "private transport failure":
                        self.assertIn(w.t["unreachable"], text)
                    elif reason != "connect_refused":
                        self.assertIn(w.t["partial" if reason == "response_timeout" else reason], text)

    def test_local_filter_and_exact_model_have_separate_values(self):
        w = self.window()
        self.choose(w, "PolyStrata")
        variants = ("Qwen-Fixture:4b", "Qwen-Fixture:8b", "Qwen-Fixture:16b")
        w.model.set("Exact-Manually-Typed:7b")
        w.model_filter.set("qWeN-fIxTuRe")
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()
        self.run_gui_check(w, "catalog", {"status": "ok", "http_status": 200, "model_ids": variants})
        w.model_filter.set("qWeN-fIxTuRe")
        self.assertEqual(tuple(w.model_entry.options["values"]), variants)
        self.assertEqual(w.model.get(), "Exact-Manually-Typed:7b")
        w.model_filter.set("unmatched")
        self.assertEqual(tuple(w.model_entry.options["values"]), ())
        self.assertEqual(w.model.get(), "Exact-Manually-Typed:7b")
        w.model_filter.set("qwen-fixture:8b")
        self.assertEqual(tuple(w.model_entry.options["values"]), (variants[1],))
        w.model_entry.current(0)
        selected = w.model_entry.bindings.get("<<ComboboxSelected>>")
        if selected:
            selected(Mock(widget=w.model_entry))
        self.assertEqual(w.model.get(), variants[1])
        w._status(gui.Diagnosis("ok", 200))
        observed = tuple(v.get() for v in w.outputs)
        w.model_filter.set("16b")
        self.assertEqual(tuple(v.get() for v in w.outputs), observed)
        self.assertEqual(w.model.get(), variants[1])
        w.catalog_job.start.assert_called_once_with(BASE, "windows")
        w.job.start.assert_not_called()
        self.launch.assert_not_called()
        self.click(w.diagnose_button)
        w.job.start.assert_called_once_with(gui.SubmittedInput(
            "manual", endpoint=BASE, expected_model=variants[1]), "windows")

    def test_named_port_edit_keeps_trusted_launcher_but_not_old_evidence(self):
        w = self.window()
        self.setup_launcher(w)
        self.run_gui_check(w, "catalog", {"status": "ok", "http_status": 200, "model_ids": ("Fixture-ID",)})
        self.assertEqual(tuple(w.model_entry.options["values"]), ("Fixture-ID",))
        self.run_gui_check(w, "diagnose", REFUSED)
        self.assertEqual(w.launch_engine_button.options["state"], "normal")
        w.endpoint.set(CUSTOM)
        self.assertEqual(w.preset.get(), "PolyStrata")
        self.assertEqual(w.model.get(), "Test-ID:8b")
        self.assertEqual(tuple(w.model_entry.options["values"]), ())
        self.assertEqual(tuple(v.get() for v in w.outputs), gui.result_text(gui.Diagnosis("idle"), "windows", "en"))
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")
        self.click(w.launch_engine_button)
        self.launch.assert_not_called()
        w.job.start.assert_called_once()
        w.catalog_job.start.assert_called_once_with(BASE, "windows")
        self.run_gui_check(w, "diagnose", REFUSED)
        self.assertEqual(w.job.start.call_args.args[0].endpoint, CUSTOM)
        self.launch.assert_not_called()
        self.click(w.launch_engine_button)
        self.launch.assert_called_once_with(POLY)
        self.validated_path.assert_called_once_with(POLY)

    def test_same_port_other_engine_never_inherits_a_launcher(self):
        w = self.window()
        self.setup_launcher(w)
        self.run_gui_check(w, "catalog", REFUSED)
        self.choose(w, "Strata")
        self.assertEqual(w.endpoint.get(), BASE)
        self.run_gui_check(w, "catalog", REFUSED)
        self.click(w.launch_engine_button)
        self.launch.assert_not_called()
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")

    def test_even_with_old_refusal_invalid_or_nonpreset_host_never_arms_start(self):
        w = self.window()
        self.setup_launcher(w)
        self.run_gui_check(w, "catalog", REFUSED)
        for value in ("", "http://127.0.0.1:99999/v1", "http://localhost:8380/v1", "http://invalid.example:8380/v1"):
            with self.subTest(value=value):
                w.endpoint.set(value)
                self.assertEqual(w.preset.get(), "PolyStrata")
                self.click(w.launch_engine_button)
                self.launch.assert_not_called()
                self.assertEqual(w.launch_engine_button.options["state"], "disabled")
        w.endpoint.set(CUSTOM)
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")
        w.catalog_job.start.assert_called_once()
        w.job.start.assert_not_called()

    def test_refusal_queued_before_port_edit_does_not_arm_even_after_round_trip(self):
        for route in ("catalog", "diagnose"):
            with self.subTest(route=route):
                w = self.window()
                self.setup_launcher(w)
                if route == "catalog":
                    self.click(w.load_models_button)
                    w.catalog_job.response = REFUSED
                else:
                    self.click(w.diagnose_button)
                    w.job.response = gui.Diagnosis("unreachable", reason="connect_refused")
                w.endpoint.set(CUSTOM)
                w.endpoint.set(BASE)
                w.root.after.call_args.args[1]()
                self.assertEqual(w.launch_engine_button.options["state"], "disabled")
                self.click(w.launch_engine_button)
                self.launch.assert_not_called()
