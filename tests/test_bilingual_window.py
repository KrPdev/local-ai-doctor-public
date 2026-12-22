"""Independent bilingual UI tests; no network, process starts or real preferences."""

from unittest import TestCase
from unittest.mock import Mock, patch

from local_ai_doctor import gui

import test_gui_audit_regressions as audit


class BilingualWindowTest(TestCase):
    def setUp(self):
        harness = audit.GuiAuditRegressionsTest("test_local_filter_and_exact_model_have_separate_values")
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        self.harness = harness
        app = patch.object(gui, "save_gui_language", return_value=None)
        self.save = app.start()
        self.addCleanup(app.stop)

    def switch(self, w, code):
        w.language_choice.set(gui.LANGUAGES[code])
        w.language_box.bindings["<<ComboboxSelected>>"](Mock(widget=w.language_box))

    def test_changing_language_preserves_actual_selection_filter_and_completed_diagnosis(self):
        w = self.harness.window("en")
        before_choice = w.preset.get()
        w.endpoint.set("http://127.0.0.1:8129/v1")
        w._model_ids = ("Candidate-Fixture:4b", "Candidate-Fixture:8b")
        w.model_filter.set("8b")
        w.model.set("Candidate-Fixture:4b")
        w._status(gui.Diagnosis("ok", 200))
        self.assertEqual(w.lang, "en")
        self.switch(w, "fr")
        self.assertEqual(w.lang, "fr")
        self.assertEqual(w.preset.get(), gui.STRINGS["fr"]["custom"])
        self.assertNotEqual(w.preset.get(), before_choice)
        self.assertEqual(w.endpoint.get(), "http://127.0.0.1:8129/v1")
        self.assertEqual(w.model.get(), "Candidate-Fixture:4b")
        self.assertEqual(w.model_filter.get(), "8b")
        self.assertEqual(tuple(w.model_entry.options["values"]), ("Candidate-Fixture:8b",))
        self.assertEqual(w.outputs[0].get(), "HTTP 200")
        self.assertEqual(w.outputs[2].get(), w.t["found"])
        self.assertEqual(w.diagnose_button.options["text"], w.t["diagnose"])
        self.switch(w, "en")
        self.assertEqual(w.model.get(), "Candidate-Fixture:4b")
        self.assertEqual(w.outputs[2].get(), w.t["found"])
        self.assertEqual([call.args for call in self.save.call_args_list], [("fr",), ("en",)])
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()
        w.find_launcher_job.start.assert_not_called()
        self.harness.launch.assert_not_called()

    def test_in_flight_catalog_switch_relabels_result_but_cannot_arm_launch(self):
        w = self.harness.window("en")
        self.harness.setup_launcher(w)
        self.harness.click(w.load_models_button)
        self.assertTrue(w.catalog_job.busy)
        self.switch(w, "fr")
        self.assertIn(w.t["catalog_loading"], w.catalog_state.get())
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")
        w.catalog_job.response = {"status": "unreachable", "http_status": None, "reason": "connect_timeout", "model_ids": ()}
        w.root.after.call_args.args[1]()
        self.assertIn(w.t["connect_timeout"], w.catalog_state.get())
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")
        self.switch(w, "en")
        self.assertIn(w.t["connect_timeout"], w.catalog_state.get())
        self.assertIn("did not complete", w.catalog_state.get())
        w.catalog_job.start.assert_called_once()
        w.job.start.assert_not_called()
        self.harness.launch.assert_not_called()

    def test_portable_entry_path_uses_stored_default_only_without_explicit_override(self):
        class FakeTclError(Exception):
            pass
        for flags, saved, expected in (([], "en", "en"), ([], "fr", "fr"),
                                       (["--lang", "fr"], "en", "fr"), (["--lang", "en"], "fr", "en")):
            with self.subTest(flags=flags, saved=saved):
                root = Mock()
                native = Mock(Tk=Mock(return_value=root), TclError=FakeTclError)
                factory = Mock()
                with patch.object(gui, "load_gui_language", return_value=saved) as load:
                    status = gui.main(flags, ui_provider=lambda: (native, Mock(), Mock()),
                                      context_provider=lambda: "windows", window_factory=factory)
                self.assertEqual(status, 0)
                self.assertEqual(factory.call_args.args[2:], ("windows", expected))
                root.mainloop.assert_called_once()
                self.assertEqual(load.call_count, int(not flags))
        self.save.assert_not_called()
        self.harness.launch.assert_not_called()
