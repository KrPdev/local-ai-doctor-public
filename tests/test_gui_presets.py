"""Exercise the address picker through its widget bindings, without Tk or a network."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from local_ai_doctor import gui


URLS = {
    "Ollama": "http://127.0.0.1:11434/v1",
    "LM Studio": "http://127.0.0.1:1234/v1",
    "PolyStrata": "http://127.0.0.1:8080/v1",
    "Strata": "http://127.0.0.1:8080/v1",
}


class Variable:
    """The small part of StringVar used here: synchronous value/write traces."""

    def __init__(self, master=None, value=""):
        self.value = value
        self.traces = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in list(self.traces):
            callback("var", "", "write")

    def trace_add(self, mode, callback):
        if mode != "write":
            raise AssertionError(f"unexpected trace {mode}")
        self.traces.append(callback)
        return str(len(self.traces))


def widget(*args, **options):
    control = Mock()
    control.options = options
    control.configure.side_effect = lambda **changes: options.update(changes)
    control.bindings = {}
    control.bind.side_effect = control.bindings.__setitem__
    return control


class GuiPresetsTest(unittest.TestCase):
    def setUp(self):
        # Fail on accidental network or process launches, even if UI catches the exception.
        for target in ("socket.socket", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
            guard = patch(target, side_effect=AssertionError(f"unexpected call to {target}"))
            forbidden = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(forbidden.assert_not_called)

    def window(self, language="fr"):
        tk = SimpleNamespace(StringVar=Variable)
        ttk = SimpleNamespace(**{name: widget for name in (
            "Frame", "Label", "Radiobutton", "Entry", "Button", "LabelFrame", "Combobox",
        )})
        job = Mock(busy=False)
        catalog_job = Mock(busy=False)

        def start_catalog(endpoint, context):
            catalog_job.busy = True
            catalog_job.result = None
            return True

        def take_catalog():
            result = catalog_job.result
            if result is not None:
                catalog_job.busy = False
            return result

        catalog_job.start.side_effect = start_catalog
        catalog_job.take.side_effect = take_catalog
        catalog_job.result = None
        window = gui.DoctorWindow(widget(), (tk, ttk, Mock()), "windows", language,
                                  job=job, catalog_job=catalog_job)
        job.start.assert_not_called()
        catalog_job.start.assert_not_called()
        window.root.after.assert_not_called()
        return window

    @staticmethod
    def choose(w, label):
        # Tk's mouse and keyboard commits both update textvariable before this event.
        w.preset_box.options["textvariable"].set(label)
        w.preset_box.bindings["<<ComboboxSelected>>"](Mock(widget=w.preset_box))

    def test_idle_defaults_are_choices_not_detected_servers(self):
        for lang in ("fr", "en"):
            with self.subTest(lang=lang):
                w = self.window(lang)
                self.assertEqual(w.mode.get(), "manual")
                self.assertEqual(w.endpoint.get(), "")
                self.assertEqual(w.model.get(), "")
                self.assertEqual(w.preset.get(), w.t["custom"])
                self.assertEqual(tuple(w.preset_box.options["values"]), (w.t["custom"], *URLS))
                self.assertEqual(w.preset_box.options["state"], "readonly")
                self.assertEqual(w.address_entry.options["state"], "normal")

    def test_selecting_each_default_changes_only_the_editable_address(self):
        w = self.window()
        w.model.set("keep-this-model")
        output_before = [v.get() for v in w.outputs]
        for name, url in URLS.items():
            with self.subTest(engine=name):
                self.choose(w, name)
                self.assertEqual((w.preset.get(), w.endpoint.get(), w.model.get()),
                                 (name, url, "keep-this-model"))
                self.assertEqual(w.address_entry.options["state"], "normal")
                self.assertEqual([v.get() for v in w.outputs], output_before)
                w.job.start.assert_not_called()
                w.root.after.assert_not_called()

    def test_custom_restores_only_user_input_and_diagnose_uses_the_edit(self):
        w = self.window()
        w.model.set("demo")
        self.choose(w, "PolyStrata")
        self.choose(w, w.t["custom"])
        self.assertEqual(w.endpoint.get(), "")
        self.assertEqual(w.model.get(), "demo")

        w.endpoint.set("http://127.0.0.1:8380/v1")
        self.choose(w, "Strata")
        self.assertEqual(w.endpoint.get(), URLS["Strata"])
        self.choose(w, w.t["custom"])
        self.assertEqual(w.endpoint.get(), "http://127.0.0.1:8380/v1")

        self.choose(w, "LM Studio")
        w.address_entry.options["textvariable"].set("http://127.0.0.1:8390/v1")
        self.assertEqual(w.preset.get(), "LM Studio")
        self.choose(w, "Ollama")
        self.choose(w, w.t["custom"])
        self.assertEqual(w.endpoint.get(), "http://127.0.0.1:8380/v1")
        w.job.start.assert_not_called()
        # Do not let Enter in a picker or entry become a global submit.
        for control in (w.root, w.preset_box, w.address_entry, w.model_entry):
            self.assertNotIn("<Return>", control.bindings)
        self.assertEqual(w.diagnose_button.bindings["<Return>"](Mock()), "break")
        w.job.start.assert_called_once_with(gui.SubmittedInput(
            "manual", endpoint="http://127.0.0.1:8380/v1", expected_model="demo"), "windows")

    def test_shared_port_suggestions_still_clear_previous_result(self):
        w = self.window()
        w.model.set("demo")
        self.choose(w, "PolyStrata")
        idle = [v.get() for v in w.outputs]
        w._status(gui.Diagnosis("ok", 200))
        self.assertNotEqual([v.get() for v in w.outputs], idle)
        self.choose(w, "Strata")
        self.assertEqual(w.preset.get(), "Strata")
        self.assertEqual(w.endpoint.get(), URLS["PolyStrata"])
        self.assertEqual(w.model.get(), "demo")
        self.assertEqual([v.get() for v in w.outputs], idle)
        w.job.start.assert_not_called()
        w.root.after.assert_not_called()

    def test_invalid_manual_override_still_goes_through_loopback_validation(self):
        w = self.window()
        self.choose(w, "Ollama")
        w.endpoint.set("https://invalid.example/v1")
        w.model.set("demo")
        w.job.start.assert_not_called()
        w.diagnose_button.options["command"]()
        w.job.start.assert_called_once()
        request, context = w.job.start.call_args.args
        self.assertEqual(gui.run_diagnostic(request, context).status, "invalid_config")

    def test_json_mode_ignores_queued_picker_event_and_submits_only_file(self):
        w = self.window()
        self.choose(w, "Ollama")
        w.model.set("manual-model")
        w.mode.set("file")
        w._update_mode()
        self.assertEqual(w.preset_box.options["state"], "disabled")
        w.dialogs.askopenfilename.return_value = "synthetic-profile.json"
        w.file_button.options["command"]()
        self.choose(w, "LM Studio")  # Delivered after switch to file mode.
        self.assertEqual(w.endpoint.get(), URLS["Ollama"])
        self.assertEqual(w.model.get(), "manual-model")
        w.job.start.assert_not_called()
        w.diagnose_button.options["command"]()
        w.job.start.assert_called_once_with(
            gui.SubmittedInput("file", config_path="synthetic-profile.json"), "windows")

    def test_busy_picker_is_disabled_and_ignores_events(self):
        w = self.window()
        self.choose(w, "LM Studio")
        w.job.busy = True
        w._update_mode()
        self.assertEqual(w.preset_box.options["state"], "disabled")
        self.choose(w, "Ollama")
        self.assertEqual(w.endpoint.get(), URLS["LM Studio"])
        w.job.start.assert_not_called()

    def test_editing_inputs_never_leaves_a_previous_success_on_screen(self):
        w = self.window()
        idle = [v.get() for v in w.outputs]
        for change in (lambda: self.choose(w, "Ollama"),
                       lambda: w.model.set("different-model"),
                       lambda: w.endpoint.set("http://127.0.0.1:8390/v1")):
            w._status(gui.Diagnosis("ok", 200))
            self.assertNotEqual([v.get() for v in w.outputs], idle)
            change()
            self.assertEqual([v.get() for v in w.outputs], idle)
        w.job.start.assert_not_called()

    def test_changing_input_source_or_profile_clears_previous_result(self):
        w = self.window()
        idle = [v.get() for v in w.outputs]
        ok = gui.Diagnosis("ok", 200)
        checked = list(gui.result_text(ok, w.context, w.lang))

        w._status(ok)
        w.mode.set("file")
        w._update_mode()
        self.assertEqual([v.get() for v in w.outputs], idle)

        def choose_file(path):
            w.dialogs.askopenfilename.return_value = path
            w.file_button.options["command"]()

        choose_file("first.json")
        w._status(ok)
        choose_file("")
        self.assertEqual([v.get() for v in w.outputs], checked)
        self.assertEqual(w.path, "first.json")
        # The same file may have been edited, so its earlier result no longer applies.
        for path in ("first.json", "second.json"):
            with self.subTest(path=path):
                w._status(ok)
                choose_file(path)
                self.assertEqual(w.path, path)
                self.assertEqual([v.get() for v in w.outputs], idle)

        w._status(ok)
        w.mode.set("manual")
        w._update_mode()
        self.assertEqual([v.get() for v in w.outputs], idle)
        w.job.start.assert_not_called()
        w.root.after.assert_not_called()

    @staticmethod
    def load_models(w):
        w.load_models_button.options["command"]()

    @staticmethod
    def finish_load(w, models=(), status="ok", reason=None):
        w.catalog_job.result = {"status": status, "model_ids": models, "reason": reason}
        w.root.after.call_args.args[1]()

    def test_load_is_explicit_and_models_filter_without_new_requests(self):
        w = self.window()
        self.choose(w, "PolyStrata")
        w.model.set("keep-typed-value")
        w.catalog_job.start.assert_not_called()
        self.assertEqual(tuple(w.model_entry.options["values"]), ())
        w.root.after.assert_not_called()
        for control in (w.root, w.preset_box, w.address_entry, w.model_entry):
            self.assertNotIn("<Return>", control.bindings)

        idle = [v.get() for v in w.outputs]
        w._status(gui.Diagnosis("ok", 200))
        self.load_models(w)
        w.catalog_job.start.assert_called_once_with(URLS["PolyStrata"], "windows")
        self.assertEqual([v.get() for v in w.outputs], idle)
        self.assertEqual(w.load_models_button.options["state"], "disabled")
        self.assertEqual(w.model_entry.options["state"], "disabled")
        self.load_models(w)  # Queued extra click should not issue a second load.
        w.diagnose_button.options["command"]()  # No diagnosis in parallel.
        w.catalog_job.start.assert_called_once()
        w.job.start.assert_not_called()

        exact = "Qwen-Demo:8b"
        self.finish_load(w, (exact, "qwen-Small:4b", "Other"), reason="model_catalog_truncated")
        self.assertEqual(w.model.get(), "keep-typed-value")
        self.assertEqual(w.model_entry.options["state"], "normal")
        w.model_filter.set("qWeN")
        self.assertEqual(tuple(w.model_entry.options["values"]), (exact, "qwen-Small:4b"))
        self.assertIn(w.t["catalog_partial"], w.catalog_state.get())
        w.model_filter.set("no-matching-id")
        self.assertEqual(tuple(w.model_entry.options["values"]), ())
        # A miss does not silently select a similar model or erase manual input.
        self.assertEqual(w.model.get(), "keep-typed-value")
        self.assertIn(w.t["catalog_partial"], w.catalog_state.get())
        w.model_filter.set("qwen-demo")
        self.assertEqual(tuple(w.model_entry.options["values"]), (exact,))
        self.choose_model(w, exact)
        self.assertEqual(w.model.get(), exact)
        w.catalog_job.start.assert_called_once()
        w.job.start.assert_not_called()
        w.diagnose_button.options["command"]()
        w.job.start.assert_called_once_with(gui.SubmittedInput(
            "manual", endpoint=URLS["PolyStrata"], expected_model=exact), "windows")
        w.catalog_job.start.assert_called_once()

    @staticmethod
    def choose_model(w, exact_id):
        control = w.model_entry
        control.options["textvariable"].set(exact_id)
        selected = control.bindings.get("<<ComboboxSelected>>")
        if selected:
            selected(Mock(widget=control))

    def test_cached_catalog_is_invalidated_by_address_mode_or_engine_change(self):
        def switch_to_profile(w):
            w.mode.set("file")
            w.modes[1].options["command"]()

        changes = {
            "address": lambda w: w.endpoint.set("http://127.0.0.1:8390/v1"),
            "engine": lambda w: self.choose(w, "Strata"),
            "mode": switch_to_profile,
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                w = self.window()
                self.choose(w, "PolyStrata")
                self.load_models(w)
                self.finish_load(w, ("EngineSpecific-ID",))
                self.assertEqual(tuple(w.model_entry.options["values"]), ("EngineSpecific-ID",))
                change(w)
                self.assertEqual(tuple(w.model_entry.options["values"]), ())
                w.catalog_job.start.assert_called_once()
                w.job.start.assert_not_called()

    def test_late_catalog_does_not_return_after_endpoint_changes(self):
        w = self.window()
        self.choose(w, "PolyStrata")
        self.load_models(w)
        w.endpoint.set("http://127.0.0.1:8390/v1")
        # Returning to the original address does not revive an already invalidated request.
        w.endpoint.set(URLS["PolyStrata"])
        self.finish_load(w, ("OnlyOnOldEndpoint",))
        self.assertEqual(tuple(w.model_entry.options["values"]), ())
        self.assertEqual(w.model.get(), "")
        w.catalog_job.start.assert_called_once()
        w.job.start.assert_not_called()

    def test_unreachable_catalog_displays_recovery_in_both_languages(self):
        for lang in ("fr", "en"):
            with self.subTest(lang=lang):
                w = self.window(lang)
                self.choose(w, "PolyStrata")
                w.model.set("keep-manual-ID")
                self.load_models(w)
                self.finish_load(w, status="unreachable")
                self.assertEqual(w.catalog_state.get(), gui.result_text(gui.Diagnosis("unreachable"), w.context, lang)[3])
                self.assertEqual(w.model.get(), "keep-manual-ID")
                self.assertEqual(w.endpoint.get(), URLS["PolyStrata"])
                self.assertEqual(w.address_entry.options["state"], "normal")
                w.catalog_job.start.assert_called_once()
                w.job.start.assert_not_called()

    def test_catalog_failure_and_json_mode_never_modify_expected_model(self):
        w = self.window()
        self.choose(w, "PolyStrata")
        w.model.set("keep-manual-ID")
        self.load_models(w)
        self.finish_load(w, status="unreachable")
        self.assertEqual(tuple(w.model_entry.options["values"]), ())
        self.assertEqual(w.model.get(), "keep-manual-ID")
        self.assertEqual(w.load_models_button.options["state"], "normal")

        w.mode.set("file")
        w.modes[1].options["command"]()
        self.assertEqual(w.load_models_button.options["state"], "disabled")
        self.load_models(w)  # Handler is also guarded against stale events.
        w.catalog_job.start.assert_called_once()
        w.job.start.assert_not_called()
