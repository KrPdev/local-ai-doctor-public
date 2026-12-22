"""Installed-launcher suggestions are advisory; exercise Tk bindings with fakes."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from local_ai_doctor import gui

from test_gui_presets import Variable, widget


OLLAMA = r"C:\Example\Programs\Ollama\ollama app.exe"
OTHER_PATH = r"C:\Example\OllamaPortable\launcher.exe"
UNTRUSTED = r"\\example.invalid\share\launcher.cmd"


def combobox(*args, **options):
    control = widget(*args, **options)
    variable = options.get("textvariable", Variable())

    def current(index=None):
        values = tuple(control.options.get("values", ()))
        if index is None:
            return values.index(variable.get()) if variable.get() in values else -1
        variable.set(values[index])

    control.current.side_effect = current
    control.set.side_effect = variable.set
    control.get.side_effect = variable.get
    return control


class GuiLauncherDiscoveryTest(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.getaddrinfo", "subprocess.Popen", "os.system", "os.startfile"):
            patcher = patch(target, create=(target == "os.startfile"),
                            side_effect=AssertionError(f"unexpected call to {target}"))
            forbidden = patcher.start()
            self.addCleanup(patcher.stop)
            self.addCleanup(forbidden.assert_not_called)
        guards = {
            "windows_launch_available": Mock(return_value=True),
            "validate_launcher_path": Mock(side_effect=lambda path: path),
            "start_launcher": Mock(),
        }
        patcher = patch.multiple(gui, **guards)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.validate = guards["validate_launcher_path"]
        self.launch = guards["start_launcher"]

    def window(self, context="windows"):
        tk = SimpleNamespace(StringVar=Variable)
        ttk = SimpleNamespace(Combobox=combobox, **{name: widget for name in (
            "Frame", "Label", "Radiobutton", "Entry", "Button", "LabelFrame",
        )})
        find = Mock(busy=False)
        find.response = None

        def start(engine, real_context):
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

    def diagnose_unreachable(self, w):
        w.model.set("demo-id")
        self.click(w.diagnose_button)
        w.job.take.return_value = gui.Diagnosis("unreachable", reason="connect_refused")
        w.root.after.call_args.args[1]()

    def complete_search(self, w, find, paths):
        find.response = paths
        w.root.after.call_args.args[1]()

    def test_find_select_then_use_and_explicit_start_are_separate(self):
        w, find = self.window()
        self.choose_engine(w, "Ollama")
        w.model.set("typed-id")
        find.start.assert_not_called()
        w.root.after.assert_not_called()
        self.click(w.find_launcher_button)
        find.start.assert_called_once_with("Ollama", "windows")
        self.click(w.find_launcher_button)  # Queued double click while lookup is running.
        find.start.assert_called_once()
        self.complete_search(w, find, (OLLAMA, OTHER_PATH))
        self.assertEqual(len(w.found_launcher_box.options["values"]), 2)
        self.assertNotIn(OLLAMA, repr(w.found_launcher_box.options["values"]))
        self.assertNotIn(OTHER_PATH, repr(w.found_launcher_box.options["values"]))
        self.select_suggestion(w, 1)
        self.click(w.launch_engine_button)
        self.validate.assert_not_called()
        self.launch.assert_not_called()
        self.click(w.use_found_launcher_button)
        self.validate.assert_called_once_with(OTHER_PATH)
        self.click(w.launch_engine_button)
        self.launch.assert_not_called()  # Even a trusted selection still needs a current no-reply result.
        self.assertEqual(w.model.get(), "typed-id")
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()

        self.diagnose_unreachable(w)
        self.launch.assert_not_called()
        self.click(w.launch_engine_button)
        self.click(w.launch_engine_button)
        self.launch.assert_called_once_with(OTHER_PATH)
        w.job.start.assert_called_once()
        w.catalog_job.start.assert_not_called()
        find.start.assert_called_once()

    def test_no_candidates_or_declining_keeps_manual_fallback_available(self):
        for result in ((), (OLLAMA,)):
            with self.subTest(result=result):
                w, find = self.window()
                self.choose_engine(w, "Ollama")
                self.diagnose_unreachable(w)
                self.click(w.find_launcher_button)
                self.complete_search(w, find, result)
                if result:
                    self.select_suggestion(w)
                self.launch.reset_mock()
                self.validate.reset_mock()
                self.click(w.launch_engine_button)
                self.launch.assert_not_called()
                self.validate.assert_not_called()
                self.assertEqual(w.choose_launcher_button.options["state"], "normal")
                w.dialogs.askopenfilename.return_value = OTHER_PATH
                self.click(w.choose_launcher_button)
                self.validate.assert_called_once_with(OTHER_PATH)
                self.click(w.launch_engine_button)
                self.launch.assert_called_once_with(OTHER_PATH)
                w.job.start.assert_called_once()
                w.catalog_job.start.assert_not_called()

    def test_unrecognized_platform_mode_and_engine_do_not_scan(self):
        for context, mode, engine in (("wsl", "manual", "Ollama"),
                                      ("windows", "file", "Ollama"),
                                      ("windows", "manual", "PolyStrata"),
                                      ("windows", "manual", None)):
            with self.subTest(context=context, mode=mode, engine=engine):
                w, find = self.window(context)
                if engine is not None:
                    self.choose_engine(w, engine)
                w.mode.set(mode)
                w._update_mode()
                self.click(w.find_launcher_button)
                find.start.assert_not_called()
                w.dialogs.askopenfilename.assert_not_called()
                w.job.start.assert_not_called()
                w.catalog_job.start.assert_not_called()
                self.validate.assert_not_called()
                self.launch.assert_not_called()
                if context == "windows" and mode == "manual" and engine is not None:
                    self.assertEqual(w.choose_launcher_button.options["state"], "normal")

    def test_stale_suggestion_and_trusted_selection_never_persist_to_new_scope(self):
        w, find = self.window()
        self.choose_engine(w, "Ollama")
        self.click(w.find_launcher_button)
        w.mode.set("file")
        w._update_mode()
        w.mode.set("manual")
        w._update_mode()
        self.complete_search(w, find, (OLLAMA,))
        self.assertEqual(tuple(w.found_launcher_box.options["values"]), ())
        self.click(w.use_found_launcher_button)
        self.validate.assert_not_called()

        self.click(w.find_launcher_button)
        self.complete_search(w, find, (OLLAMA,))
        self.select_suggestion(w)
        self.click(w.use_found_launcher_button)
        self.validate.assert_called_once_with(OLLAMA)
        second, second_find = self.window()
        self.choose_engine(second, "Ollama")
        self.diagnose_unreachable(second)
        self.assertEqual(tuple(second.found_launcher_box.options["values"]), ())
        self.click(second.launch_engine_button)
        second_find.start.assert_not_called()
        self.launch.assert_not_called()

    def test_untrusted_or_changed_candidate_paths_are_revalidated_and_fail_closed(self):
        w, find = self.window()
        self.choose_engine(w, "Ollama")
        self.diagnose_unreachable(w)
        self.click(w.find_launcher_button)
        self.complete_search(w, find, (UNTRUSTED,))
        self.select_suggestion(w)
        self.validate.side_effect = gui.LauncherError("invalid_path")
        self.click(w.use_found_launcher_button)
        self.validate.assert_called_once_with(UNTRUSTED)
        self.click(w.launch_engine_button)
        self.launch.assert_not_called()
        self.assertNotIn(UNTRUSTED, w.launcher_state.get())
        w.job.start.assert_called_once()
        w.catalog_job.start.assert_not_called()
