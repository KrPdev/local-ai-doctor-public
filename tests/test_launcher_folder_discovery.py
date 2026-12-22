"""One-folder Windows discovery bounds with in-memory metadata only."""

import ntpath
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

from local_ai_doctor import launcher_discovery as discovery


ROOT = r"C:\Fixture\Documents"


def metadata(mode, flags=0):
    return SimpleNamespace(st_mode=mode, st_file_attributes=flags)


class Entry:
    def __init__(self, name, *, mode=stat.S_IFREG, flags=0):
        self.name = name
        self.meta = metadata(mode, flags)
        self.inspections = []

    @property
    def path(self):
        raise AssertionError("Entry path should never be trusted")

    def is_dir(self, follow_symlinks):
        assert follow_symlinks is False
        return stat.S_ISDIR(self.meta.st_mode)

    def stat(self, follow_symlinks):
        assert follow_symlinks is False
        self.inspections.append(follow_symlinks)
        return self.meta


class Listing:
    def __init__(self, entries):
        self.entries = iter(entries)

    def __enter__(self):
        return self

    def __next__(self):
        return next(self.entries)

    def __exit__(self, *_):
        return False


def directory(name, flags=0):
    return Entry(name, mode=stat.S_IFDIR, flags=flags)


class FolderFindTests(unittest.TestCase):
    def setUp(self):
        self.tree = {}
        for label, patcher in (
            ("available", patch.object(discovery, "windows_launch_available", return_value=True)),
            ("safe", patch.object(discovery, "_safe_directory", return_value=True)),
            ("open_dir", patch.object(discovery.os, "scandir", side_effect=self.scandir)),
            ("validate", patch.object(discovery, "validate_launcher_path", side_effect=lambda path: path)),
            ("registry", patch.object(discovery, "_registered_app_paths", side_effect=AssertionError("Registry mixed into scoped search"))),
        ):
            setattr(self, label, patcher.start())
            self.addCleanup(patcher.stop)

    def scandir(self, root):
        if root not in self.tree:
            raise AssertionError("Enumeration outside the permitted fixture")
        value = self.tree[root]
        if isinstance(value, OSError):
            raise value
        return Listing(value)

    def test_explicit_polystrata_wrapper_is_found_without_using_prefix_match_for_strata(self):
        script = "Lancer-Test-PolyStrata.cmd"
        self.tree[ROOT] = [
            Entry(script), Entry("Lancer-Test-Strata.cmd"), Entry("Start-here.bat"),
            Entry("run-unrelated.bat"), Entry("Install-PolyStrata.cmd"), Entry("Launch-PolyStrata-Install.bat"),
            Entry("Launch-Strata-PolyStrata.cmd"), Entry("PolyStrata.lnk"),
        ]
        result = discovery.find_launchers_in_folder("PolyStrata", ROOT)
        self.assertEqual(result, discovery.FolderSearchResult((ntpath.join(ROOT, script),), "ok"))
        self.validate.assert_called_once_with(ntpath.join(ROOT, script))
        self.registry.assert_not_called()

    def test_generated_batch_files_need_the_matching_project_root_or_terminal(self):
        strata = ntpath.join(ROOT, "Strata")
        terminal = ntpath.join(strata, "terminal")
        self.tree = {
            ROOT: [Entry("run-Generic.bat"), directory("Strata"), directory("PolyStrata")],
            strata: [Entry("run-ModelA.bat"), directory("terminal"), Entry("run-updater.bat")],
            terminal: [Entry("run-ModelB.bat")],
            ntpath.join(ROOT, "PolyStrata"): [Entry("run-ModelC.bat")],
        }
        result = discovery.find_launchers_in_folder("Strata", ROOT)
        self.assertEqual(result, discovery.FolderSearchResult((
            ntpath.join(strata, "run-ModelA.bat"), ntpath.join(terminal, "run-ModelB.bat"),
        ), "ok"))

    def test_a_generated_run_name_does_not_override_a_foreign_engine_token(self):
        for given, foreign in (("PolyStrata", "Strata"), ("Strata", "PolyStrata")):
            parent = ntpath.join(ROOT, given)
            self.assertFalse(discovery._candidate_name(given, parent, f"run-{foreign}.bat"))
            self.assertFalse(discovery._candidate_name(given, parent, f"run-{foreign}.v2.bat"))
            self.assertFalse(discovery._candidate_name(given, parent, f"run-model.{foreign}-elaborate.bat"))

    def test_desktop_names_only_for_ollama_or_lm_studio(self):
        plain_file = Entry("notes.txt")
        self.tree[ROOT] = [Entry("OLLAMA APP.EXE"), Entry("ollama.exe"), Entry("LM Studio.exe"), plain_file]
        self.assertEqual(discovery.find_launchers_in_folder("Ollama", ROOT).paths, (ntpath.join(ROOT, "OLLAMA APP.EXE"),))
        self.assertEqual(discovery.find_launchers_in_folder("LM Studio", ROOT).paths, (ntpath.join(ROOT, "LM Studio.exe"),))
        self.assertEqual(plain_file.inspections, [])
        self.registry.assert_not_called()

    def test_links_hidden_private_and_traversal_entries_are_not_followed(self):
        self.tree[ROOT] = [
            directory("Hidden", stat.FILE_ATTRIBUTE_HIDDEN),
            directory("System", stat.FILE_ATTRIBUTE_SYSTEM),
            directory("Junction", stat.FILE_ATTRIBUTE_REPARSE_POINT),
            directory("Offline", stat.FILE_ATTRIBUTE_OFFLINE),
            directory(".git"), directory("private"), directory("AppData"), directory("secrets"),
            directory(r"..\Strata"),
            Entry("Start-PolyStrata.cmd", flags=stat.FILE_ATTRIBUTE_HIDDEN),
        ]
        self.assertEqual(discovery.find_launchers_in_folder("PolyStrata", ROOT), discovery.FolderSearchResult((), "ok"))
        self.open_dir.assert_called_once_with(ROOT)
        self.validate.assert_not_called()

    def test_cancellation_discards_results_and_never_uses_registry(self):
        self.tree[ROOT] = [Entry("ollama app.exe"), Entry("notes.txt")]
        result = discovery.find_launchers_in_folder("Ollama", ROOT, cancel=lambda: self.validate.called)
        self.assertEqual(result, discovery.FolderSearchResult((), "cancelled"))
        self.assertEqual(self.validate.call_count, 1)
        self.registry.assert_not_called()

    def test_cancel_before_start_avoids_any_folder_access(self):
        self.assertEqual(discovery.find_launchers_in_folder("Strata", ROOT, cancel=lambda: True).status, "cancelled")
        self.open_dir.assert_not_called()
        self.safe.assert_not_called()

    def test_entry_budget_is_partial_keeps_prior_hits(self):
        self.tree[ROOT] = [Entry("ollama app.exe"), Entry("ignore.md"), directory("DoNotScan")]
        with patch.object(discovery, "_FOLDER_MAX_ENTRIES", 2):
            result = discovery.find_launchers_in_folder("Ollama", ROOT)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.paths, (ntpath.join(ROOT, "ollama app.exe"),))
        self.open_dir.assert_called_once_with(ROOT)

    def test_depth_and_directory_budgets_are_partial_without_following_children(self):
        first = ntpath.join(ROOT, "Next")
        self.tree = {ROOT: [directory("Next")], first: [directory("TooDeep")]}
        with patch.object(discovery, "_FOLDER_MAX_DEPTH", 1):
            self.assertEqual(discovery.find_launchers_in_folder("Strata", ROOT).status, "partial")
        self.assertEqual(self.open_dir.call_args_list, [call(ROOT), call(first)])

        self.open_dir.reset_mock()
        with patch.object(discovery, "_FOLDER_MAX_DIRECTORIES", 1):
            self.assertEqual(discovery.find_launchers_in_folder("Strata", ROOT).status, "partial")
        self.open_dir.assert_called_once_with(ROOT)

    def test_hit_budget_limits_the_number_of_results(self):
        self.tree[ROOT] = [Entry("start-one-strata.bat"), Entry("start-two-strata.bat")]
        with patch.object(discovery, "_FOLDER_MAX_RESULTS", 1):
            result = discovery.find_launchers_in_folder("Strata", ROOT)
        self.assertEqual(result, discovery.FolderSearchResult((ntpath.join(ROOT, "start-one-strata.bat"),), "partial"))
        self.assertEqual(self.validate.call_count, 1)

    def test_cooperative_deadline_stops_before_enumeration(self):
        self.tree[ROOT] = [Entry("ollama app.exe")]
        with patch.object(discovery.time, "monotonic", side_effect=[0, 0, 2]):
            result = discovery.find_launchers_in_folder("Ollama", ROOT)
        self.assertEqual(result, discovery.FolderSearchResult((), "partial"))
        self.open_dir.assert_not_called()

    def test_inaccessible_child_is_partial_and_inaccessible_selected_folder_is_invalid(self):
        unreadable = ntpath.join(ROOT, "Unreadable")
        self.tree = {ROOT: [Entry("ollama app.exe"), directory("Unreadable")], unreadable: PermissionError()}
        result = discovery.find_launchers_in_folder("Ollama", ROOT)
        self.assertEqual(result, discovery.FolderSearchResult((ntpath.join(ROOT, "ollama app.exe"),), "partial"))
        self.tree[ROOT] = PermissionError()
        self.assertEqual(discovery.find_launchers_in_folder("Ollama", ROOT).status, "invalid_folder")


class FolderPreflightTests(unittest.TestCase):
    def test_root_profiles_network_and_private_directories_do_not_reach_filesystem(self):
        denied = (
            "C:\\", "C:/", r"\\remote\share", r"\\?\C:\Fixture", r"C:\Windows\System32",
            r"C:\Users", r"C:\Users\Somebody", r"C:\Program Files", r"C:\Users\Them\AppData",
            r"C:\MovedProfile", r"C:\MovedSystem\Personal", r"C:\Fixture\.secret",
            r"C:\Fixture\private", r"C:\Fixture\..\Somewhere", "C:Fixture", "/Fixture", "C:\\Fixture\\\\",
        )
        with patch.object(discovery, "windows_launch_available", return_value=True), patch.object(
            discovery.os, "environ", {"USERPROFILE": r"C:\MovedProfile", "SystemRoot": r"C:\MovedSystem"}
        ), patch.object(discovery, "_drive_type") as drive, patch.object(discovery.os, "lstat") as lstat, patch.object(
            discovery.os, "scandir"
        ) as scan:
            for path in denied:
                with self.subTest(path=path):
                    self.assertEqual(discovery.find_launchers_in_folder("Ollama", path).status, "invalid_folder")
            drive.assert_not_called()
            lstat.assert_not_called()
            scan.assert_not_called()

    def test_specific_local_project_under_home_or_program_files_still_eligible(self):
        self.assertEqual(discovery._folder_path("C:/Users/Example/Documents/"), r"C:\Users\Example\Documents")
        self.assertEqual(discovery._folder_path(r"C:\Program Files\LM Studio"), r"C:\Program Files\LM Studio")

    def test_nonfixed_drive_rejected_before_metadata_and_enumeration(self):
        with patch.object(discovery, "windows_launch_available", return_value=True), patch.object(
            discovery, "_drive_type", return_value=0,
        ) as drive, patch.object(discovery.os, "lstat") as lstat, patch.object(discovery.os, "scandir") as scan:
            self.assertEqual(discovery.find_launchers_in_folder("PolyStrata", ROOT).status, "invalid_folder")
            drive.assert_called_once_with("C:\\")
            lstat.assert_not_called()
            scan.assert_not_called()

    def test_hidden_system_volume_root_does_not_reject_normal_subfolder(self):
        root_flags = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
        with patch.object(discovery, "windows_launch_available", return_value=True), patch.object(
            discovery, "_drive_type", return_value=3,
        ), patch.object(discovery.os, "lstat", side_effect=lambda path: metadata(
            stat.S_IFDIR, root_flags if path == "C:\\" else 0,
        )), patch.object(discovery.os, "scandir", return_value=Listing([])) as scan:
            self.assertEqual(discovery.find_launchers_in_folder("PolyStrata", ROOT).status, "ok")
            scan.assert_called_once_with(ROOT)

    def test_unsafe_volume_root_is_still_rejected_before_enumeration(self):
        for flags in (stat.FILE_ATTRIBUTE_REPARSE_POINT, stat.FILE_ATTRIBUTE_OFFLINE):
            with self.subTest(flags=flags), patch.object(
                discovery, "windows_launch_available", return_value=True,
            ), patch.object(discovery, "_drive_type", return_value=3), patch.object(
                discovery.os, "lstat", return_value=metadata(stat.S_IFDIR, flags),
            ) as lstat, patch.object(discovery.os, "scandir") as scan:
                self.assertEqual(discovery.find_launchers_in_folder("Strata", ROOT).status, "invalid_folder")
                lstat.assert_called_once_with("C:\\")
                scan.assert_not_called()

    def test_no_enumeration_or_lstat_beyond_a_reparse_ancestor(self):
        with patch.object(discovery, "windows_launch_available", return_value=True), patch.object(
            discovery, "_drive_type", return_value=3,
        ), patch.object(discovery.os, "lstat", side_effect=[
            metadata(stat.S_IFDIR), metadata(stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT),
        ]) as lstat, patch.object(discovery.os, "scandir") as scan:
            self.assertEqual(discovery.find_launchers_in_folder("Strata", ROOT).status, "invalid_folder")
            self.assertEqual(lstat.call_args_list, [call("C:\\"), call(r"C:\Fixture")])
            scan.assert_not_called()


if __name__ == "__main__":
    unittest.main()
