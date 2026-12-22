"""Launcher suggestions from bounded, mocked Windows sources only."""

import contextlib
import io
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from local_ai_doctor import launcher, launcher_discovery as discovery


DEFAULT_OLLAMA = r"C:\Fixture\Local\Programs\Ollama\ollama app.exe"
APP_PATH_OLLAMA = r"D:\Installed\Ollama\ollama app.exe"
APP_PATH_LM = r"D:\Installed\LM Studio\LM Studio.exe"


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        for name, patcher in (
            ("available", patch.object(discovery, "windows_launch_available", return_value=True)),
            ("registered", patch.object(discovery, "_registered_app_paths", return_value=())),
            ("validator", patch.object(discovery, "validate_launcher_path", side_effect=lambda path: path.replace("/", "\\"))),
            ("start", patch.object(launcher.os, "startfile", create=True)),
            ("environ", patch.object(discovery.os, "environ", {"LOCALAPPDATA": r"C:\Fixture\Local", "PATH": r"E:\DoNotScan"})),
        ):
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def test_exact_engine_scopes_lookup_and_adds_only_the_documented_ollama_path(self):
        self.registered.return_value = (APP_PATH_OLLAMA,)
        self.assertEqual(discovery.find_launchers("Ollama"), (APP_PATH_OLLAMA, DEFAULT_OLLAMA))
        self.registered.assert_called_once_with("ollama app.exe")
        self.assertEqual(self.validator.call_args_list, [call(APP_PATH_OLLAMA), call(DEFAULT_OLLAMA)])
        self.start.assert_not_called()

    def test_lm_studio_uses_only_the_named_registration(self):
        self.registered.return_value = (APP_PATH_LM,)
        self.assertEqual(discovery.find_launchers("LM Studio"), (APP_PATH_LM,))
        self.registered.assert_called_once_with("LM Studio.exe")
        self.validator.assert_called_once_with(APP_PATH_LM)
        self.start.assert_not_called()

    def test_unsupported_choice_and_platform_do_not_read_locations(self):
        for engine in ("Strata", "PolyStrata", "Other", "lm studio", None, ["Ollama"]):
            self.assertEqual(discovery.find_launchers(engine), ())
        self.available.return_value = False
        self.assertEqual(discovery.find_launchers("Ollama"), ())
        self.assertEqual(discovery.SUPPORTED_DISCOVERY_ENGINES, ("Ollama", "LM Studio"))
        self.available.assert_called_once()
        self.registered.assert_not_called()
        self.validator.assert_not_called()
        self.start.assert_not_called()

    def test_duplicate_windows_paths_are_checked_once(self):
        self.registered.return_value = (DEFAULT_OLLAMA.replace("\\", "/"), DEFAULT_OLLAMA.upper())
        self.assertEqual(discovery.find_launchers("Ollama"), (DEFAULT_OLLAMA,))
        self.validator.assert_called_once_with(DEFAULT_OLLAMA.replace("\\", "/"))
        self.start.assert_not_called()

    def test_registration_must_contain_exact_desktop_executable_name_without_quick_launch_arguments(self):
        self.registered.return_value = (
            APP_PATH_LM + " --unsafe-fixture-arg", f'"{APP_PATH_LM}"', r"D:\Installed\LM Studio.lnk",
            r"D:\Installed\lms.exe", r"D:\Installed\other.exe", APP_PATH_LM,
        )
        self.assertEqual(discovery.find_launchers("LM Studio"), (APP_PATH_LM,))
        self.validator.assert_called_once_with(APP_PATH_LM)
        self.start.assert_not_called()

    def test_invalid_existing_or_unsafe_paths_are_omitted_quietly(self):
        self.registered.return_value = (APP_PATH_OLLAMA,)
        self.validator.side_effect = [launcher.LauncherError("not_file"), launcher.LauncherError("reparse_point")]
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(discovery.find_launchers("Ollama"), ())
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", ""))
        self.start.assert_not_called()

    def test_actual_launcher_validation_rejects_nonlocal_paths_before_drive_or_file_checks(self):
        self.registered.return_value = (
            r"\\remote\share\LM Studio.exe", r"\\?\C:\Somewhere\LM Studio.exe",
            r"C:\Somewhere\..\LM Studio.exe", r"C:\Somewhere\LM Studio.exe:LM Studio.exe",
        )
        with patch.object(discovery, "validate_launcher_path", launcher.validate_launcher_path), patch.object(
            launcher, "windows_launch_available", return_value=True
        ), patch.object(launcher, "_drive_type") as drive, patch.object(launcher.os, "lstat") as lstat:
            self.assertEqual(discovery.find_launchers("LM Studio"), ())
        drive.assert_not_called()
        lstat.assert_not_called()
        self.start.assert_not_called()

    def test_absence_of_documented_local_app_directory_uses_no_fallback_search(self):
        self.environ.pop("LOCALAPPDATA")
        self.assertEqual(discovery.find_launchers("Ollama"), ())
        self.validator.assert_not_called()
        self.start.assert_not_called()


class AppPathsReadTests(unittest.TestCase):
    def fixture(self):
        return types.SimpleNamespace(
            HKEY_CURRENT_USER=101, HKEY_LOCAL_MACHINE=102, KEY_QUERY_VALUE=1,
            KEY_WOW64_32KEY=0x200, KEY_WOW64_64KEY=0x100, REG_SZ=1, REG_EXPAND_SZ=2,
            OpenKey=MagicMock(), QueryValueEx=Mock(),
        )

    def test_reads_only_three_exact_default_values_with_minimum_registry_access(self):
        registry = self.fixture()
        registry.QueryValueEx.side_effect = [(APP_PATH_LM, 1), ("%LOCALAPPDATA%\\LM Studio.exe", 2), (b"bytes", 1)]
        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertEqual(discovery._registered_app_paths("LM Studio.exe"), (APP_PATH_LM,))
        key = r"Software\Microsoft\Windows\CurrentVersion\App Paths\LM Studio.exe"
        self.assertEqual(registry.OpenKey.call_args_list, [
            call(101, key, 0, 0x001), call(102, key, 0, 0x101), call(102, key, 0, 0x201),
        ])
        self.assertEqual(len(registry.QueryValueEx.call_args_list), 3)
        self.assertTrue(all(query.args[1] == "" for query in registry.QueryValueEx.call_args_list))

    def test_no_access_to_other_registry_keys_even_if_the_helper_is_called_directly(self):
        registry = self.fixture()
        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertEqual(discovery._registered_app_paths("notepad.exe"), ())
        registry.OpenKey.assert_not_called()
        registry.QueryValueEx.assert_not_called()

    def test_missing_and_inaccessible_keys_do_not_expand_coverage(self):
        registry = self.fixture()
        registry.OpenKey.side_effect = [FileNotFoundError(), PermissionError(), FileNotFoundError()]
        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertEqual(discovery._registered_app_paths("ollama app.exe"), ())
        self.assertEqual(registry.OpenKey.call_count, 3)
        registry.QueryValueEx.assert_not_called()


if __name__ == "__main__":
    unittest.main()
