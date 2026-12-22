"""Exercise the explicit Windows engine launcher without opening a service or file."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from local_ai_doctor import gui

from test_gui_presets import Variable, widget


POLYSTRATA = r"C:\Tools\PolyStrata\start.exe"
STRATA = r"C:\Tools\Strata\start.cmd"


class GuiLauncherTest(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
            guard = patch(target, side_effect=AssertionError(f"unexpected call to {target}"))
            forbidden = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(forbidden.assert_not_called)
        guards = {
            "windows_launch_available": Mock(return_value=True),
            "validate_launcher_path": Mock(side_effect=lambda path: path),
            "start_launcher": Mock(),
        }
        patcher = patch.multiple(gui, **guards)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.launch = guards["start_launcher"]
        self.validate = guards["validate_launcher_path"]

    def window(self, context="windows"):
        tk = SimpleNamespace(StringVar=Variable)
        ttk = SimpleNamespace(**{name: widget for name in (
            "Frame", "Label", "Radiobutton", "Entry", "Button", "LabelFrame", "Combobox",
        )})
        return gui.DoctorWindow(widget(), (tk, ttk, Mock()), context, "en",
                                job=Mock(busy=False), catalog_job=Mock(busy=False))

    @staticmethod
    def choose_engine(w, name):
        w.preset_box.options["textvariable"].set(name)
        w.preset_box.bindings["<<ComboboxSelected>>"](Mock(widget=w.preset_box))

    @staticmethod
    def choose_launcher(w, path):
        w.dialogs.askopenfilename.return_value = path
        w.choose_launcher_button.options["command"]()

    @staticmethod
    def start(w):
        w.launch_engine_button.options["command"]()

    @staticmethod
    def diagnose(w, status):
        w.diagnose_button.options["command"]()
        w.job.take.return_value = gui.Diagnosis(status, reason="connect_refused" if status == "unreachable" else None)
        w.root.after.call_args.args[1]()

    @staticmethod
    def catalog(w, status):
        w.load_models_button.options["command"]()
        w.catalog_job.take.return_value = {
            "status": status, "model_ids": (),
            "reason": "connect_refused" if status == "unreachable" else None,
        }
        w.root.after.call_args.args[1]()

    def test_only_explicit_start_after_current_refusal_opens_once(self):
        w = self.window()
        self.choose_engine(w, "PolyStrata")
        self.choose_launcher(w, POLYSTRATA)
        w.model.set("keep-text")
        self.start(w)
        self.launch.assert_not_called()
        w.job.start.assert_not_called()
        w.catalog_job.start.assert_not_called()
        w.root.after.assert_not_called()

        self.diagnose(w, "ok")
        self.start(w)
        self.launch.assert_not_called()
        self.diagnose(w, "unreachable")
        self.launch.assert_not_called()
        self.assertEqual(w.launch_engine_button.options["state"], "normal")
        diagnostic_calls = w.job.start.call_count
        self.start(w)
        self.start(w)
        self.launch.assert_called_once_with(POLYSTRATA)
        self.assertEqual(w.job.start.call_count, diagnostic_calls)
        w.catalog_job.start.assert_not_called()
        self.assertEqual(w.model.get(), "keep-text")
        self.assertEqual(w.launcher_state.get(), w.launcher_t["requested"])
        self.assertNotIn(POLYSTRATA, w.launcher_state.get())
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")

    def test_trust_is_per_engine_even_on_same_port_and_only_in_this_window(self):
        w = self.window()
        self.choose_engine(w, "PolyStrata")
        self.choose_launcher(w, POLYSTRATA)
        self.diagnose(w, "unreachable")
        self.choose_engine(w, "Strata")
        self.choose_launcher(w, STRATA)
        self.start(w)  # Previous result belonged to PolyStrata, despite the identical URL.
        self.launch.assert_not_called()
        self.diagnose(w, "unreachable")
        self.choose_launcher(w, "")  # Cancellation never replaces a trusted path.
        self.start(w)
        self.launch.assert_called_once_with(STRATA)

        self.choose_engine(w, "PolyStrata")
        self.diagnose(w, "unreachable")
        self.start(w)
        self.launch.assert_called_once_with(STRATA)
        self.choose_launcher(w, POLYSTRATA)
        self.start(w)
        self.assertEqual([call.args for call in self.launch.call_args_list], [(STRATA,), (POLYSTRATA,)])

        later_window = self.window()
        self.choose_engine(later_window, "PolyStrata")
        self.diagnose(later_window, "unreachable")
        self.start(later_window)
        self.assertEqual(self.launch.call_count, 2)

    def test_catalog_refusal_may_enable_start_but_never_runs_it(self):
        w = self.window()
        self.choose_engine(w, "Ollama")
        self.choose_launcher(w, POLYSTRATA)
        self.catalog(w, "unreachable")
        self.launch.assert_not_called()
        w.job.start.assert_not_called()
        self.catalog(w, "ok")
        self.start(w)
        self.launch.assert_not_called()
        self.catalog(w, "unreachable")
        self.start(w)
        self.launch.assert_called_once_with(POLYSTRATA)
        w.job.start.assert_not_called()
        self.assertEqual(w.catalog_job.start.call_count, 3)

    def test_chooser_and_start_are_guarded_outside_manual_named_windows_session(self):
        for context, mode, engine, busy in (
            ("wsl", "manual", "PolyStrata", False),
            ("windows", "file", "PolyStrata", False),
            ("windows", "manual", None, False),
            ("windows", "manual", "PolyStrata", True),
        ):
            with self.subTest(context=context, mode=mode, engine=engine, busy=busy):
                w = self.window(context)
                if engine is not None:
                    self.choose_engine(w, engine)
                w.mode.set(mode)
                w.job.busy = busy
                w._update_mode()
                self.choose_launcher(w, POLYSTRATA)
                self.start(w)
                w.dialogs.askopenfilename.assert_not_called()
                w.job.start.assert_not_called()
                w.catalog_job.start.assert_not_called()
                self.validate.assert_not_called()
                self.launch.assert_not_called()

    def test_invalid_selection_or_latest_address_change_does_not_activate_launcher(self):
        w = self.window()
        self.choose_engine(w, "PolyStrata")
        self.validate.side_effect = gui.LauncherError("invalid_path")
        self.choose_launcher(w, r"\\example.invalid\share\start.exe")
        self.diagnose(w, "unreachable")
        self.start(w)
        self.launch.assert_not_called()

        self.validate.side_effect = lambda path: path
        self.choose_launcher(w, POLYSTRATA)
        w.endpoint.set("http://non-loopback.invalid:8080/v1")
        self.start(w)
        self.launch.assert_not_called()

    def test_failed_open_does_not_expose_path_or_allow_double_activation(self):
        w = self.window()
        self.choose_engine(w, "PolyStrata")
        self.choose_launcher(w, POLYSTRATA)
        self.diagnose(w, "unreachable")
        self.launch.side_effect = gui.LauncherError("launch_failed")
        self.start(w)
        self.start(w)
        self.launch.assert_called_once_with(POLYSTRATA)
        self.assertEqual(w.launcher_state.get(), w.launcher_t["failed"])
        self.assertNotIn(POLYSTRATA, w.launcher_state.get())
        self.assertEqual(w.launch_engine_button.options["state"], "disabled")

    def test_modal_file_picker_may_not_bind_a_target_that_changed(self):
        w = self.window()
        self.choose_engine(w, "PolyStrata")

        def returns_after_engine_switch(**_options):
            self.choose_engine(w, "Strata")
            return POLYSTRATA

        w.dialogs.askopenfilename.side_effect = returns_after_engine_switch
        self.choose_launcher(w, POLYSTRATA)
        self.validate.assert_not_called()
        self.diagnose(w, "unreachable")
        self.start(w)
        self.launch.assert_not_called()
