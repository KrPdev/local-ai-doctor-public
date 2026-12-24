"""Launcher policy tests. No real file, Win32 lookup, or start operation."""

import ctypes
import os
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from local_ai_doctor import launcher


EXE = r"C:\Apps\Trusted\Launcher.EXE"
BATCH = r"C:\Apps\Trusted\Start Engine.cmd"
# Python 3.9 has no cwd argument for os.startfile.
IN_ITS_FOLDER = {"cwd": r"C:\Apps\Trusted"} if sys.version_info >= (3, 10) else {}


def entry(mode, attributes=0):
    return SimpleNamespace(st_mode=mode, st_file_attributes=attributes)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        patches = (
            patch.object(launcher, "windows_launch_available", return_value=True),
            patch.object(launcher, "_drive_type", return_value=3),
            patch.object(launcher.os, "lstat"),
            patch.object(launcher.os, "startfile", create=True),
        )
        self.available, self.drive, self.lstat, self.start = [patcher.start() for patcher in patches]
        for patcher in patches:
            self.addCleanup(patcher.stop)
        self.lstat.side_effect = lambda path: entry(
            stat.S_IFREG if path in {EXE, BATCH, r"C:\Apps\Trusted\Start Engine.bat"} else stat.S_IFDIR,
        )

    def assert_rejection(self, path, code):
        with self.assertRaises(launcher.LauncherError) as error:
            launcher.start_launcher(path)
        self.assertEqual(error.exception.code, code)
        self.assertEqual(str(error.exception), code)
        self.start.assert_not_called()

    def test_validate_normalizes_the_picker_path_and_does_not_launch(self):
        self.assertEqual(launcher.validate_launcher_path(EXE.replace("\\", "/")), EXE)
        self.drive.assert_called_once_with("C:\\")
        self.assertEqual(self.lstat.call_args_list, [
            call("C:\\"), call(r"C:\Apps"), call(r"C:\Apps\Trusted"), call(EXE),
        ])
        self.start.assert_not_called()

    def test_launch_opens_one_regular_file_with_no_arguments_or_elevation(self):
        launcher.start_launcher(EXE)
        self.start.assert_called_once_with(EXE, "open", **IN_ITS_FOLDER)

    def test_the_trusted_batch_extensions_use_the_same_windows_open_action(self):
        for path in (BATCH, r"C:\Apps\Trusted\Start Engine.bat"):
            with self.subTest(path=path):
                self.start.reset_mock()
                launcher.start_launcher(path)
                self.start.assert_called_once_with(path, "open", **IN_ITS_FOLDER)

    def test_non_windows_does_not_touch_the_filesystem(self):
        self.available.return_value = False
        self.assert_rejection(EXE, "unavailable")
        self.drive.assert_not_called()
        self.lstat.assert_not_called()

    def test_lexically_unsafe_paths_are_rejected_before_root_or_file_access(self):
        paths = (
            "", None, 100, r"Launcher.exe", r"C:Launcher.exe", r"\Apps\Launcher.exe",
            r"\\server\share\Launcher.exe", "//server/share/Launcher.exe",
            r"\\?\C:\Apps\Launcher.exe", r"\\.\C:\Apps\Launcher.exe",
            "file:///C:/Apps/Launcher.exe", "https://example.invalid/Launcher.exe",
            r"C:\Apps\..\Launcher.exe", r"C:\Apps\.\Launcher.exe",
            r"C:\Apps\\Launcher.exe", r"C:\Apps\Launcher.exe:payload.exe",
            r"C:\Apps\Launcher.exe ", r"C:\Apps\Launcher.exe.", r"C:\Apps.\Launcher.exe",
            r"C:\Apps\NUL.exe", r"C:\AUX.txt\Launcher.exe", r"C:\Apps\COM¹.exe",
            r"C:\Apps\%VARIABLE%\Launcher.exe", r"C:\Apps\Run!Script.cmd",
            'C:\\Apps\\Quoted"Name.exe', "C:\\Apps\\Bad\nName.exe",
            "C:\\Apps\\Bad\u202eName.exe", "C:\\Apps\\" + "a" * 250 + ".exe",
        )
        scripts = (r"C:\Apps & Tools\Start Engine.cmd", r"C:\Apps\Tâches\Start Engine.bat")
        for path in paths + scripts:
            with self.subTest(path=path):
                self.assert_rejection(path, "script_name" if path in scripts else "invalid_path")
        self.drive.assert_not_called()
        self.lstat.assert_not_called()

    def test_unsupported_file_types_never_access_the_drive(self):
        for extension in (".ps1", ".lnk", ".url", ".vbs", ".py", ".com", ".msi", ".scr", ""):
            with self.subTest(extension=extension):
                self.assert_rejection(r"C:\Apps\Start Engine" + extension, "unsupported_type")
        self.drive.assert_not_called()
        self.lstat.assert_not_called()

    def test_mapped_and_removable_drives_are_rejected_before_file_access(self):
        for drive_type in (0, 1, 2, 4, 5, 6):
            with self.subTest(drive_type=drive_type):
                self.drive.return_value = drive_type
                self.assert_rejection(EXE, "nonlocal_drive")
        self.lstat.assert_not_called()

    def test_never_traverses_a_junction_symlink_or_offline_placeholder(self):
        for unsafe in (
            entry(stat.S_IFLNK),
            entry(stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT),
            entry(stat.S_IFDIR, stat.FILE_ATTRIBUTE_OFFLINE),
            entry(stat.S_IFDIR, 0x00400000),
        ):
            with self.subTest(mode=unsafe.st_mode, attr=unsafe.st_file_attributes):
                self.lstat.reset_mock()
                self.lstat.side_effect = [entry(stat.S_IFDIR), unsafe]
                self.assert_rejection(EXE, "reparse_point")
                self.assertEqual(self.lstat.call_args_list, [call("C:\\"), call(r"C:\Apps")])

    def test_revalidates_if_the_chosen_file_was_replaced_before_start(self):
        self.assertEqual(launcher.validate_launcher_path(EXE), EXE)
        self.lstat.side_effect = [
            entry(stat.S_IFDIR), entry(stat.S_IFDIR), entry(stat.S_IFDIR),
            entry(stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT),
        ]
        self.assert_rejection(EXE, "reparse_point")

    def test_does_not_treat_a_directory_or_missing_item_as_executable(self):
        for moved in (entry(stat.S_IFDIR), FileNotFoundError("path-free output only")):
            with self.subTest(moved=moved):
                self.lstat.side_effect = [entry(stat.S_IFDIR), entry(stat.S_IFDIR), entry(stat.S_IFDIR), moved]
                self.assert_rejection(EXE, "not_file")

    def test_start_failure_is_path_free_and_does_not_retry(self):
        self.start.side_effect = OSError("private failure text")
        with self.assertRaises(launcher.LauncherError) as error:
            launcher.start_launcher(EXE)
        self.assertEqual(error.exception.code, "launch_failed")
        self.assertEqual(str(error.exception), "launch_failed")
        self.assertTrue(error.exception.__suppress_context__)
        self.start.assert_called_once_with(EXE, "open", **IN_ITS_FOLDER)


    def test_portable_app_keeps_its_private_runtime_out_of_the_engine(self):
        kernel, seen = Mock(), {}
        kernel.GetDllDirectoryW.side_effect = lambda size, buffer: setattr(buffer, "value", r"C:\Doctor\_internal") or 19
        self.start.side_effect = lambda *_, **__: seen.update(os.environ, dll=kernel.SetDllDirectoryW.call_args.args)
        private = {"TCL_LIBRARY": "doctor-tcl", "TK_LIBRARY": "doctor-tk", "_PYI_ARCHIVE_FILE": "doctor"}
        with patch.object(sys, "frozen", True, create=True), patch.object(
            ctypes, "WinDLL", return_value=kernel, create=True,
        ), patch.dict(os.environ, {**private, "ENGINE_SETTING": "kept"}):
            launcher.start_launcher(EXE)
            self.assertEqual({name: os.environ[name] for name in private}, private)
        self.assertEqual(seen["ENGINE_SETTING"], "kept")
        self.assertFalse(set(private) & set(seen))
        self.assertEqual(seen["dll"], (None,))
        kernel.SetDllDirectoryW.assert_called_with(r"C:\Doctor\_internal")


class WindowsDriveAPITests(unittest.TestCase):
    def test_the_reported_fixed_drive_must_be_an_ordinary_disk_volume(self):
        for device, expected in ((r"\Device\HarddiskVolume7", 3), (r"\??\C:\Apps", 0), (r"\Device\LanmanRedirector", 0)):
            with self.subTest(device=device):
                kernel = Mock()
                kernel.GetDriveTypeW.return_value = 3

                def mapping(name, result, _size):
                    self.assertEqual(name, "C:")
                    result.value = device
                    return len(device)

                kernel.QueryDosDeviceW.side_effect = mapping
                with patch.object(ctypes, "WinDLL", return_value=kernel, create=True):
                    self.assertEqual(launcher._drive_type("C:\\"), expected)
                kernel.GetDriveTypeW.assert_called_once_with("C:\\")

    def test_network_drive_does_not_request_a_mapping(self):
        kernel = Mock()
        kernel.GetDriveTypeW.return_value = 4
        with patch.object(ctypes, "WinDLL", return_value=kernel, create=True):
            self.assertEqual(launcher._drive_type("Z:\\"), 0)
        kernel.QueryDosDeviceW.assert_not_called()


if __name__ == "__main__":
    unittest.main()
