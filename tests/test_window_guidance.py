"""Window, launcher and favorite behavior added in 0.3.0a6, with synthetic data only."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from local_ai_doctor import gui, launcher, launcher_discovery as discovery, launcher_favorites as favorites, probe

import test_gui_launcher_scope as scope
from test_launcher_folder_discovery import Entry, Listing
from test_probe import MemorySocket, http, model_response


URL = "http://127.0.0.1:8765/v1"
FILE = r"C:\Fixture\PolyStrata\PolyStrata.exe"


def answer(*sockets):
    waiting = list(sockets)
    return patch.object(probe.socket, "socket", side_effect=lambda *_: waiting.pop(0))


class SyntheticWindow(unittest.TestCase):
    setUp = scope.GuiLauncherScopeTest.setUp
    click = staticmethod(scope.GuiLauncherScopeTest.click)
    choose_engine = staticmethod(scope.GuiLauncherScopeTest.choose_engine)
    diagnose = scope.GuiLauncherScopeTest.diagnose
    make = scope.GuiLauncherScopeTest.window
    choose_folder = scope.GuiLauncherScopeTest.choose_folder

    def window(self):
        return self.make()[0]

    def ready(self):
        w = self.window()
        self.choose_engine(w, "PolyStrata")
        w._bind_launcher(FILE)
        return w


class StartAgainTest(SyntheticWindow):
    def test_an_engine_that_answered_can_be_started_again_after_a_new_refusal(self):
        w = self.ready()
        self.diagnose(w, "unreachable")
        self.click(w.launch_engine_button)
        self.diagnose(w, "ok")
        self.diagnose(w, "unreachable")
        self.assertEqual(w.launch_engine_button.options["state"], "normal")

    def test_a_repeated_refusal_keeps_start_disabled_and_says_why(self):
        w = self.ready()
        self.diagnose(w, "unreachable")
        self.click(w.launch_engine_button)
        self.diagnose(w, "unreachable")
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")
        self.assertEqual(w.launcher_state.get(), w.launcher_t["already_requested"])


class LauncherMessageTest(SyntheticWindow):
    def test_each_refusal_has_its_own_explanation(self):
        w = self.ready()
        seen = set()
        for code in ("script_name", "nonlocal_drive", "reparse_point", "invalid_path"):
            self.validate.side_effect = gui.LauncherError(code)
            w._bind_launcher(FILE)
            seen.add(w.launcher_state.get())
        self.assertEqual(len(seen), 4)

    def test_folder_search_reports_a_known_but_refused_launcher(self):
        w, find = self.make()
        self.choose_engine(w, "PolyStrata")
        self.choose_folder(w)
        find.response = discovery.FolderSearchResult((), "ok", True)
        w.root.after.call_args.args[1]()
        self.assertEqual(w.discovery_state.get(), w.launcher_t["script_name"])

    def test_failed_first_save_does_not_claim_an_existing_favorite_changed(self):
        w = self.ready()
        self.save.side_effect = gui.FavoriteError("invalid")
        self.click(w.save_favorite_button)
        self.assertEqual(w.favorite_state.get(), w.launcher_t["favorite_not_saved"])
        self.assertEqual(w.remove_favorite_button.options["state"], "disabled")

    def test_a_changed_favorite_shows_where_it_is(self):
        w = self.ready()
        self.load_saved.side_effect = gui.FavoriteError("stale", path=FILE)
        self.click(w.review_favorite_button)
        self.assertIn(FILE, w.favorite_state.get())


class LauncherFileTest(unittest.TestCase):
    def test_scripts_in_ordinary_but_unsupported_folders_get_a_specific_code(self):
        for folder in ("Rémi", "Program Files (x86)", "IA + jeux"):
            with self.subTest(folder), self.assertRaisesRegex(launcher.LauncherError, "^script_name$"):
                launcher._lexical_path(f"C:\\{folder}\\run-polystrata.bat")
            self.assertTrue(launcher._lexical_path(f"C:\\{folder}\\engine.exe"))

    def search(self, engine, folder, name, validate):
        with patch.object(discovery, "windows_launch_available", return_value=True), \
                patch.object(discovery, "_safe_directory", return_value=True), \
                patch.object(discovery.os, "scandir", return_value=Listing([Entry(name)])), \
                patch.object(discovery, "validate_launcher_path", side_effect=validate):
            return discovery.find_launchers_in_folder(engine, folder)

    def test_folder_search_keeps_track_of_refused_scripts(self):
        folder = "C:\\Rémi\\PolyStrata"
        result = self.search("PolyStrata", folder, "run-qwen.bat", launcher._lexical_path)
        self.assertEqual((result.paths, result.status, result.refused), ((), "ok", True))

    def test_release_folders_are_recognized_for_the_right_product_only(self):
        for name, engine, found in (
            ("PolyStrata-0.5.0", "PolyStrata", True), ("polystrata-v1.2", "PolyStrata", True), ("strata-2", "Strata", True),
            ("strata-tools", "Strata", False), ("polystrata-0.5", "Strata", False), ("polystrata-1.2-old", "PolyStrata", False),
        ):
            with self.subTest(name=name, engine=engine):
                result = self.search(engine, "C:\\Fixture\\" + name, "run-qwen.bat", lambda path: path)
                self.assertEqual(bool(result.paths), found)

    def test_one_pair_of_quotes_around_a_registered_path_is_ignored(self):
        path = r"C:\Apps\LM Studio.exe"
        for value, expected in ((f'"{path}"', (path,)), (f'"{path}" --flag', ()), (f'""{path}""', ())):
            with self.subTest(value), patch.object(discovery, "windows_launch_available", return_value=True), \
                    patch.object(discovery, "_registered_app_paths", return_value=(value,)), \
                    patch.object(discovery, "validate_launcher_path", side_effect=launcher._lexical_path):
                self.assertEqual(discovery.find_launchers("LM Studio"), expected)


class FavoriteStoreTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for name, value in (("_store_folder", Mock(return_value=Path(directory.name))),
                            ("_inspect_launcher", Mock(return_value=(FILE, (1, 2, 3, 4, 5, 6))))):
            patcher = patch.object(favorites, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_brief_lock_by_another_program_is_retried(self):
        real, calls = os.replace, []

        def replace(*args):
            calls.append(args)
            if len(calls) < 3:
                raise PermissionError
            return real(*args)

        with patch.object(favorites.os, "replace", side_effect=replace), patch.object(favorites.time, "sleep") as pause:
            favorites.set_favorite("PolyStrata", FILE)
        self.assertEqual((len(calls), pause.call_count), (3, 2))

    def test_a_lasting_lock_still_fails_and_leaves_no_temporary_file(self):
        with patch.object(favorites.os, "replace", side_effect=PermissionError), patch.object(favorites.time, "sleep"):
            with self.assertRaisesRegex(favorites.FavoriteError, "^store_error$"):
                favorites.set_favorite("PolyStrata", FILE)
        self.assertEqual(list(favorites._store_folder(create=False).iterdir()), [])

    def test_stale_error_carries_the_path_apart_from_its_message(self):
        favorites.set_favorite("PolyStrata", FILE)
        favorites._inspect_launcher.return_value = (FILE, (1, 2, 3, 4, 5, 7))
        with self.assertRaises(favorites.FavoriteError) as caught:
            favorites.get_favorite("PolyStrata")
        self.assertEqual((caught.exception.code, caught.exception.path), ("stale", FILE))
        self.assertNotIn("Fixture", repr(caught.exception) + str(caught.exception))


class DiagnosisHintTest(SyntheticWindow):
    def result(self, body, expected="demo"):
        with answer(MemorySocket(body)):
            return gui.run_diagnostic(gui.SubmittedInput("manual", endpoint=URL, expected_model=expected), "windows")

    def test_an_empty_list_is_not_presented_as_a_wrong_identifier(self):
        # Several Ollama versions send null instead of an empty list.
        for body in (model_response(), http(b'{"object":"list","data":null}')):
            result = self.result(body)
            self.assertEqual(result.status, "model_missing")
            for language in gui.LANGUAGES:
                self.assertEqual(gui.result_text(result, "windows", language)[3], gui.STRINGS[language]["catalog_empty"])
        self.assertEqual(self.result(http(b'{"data":null}')).status, "not_api")

    def test_similar_identifier_is_shown_but_kept_out_of_repr_and_the_copied_text(self):
        w = self.window()
        w.model.set("demo")
        result = self.result(model_response("demo:latest"))
        self.assertNotIn("demo:latest", repr(result))
        w._status(result)
        self.assertIn("demo:latest", w.outputs[3].get())
        self.assertEqual(w.model.get(), "demo")
        self.click(w.copy_button)
        copied = w.root.clipboard_append.call_args.args[0]
        self.assertIn("HTTP 200", copied)
        for private in ("demo", "8765", "127.0.0.1"):
            self.assertNotIn(private, copied)

    def test_copy_is_offered_only_for_a_finished_check(self):
        w = self.window()
        self.assertEqual(w.copy_button.options["state"], "disabled")
        w._status(gui.Diagnosis("checking"))
        self.assertEqual(w.copy_button.options["state"], "disabled")
        w._status(gui.Diagnosis("unreachable"))
        self.assertEqual(w.copy_button.options["state"], "normal")
        self.click(w.copy_button)
        self.assertEqual(w.copy_state.get(), w.t["copied"])
        w._status(gui.Diagnosis("idle"))
        self.assertEqual(w.copy_state.get(), "")

    def test_filter_on_a_partial_list_does_not_claim_the_model_is_unknown(self):
        w = self.window()
        w._model_ids, w._catalog_partial = ("one",), True
        w.model_filter.set("two")
        self.assertIn(w.t["catalog_no_match_partial"], w.catalog_state.get())


class ProfileMessageTest(unittest.TestCase):
    def test_missing_and_unreadable_profiles_are_named(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "profile.json"
            for content, key in ((None, "no_file"), ("{", "invalid_profile"), ("[]", "invalid_profile"),
                                 (json.dumps({"config_version": 1, "context": "windows", "endpoint": {}}), "invalid_profile")):
                if content is not None:
                    path.write_text(content, encoding="utf-8")
                result = gui.run_diagnostic(
                    gui.SubmittedInput("file", config_path=None if content is None else str(path)), "windows")
                for language in gui.LANGUAGES:
                    self.assertEqual(gui.result_text(result, "windows", language)[3], gui.STRINGS[language][key])


class ProfileFileTest(SyntheticWindow):
    def test_choosing_the_same_file_again_clears_the_old_result(self):
        w = self.window()
        w.mode.set("file")
        w._update_mode()
        w.dialogs.askopenfilename.return_value = "profile.json"
        self.click(w.file_button)
        w._status(gui.Diagnosis("ok"))
        self.click(w.file_button)
        self.assertEqual(w._shown_diagnosis.status, "idle")

    def test_cancelled_shortcut_changes_nothing(self):
        w = self.window()
        w._status(gui.Diagnosis("ok"))
        w.dialogs.askopenfilename.return_value = ""
        w.root.bindings["<Control-o>"](Mock())
        self.assertEqual((w.mode.get(), w._shown_diagnosis.status), ("manual", "ok"))
        w.dialogs.askopenfilename.return_value = "profile.json"
        w.root.bindings["<Control-o>"](Mock())
        self.assertEqual((w.mode.get(), w.path, w._shown_diagnosis.status), ("file", "profile.json", "idle"))


class TextTest(unittest.TestCase):
    def test_portable_failure_does_not_mention_a_command_line(self):
        for language in gui.LANGUAGES:
            normal = gui.result_text(gui.Diagnosis("failed"), "windows", language)[3]
            with patch.object(sys, "frozen", True, create=True):
                portable = gui.result_text(gui.Diagnosis("failed"), "windows", language)[3]
            self.assertNotEqual(normal, portable)

    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(set(gui.STRINGS["en"]), set(gui.STRINGS["fr"]))
        self.assertEqual(set(gui.LAUNCHER_STRINGS["en"]), set(gui.LAUNCHER_STRINGS["fr"]))


class RealWindowTest(unittest.TestCase):
    def open(self, height=768):
        try:
            ui = gui._load_tk()
            root = ui[0].Tk()
        except Exception as error:
            raise unittest.SkipTest("Tk or a display is unavailable.") from error
        self.addCleanup(root.destroy)
        with patch.object(root, "winfo_screenheight", return_value=height):
            window = gui.open_window(root, ui, "windows", "fr", language_saver=Mock())
        self.assertLessEqual(root.winfo_reqheight(), height)
        root.update()
        return root, window

    def test_wheel_scrolls_the_page_and_never_changes_a_setting(self):
        root, window = self.open(600)
        area = next(child for child in root.winfo_children() if child.winfo_class() == "Canvas")
        window.preset.set("Ollama")
        window._apply_preset()
        window._model_ids = ("a", "b")
        window.model_entry.configure(values=("a", "b"))
        window.model.set("a")
        for box in (window.preset_box, window.model_entry, window.language_box):
            area.yview_moveto(0)
            box.event_generate("<MouseWheel>", delta=-120)
            root.update()
            self.assertGreater(area.canvasy(0), 0)
        self.assertEqual((window.preset.get(), window.model.get(), window.lang), ("Ollama", "a", "fr"))

    def test_touchpad_steps_add_up_to_one_wheel_notch(self):
        root, window = self.open(600)
        area = next(child for child in root.winfo_children() if child.winfo_class() == "Canvas")
        for _ in range(12):
            window.diagnose_button.event_generate("<MouseWheel>", delta=-10)
        root.update()
        self.assertEqual(area.canvasy(0), 40)

    def test_window_stays_on_a_short_screen(self):
        root, _ = self.open(768)
        self.assertGreaterEqual(root.winfo_y(), 0)
        self.assertLessEqual(root.winfo_y() + root.winfo_height(), 768 - 40)

    def test_result_becomes_visible_when_a_check_ends(self):
        root, window = self.open(560)
        area = next(child for child in root.winfo_children() if child.winfo_class() == "Canvas")
        area.yview_moveto(0)
        window.job = Mock(busy=False, take=Mock(return_value=gui.Diagnosis("unreachable")))
        window._diagnosis_revision = window._catalog_revision
        window._poll()
        root.update()
        bottom = window.findings.winfo_rooty() - area.winfo_rooty() + window.findings.winfo_height()
        self.assertLessEqual(bottom, area.winfo_height())

    def test_found_launchers_come_before_start_in_keyboard_order(self):
        root, window = self.open()
        window._launcher_supported = True
        order = [str(child) for child in window.launch_engine_button.master.winfo_children()]
        self.assertLess(order.index(str(window.use_found_launcher_button)), order.index(str(window.launch_engine_button)))


if __name__ == "__main__":
    unittest.main()
