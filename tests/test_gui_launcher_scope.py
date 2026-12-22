"""Folder discovery and favorites are scoped suggestions, never startup actions."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from local_ai_doctor import gui, launcher_discovery, launcher_favorites
from local_ai_doctor.__main__ import _demo_result
from local_ai_doctor.report_html import render_report

from test_gui_launcher_discovery import combobox
from test_gui_presets import Variable, widget


SCOPE = r"C:\PrivateFolderFixture\Runtimes"
POLY = SCOPE + r"\PolyStrata\PolyStrata.exe"
STRATA = SCOPE + r"\Strata\Strata.exe"
OTHER = SCOPE + r"\PolyStrata\portable\PolyStrata.exe"
REMOTE = r"\\example.invalid\share\PolyStrata.exe"


class GuiLauncherScopeTest(unittest.TestCase):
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
            "set_favorite": Mock(),
            "remove_favorite": Mock(return_value=True),
            "validate_favorite": Mock(side_effect=lambda favorite: favorite.path),
        }
        patcher = patch.multiple(gui, **guards)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.validate = guards["validate_launcher_path"]
        self.launch = guards["start_launcher"]
        self.load_saved = guards["get_favorite"]
        self.save = guards["set_favorite"]
        self.forget = guards["remove_favorite"]
        self.check_saved = guards["validate_favorite"]

    @staticmethod
    def click(button):
        button.options["command"]()

    @staticmethod
    def choose_engine(w, label):
        w.preset_box.current(tuple(w.preset_box.options["values"]).index(label))
        w.preset_box.bindings["<<ComboboxSelected>>"](Mock(widget=w.preset_box))

    @staticmethod
    def select_suggestion(w, index=0):
        w.found_launcher_box.current(index)
        w.found_launcher_box.bindings["<<ComboboxSelected>>"](Mock(widget=w.found_launcher_box))

    def diagnose(self, w, status):
        w.model.set("demo-id")
        self.click(w.diagnose_button)
        w.job.take.return_value = gui.Diagnosis(status, reason="connect_refused" if status == "unreachable" else None)
        w.root.after.call_args.args[1]()

    def assert_no_diagnosis_or_open(self, w):
        self.launch.assert_not_called()
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()

    def test_shareable_html_does_not_render_launcher_paths(self):
        report = _demo_result()
        report.update({"launcher_path": POLY, "favorite": {"path": STRATA},
                       "discovery_root": SCOPE, "discovery_paths": [OTHER]})
        html = render_report(report)
        self.assertNotIn("PrivateFolderFixture", html)
        self.assertNotIn("PolyStrata.exe", html)
        self.assertNotIn("Strata.exe", html)

    def window(self, context="windows"):
        tk = SimpleNamespace(StringVar=Variable)
        ttk = SimpleNamespace(Combobox=combobox, **{name: widget for name in (
            "Frame", "Label", "Radiobutton", "Entry", "Button", "LabelFrame",
        )})
        find = Mock(busy=False)
        find.response = None

        def start(request, real_context):
            find.busy = True
            find.response = None
            return True

        def take():
            if find.response is not None:
                find.busy = False
            return find.response

        find.start.side_effect = start
        find.take.side_effect = take
        w = gui.DoctorWindow(widget(), (tk, ttk, Mock()), context, "en",
                             job=Mock(busy=False), catalog_job=Mock(busy=False), find_launcher_job=find)
        return w, find

    def choose_folder(self, w, folder=SCOPE):
        w.dialogs.askdirectory.return_value = folder
        self.click(w.folder_launcher_button)

    @staticmethod
    def finish_folder(w, find, status, paths=()):
        find.response = launcher_discovery.FolderSearchResult(paths, status)
        w.root.after.call_args.args[1]()

    def test_scoped_search_is_explicit_and_never_uses_or_starts_suggestion(self):
        w, find = self.window()
        self.choose_engine(w, "PolyStrata")
        find.start.assert_not_called()
        w.dialogs.askdirectory.assert_not_called()
        self.load_saved.assert_not_called()
        self.choose_folder(w)
        request, context = find.start.call_args.args
        self.assertEqual((request.engine, request.folder, context), ("PolyStrata", SCOPE, "windows"))
        self.assertFalse(request.cancel.is_set())
        self.finish_folder(w, find, "ok", (POLY, OTHER))
        self.assertEqual(len(w.found_launcher_box.options["values"]), 2)
        self.assertNotIn(SCOPE, repr(w.found_launcher_box.options["values"]))
        self.select_suggestion(w, 1)
        self.validate.assert_not_called()
        self.click(w.use_found_launcher_button)
        self.validate.assert_called_once_with(OTHER)
        self.save.assert_not_called()
        self.assert_no_diagnosis_or_open(w)
        self.click(w.launch_engine_button)
        self.assert_no_diagnosis_or_open(w)
        self.diagnose(w, "unreachable")
        self.launch.assert_not_called()
        self.click(w.launch_engine_button)
        self.launch.assert_called_once_with(OTHER)
        find.start.assert_called_once()

    def test_cancelled_folder_picker_or_running_lookup_can_be_retried(self):
        w, find = self.window()
        self.choose_engine(w, "Strata")
        self.choose_folder(w, "")
        find.start.assert_not_called()
        self.choose_folder(w)
        request = find.start.call_args.args[0]
        self.click(w.cancel_folder_button)
        self.assertTrue(request.cancel.is_set())
        # Even a successful reply already queued by the worker must not be used.
        self.finish_folder(w, find, "ok", (STRATA,))
        self.assertEqual(tuple(w.found_launcher_box.options["values"]), ())
        self.choose_folder(w)
        next_request = find.start.call_args.args[0]
        self.assertIsNot(request, next_request)
        self.assertFalse(next_request.cancel.is_set())
        self.finish_folder(w, find, "partial", (STRATA,))
        self.assertEqual(len(w.found_launcher_box.options["values"]), 1)
        self.assertIn(w.launcher_t["folder_partial"], w.discovery_state.get())
        self.assert_no_diagnosis_or_open(w)
        self.assertEqual(find.start.call_count, 2)

    def test_old_folder_result_cannot_bind_across_scopes_or_to_same_port_engine(self):
        w, find = self.window()
        self.choose_engine(w, "PolyStrata")
        self.choose_folder(w)
        w.mode.set("file")
        w._update_mode()
        w.mode.set("manual")
        w._update_mode()
        self.finish_folder(w, find, "ok", (POLY,))
        self.assertEqual(tuple(w.found_launcher_box.options["values"]), ())
        self.choose_engine(w, "Strata")
        self.click(w.use_found_launcher_button)
        self.validate.assert_not_called()
        self.assert_no_diagnosis_or_open(w)

    def test_invalid_folder_and_invalid_candidate_leave_manual_choice_available(self):
        w, find = self.window()
        self.choose_engine(w, "PolyStrata")
        self.choose_folder(w, r"\\example.invalid\share")
        self.finish_folder(w, find, "invalid_folder")
        self.assertEqual(tuple(w.found_launcher_box.options["values"]), ())
        self.assertEqual(w.choose_launcher_button.options["state"], "normal")
        self.choose_folder(w)
        self.finish_folder(w, find, "ok", (REMOTE,))
        self.select_suggestion(w)
        self.validate.side_effect = gui.LauncherError("invalid_path")
        self.click(w.use_found_launcher_button)
        self.validate.assert_called_once_with(REMOTE)
        self.assertNotIn(REMOTE, w.launcher_state.get())
        self.assert_no_diagnosis_or_open(w)
        self.save.assert_not_called()

    @staticmethod
    def favorite(engine="PolyStrata", path=POLY):
        return launcher_favorites.FavoriteLauncher(engine, path, (1, 2, 3, 4, 5, 6))

    def test_favorite_save_and_remove_are_separate_explicit_per_engine_writes(self):
        w, _ = self.window()
        self.choose_engine(w, "PolyStrata")
        w.dialogs.askopenfilename.return_value = POLY
        self.click(w.choose_launcher_button)
        self.save.assert_not_called()
        self.forget.assert_not_called()
        self.load_saved.assert_not_called()
        favorite = self.favorite()
        self.save.return_value = favorite
        self.click(w.save_favorite_button)
        self.save.assert_called_once_with("PolyStrata", POLY)
        self.load_saved.return_value = favorite
        self.click(w.review_favorite_button)
        self.click(w.remove_favorite_button)
        self.forget.assert_called_once_with("PolyStrata")
        self.assert_no_diagnosis_or_open(w)

    def test_favorite_confirmation_decline_then_retry_is_explicit_and_revalidates(self):
        w, _ = self.window()
        self.choose_engine(w, "PolyStrata")
        self.load_saved.return_value = self.favorite()
        self.click(w.review_favorite_button)
        self.click(w.start_favorite_button)
        w.dialogs.askyesno.assert_not_called()
        self.assert_no_diagnosis_or_open(w)
        self.diagnose(w, "unreachable")
        self.launch.assert_not_called()
        w.dialogs.askyesno.return_value = False
        self.click(w.start_favorite_button)
        self.launch.assert_not_called()
        w.dialogs.askyesno.return_value = True
        self.click(w.start_favorite_button)
        self.click(w.start_favorite_button)
        self.assertEqual(self.check_saved.call_args_list, [call(self.favorite())] * 3)
        self.launch.assert_called_once_with(POLY)
        self.assertEqual(w.dialogs.askyesno.call_count, 2)
        w.job.start.assert_called_once()
        w.catalog_job.start.assert_not_called()
        self.save.assert_not_called()

    def test_missing_stale_or_wrong_engine_favorite_never_starts(self):
        for favorite in (None, self.favorite(engine="Strata", path=STRATA), self.favorite()):
            with self.subTest(favorite=favorite):
                w, _ = self.window()
                self.choose_engine(w, "PolyStrata")
                self.load_saved.return_value = favorite
                self.check_saved.side_effect = (
                    launcher_favorites.FavoriteError("stale")
                    if favorite is not None and favorite.engine == "PolyStrata"
                    else lambda record: record.path
                )
                self.diagnose(w, "unreachable")
                self.click(w.review_favorite_button)
                w.dialogs.askyesno.return_value = True
                self.click(w.start_favorite_button)
                self.launch.assert_not_called()
                self.save.assert_not_called()
                self.assertEqual(w.choose_launcher_button.options["state"], "normal")
                self.assertNotIn(POLY, w.launcher_state.get())
                self.assertNotIn(STRATA, w.launcher_state.get())
                if favorite is None or favorite.engine != "PolyStrata":
                    w.dialogs.askyesno.assert_not_called()

    def test_folder_search_never_opens_picker_in_wsl_json_or_custom_mode(self):
        for context, mode, engine in (("wsl", "manual", "PolyStrata"),
                                      ("windows", "file", "PolyStrata"),
                                      ("windows", "manual", None)):
            with self.subTest(context=context, mode=mode, engine=engine):
                w, find = self.window(context)
                if engine:
                    self.choose_engine(w, engine)
                w.mode.set(mode)
                w._update_mode()
                self.click(w.folder_launcher_button)
                w.dialogs.askdirectory.assert_not_called()
                find.start.assert_not_called()
                self.assert_no_diagnosis_or_open(w)

    def test_favorite_confirmation_may_not_open_after_same_port_engine_switch(self):
        w, _ = self.window()
        self.choose_engine(w, "PolyStrata")
        self.load_saved.side_effect = lambda engine: self.favorite() if engine == "PolyStrata" else None
        self.diagnose(w, "unreachable")
        self.click(w.review_favorite_button)

        def switch_while_confirming(*_args, **_kwargs):
            self.choose_engine(w, "Strata")
            return True

        w.dialogs.askyesno.side_effect = switch_while_confirming
        self.click(w.start_favorite_button)
        w.dialogs.askyesno.assert_called_once()
        self.launch.assert_not_called()
        self.save.assert_not_called()

    def test_existing_favorite_is_not_overwritten_when_replacement_is_declined(self):
        w, _ = self.window()
        self.choose_engine(w, "PolyStrata")
        w.dialogs.askopenfilename.return_value = OTHER
        self.click(w.choose_launcher_button)
        self.load_saved.return_value = self.favorite()
        w.dialogs.askyesno.return_value = False
        self.click(w.save_favorite_button)
        w.dialogs.askyesno.assert_called_once()
        self.assertIn(OTHER, w.dialogs.askyesno.call_args.args[1])
        self.save.assert_not_called()
        self.forget.assert_not_called()
        self.assert_no_diagnosis_or_open(w)

    def test_favorite_changed_while_confirmation_open_fails_after_yes(self):
        w, _ = self.window()
        self.choose_engine(w, "PolyStrata")
        self.load_saved.return_value = self.favorite()
        self.diagnose(w, "unreachable")
        self.check_saved.side_effect = (POLY, launcher_favorites.FavoriteError("stale"))
        w.dialogs.askyesno.return_value = True
        self.click(w.start_favorite_button)
        w.dialogs.askyesno.assert_called_once()
        self.assertIn(POLY, w.dialogs.askyesno.call_args.args[1])
        self.assertEqual(self.check_saved.call_count, 2)
        self.launch.assert_not_called()
        self.assertNotIn(POLY, w.favorite_state.get())
        self.assertEqual(w.start_favorite_button.options["state"], "disabled")
