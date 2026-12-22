"""Private language settings on a temporary filesystem, never the real profile."""

import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from local_ai_doctor import gui_language as language


class GuiLanguageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.pref = self.folder / "gui-language.txt"
        patcher = patch.object(language._store, "_store_folder", return_value=self.folder)
        self.store = patcher.start()
        self.addCleanup(patcher.stop)

    def test_saves_only_the_explicit_language_and_keeps_favorites_separate(self):
        sibling = self.folder / "launcher-polystrata.json"
        sibling.write_bytes(b"fixture")
        self.assertEqual(language.load_gui_language(), "en")
        self.assertFalse(self.pref.exists())
        self.assertIsNone(language.save_gui_language("fr"))
        self.assertEqual(self.pref.read_bytes(), b"fr")
        self.assertEqual(language.load_gui_language(), "fr")
        language.save_gui_language("en")
        self.assertEqual(self.pref.read_bytes(), b"en")
        self.assertEqual(language.load_gui_language(), "en")
        self.assertEqual(sibling.read_bytes(), b"fixture")

    def test_invalid_languages_do_not_access_any_location(self):
        for value in (None, True, "", "FR", "fr\n", "../en", ["fr"]):
            self.assertIsNone(language.save_gui_language(value))
        self.store.assert_not_called()
        self.assertFalse(self.pref.exists())

    def test_bad_size_is_not_opened_and_unknown_pair_returns_default(self):
        for value in (b"", b"f", b"fr\n", b"a"*4096):
            with self.subTest(length=len(value)):
                self.pref.write_bytes(value)
                with patch.object(language._store, "_store_fd", side_effect=AssertionError("Unexpected open")):
                    self.assertEqual(language.load_gui_language(), "en")
        self.pref.write_bytes(b"zz")
        self.assertEqual(language.load_gui_language(), "en")

    def test_links_and_cloud_attributes_are_rejected_without_using_file_content(self):
        path_type = type(self.pref)
        saved_lstat = path_type.lstat
        for mode, flags, links in (
            (stat.S_IFLNK, 0, 1),
            (stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT, 1),
            (stat.S_IFREG, stat.FILE_ATTRIBUTE_OFFLINE, 1),
            (stat.S_IFREG, 0, 2),
        ):
            with self.subTest(mode=mode, flags=flags, links=links):
                def only_preference(path, *args, **kwargs):
                    if Path(path) == self.pref:
                        return SimpleNamespace(st_mode=mode, st_file_attributes=flags, st_nlink=links)
                    return saved_lstat(path, *args, **kwargs)

                with patch.object(path_type, "lstat", new=only_preference), patch.object(
                    language._store, "_store_fd", side_effect=AssertionError("Unsafe open"),
                ), patch.object(os, "replace", side_effect=AssertionError("Unsafe replace")):
                    self.assertEqual(language.load_gui_language(), "en")
                    self.assertIsNone(language.save_gui_language("fr"))
                self.assertFalse(self.pref.exists())

    def test_temp_file_identity_must_match_without_requiring_pre_close_mtime(self):
        real_fstat = os.fstat

        def written_metadata(fd):
            result = real_fstat(fd)
            return SimpleNamespace(st_dev=result.st_dev, st_ino=result.st_ino, st_mtime_ns=0)

        with patch.object(os, "fstat", side_effect=written_metadata):
            language.save_gui_language("fr")
        self.assertEqual(self.pref.read_bytes(), b"fr")

        def different_inode(fd):
            result = real_fstat(fd)
            return SimpleNamespace(st_dev=result.st_dev, st_ino=result.st_ino + 1)

        with patch.object(os, "fstat", side_effect=different_inode), patch.object(
            os, "replace", side_effect=AssertionError("Unverified file"),
        ):
            language.save_gui_language("en")
        self.assertEqual(self.pref.read_bytes(), b"fr")
        self.assertEqual(list(self.folder.iterdir()), [self.pref])

    def test_unsafe_store_and_atomic_replace_failure_are_best_effort(self):
        self.store.side_effect = language._store.FavoriteError("store_error")
        self.assertEqual(language.load_gui_language(), "en")
        self.assertIsNone(language.save_gui_language("fr"))
        self.assertFalse(self.pref.exists())
        self.store.side_effect = None
        self.pref.write_bytes(b"en")
        with patch.object(os, "replace", side_effect=OSError("internal path")) as replace:
            self.assertIsNone(language.save_gui_language("fr"))
        replace.assert_called_once()
        self.assertEqual(list(self.folder.iterdir()), [self.pref])
        self.assertEqual(self.pref.read_bytes(), b"en")


if __name__ == "__main__":
    unittest.main()
