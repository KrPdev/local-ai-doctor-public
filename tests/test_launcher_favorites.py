"""Portable, private preference tests: no Windows startup, platform folders or launcher IO."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from local_ai_doctor import launcher_favorites as favorites


ONE = r"C:\Synthetic folder\Private One.exe"
TWO = r"D:\Other folder\Private Two.bat"
IDENTITY = (1, 2, 300, 4000, 5000, 6000)


class FavoriteStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.stores = self.directory / "LocalAIDoctor"

        def store_folder(*, create):
            if create:
                self.stores.mkdir(exist_ok=True)
            return self.stores if self.stores.exists() else None

        def inspect_launcher(path):
            return favorites.launcher._lexical_path(path), IDENTITY

        folder = patch.object(favorites, "_store_folder", side_effect=store_folder)
        candidate = patch.object(favorites, "_inspect_launcher", side_effect=inspect_launcher)
        self.folder = folder.start()
        self.inspect = candidate.start()
        self.addCleanup(folder.stop)
        self.addCleanup(candidate.stop)

    def test_absence_does_not_create_any_file_or_inspect_a_launcher(self):
        self.assertIsNone(favorites.get_favorite("PolyStrata"))
        self.assertFalse(favorites.remove_favorite("PolyStrata"))
        self.assertFalse(self.stores.exists())
        self.inspect.assert_not_called()

    def test_slots_are_per_engine_even_if_their_api_ports_match(self):
        a = favorites.set_favorite("PolyStrata", ONE)
        b = favorites.set_favorite("Strata", TWO)
        self.assertEqual(favorites.get_favorite("PolyStrata"), a)
        self.assertEqual(favorites.get_favorite("Strata"), b)
        self.assertEqual(a.path, ONE)
        self.assertEqual(b.path, TWO)
        self.assertTrue(favorites.remove_favorite("PolyStrata"))
        self.assertIsNone(favorites.get_favorite("PolyStrata"))
        self.assertEqual(favorites.get_favorite("Strata"), b)
        self.assertNotIn(a.path, repr(a))

    def test_forget_never_validates_or_changes_the_launcher(self):
        favorites.set_favorite("Ollama", ONE)
        self.inspect.reset_mock()
        self.assertTrue(favorites.remove_favorite("Ollama"))
        self.inspect.assert_not_called()

    def test_reconfirm_requires_same_record_and_current_file(self):
        a = favorites.set_favorite("LM Studio", ONE)
        self.assertEqual(favorites.validate_favorite(a), ONE)
        preferences = favorites.set_favorite("LM Studio", TWO)
        with self.assertRaisesRegex(favorites.FavoriteError, "^stale$"):
            favorites.validate_favorite(a)
        self.inspect.side_effect = lambda path: (path, (*IDENTITY[:-1], IDENTITY[-1] + 1))
        with self.assertRaisesRegex(favorites.FavoriteError, "^stale$"):
            favorites.validate_favorite(preferences)
        with self.assertRaisesRegex(favorites.FavoriteError, "^stale$"):
            favorites.get_favorite("LM Studio")

    def test_stale_file_remains_forgotten_only_by_explicit_removal(self):
        favorites.set_favorite("Ollama", ONE)
        self.inspect.side_effect = favorites.FavoriteError("invalid")
        with self.assertRaisesRegex(favorites.FavoriteError, "^stale$"):
            favorites.get_favorite("Ollama")
        self.assertEqual(len(tuple(self.stores.iterdir())), 1)
        self.assertTrue(favorites.remove_favorite("Ollama"))

    def test_strict_bounded_schema_rejects_bad_record_before_using_its_path(self):
        favorites.set_favorite("Ollama", ONE)
        marker = self.stores / "launcher-ollama.json"
        bad = (
            b"x" * (favorites._LIMIT + 1),
            b'{"version":1,"version":1,"path":"x","identity":[1,2,3,4,5,6]}',
            b'{"version":true,"path":"x","identity":[1,2,3,4,5,6]}',
            b"[" * 1500,
            json.dumps({"version": 1, "path": r"\\remote\share\secret.exe", "identity": IDENTITY}).encode(),
            json.dumps({"version": 1, "path": ONE, "identity": (*IDENTITY[:-1], True)}).encode(),
        )
        self.inspect.reset_mock()
        for value in bad:
            with self.subTest(length=len(value)):
                marker.write_bytes(value)
                with self.assertRaisesRegex(favorites.FavoriteError, "^invalid$"):
                    favorites.get_favorite("Ollama")
        self.inspect.assert_not_called()

    def test_atomic_save_error_preserves_old_favorite_and_cleans_temp_file(self):
        old = favorites.set_favorite("Ollama", ONE)
        with patch.object(favorites.os, "replace", side_effect=OSError("private path")):
            with self.assertRaisesRegex(favorites.FavoriteError, "^store_error$"):
                favorites.set_favorite("Ollama", TWO)
        self.assertEqual(favorites.get_favorite("Ollama"), old)
        self.assertEqual([path.name for path in self.stores.iterdir()], ["launcher-ollama.json"])

    def test_windows_creation_change_time_split_keeps_file_id_and_reparse_checks(self):
        token = favorites.set_favorite("LM Studio", ONE)
        marker = self.stores / "launcher-lm-studio.json"
        stat_by_name = marker.lstat()
        values = {name: getattr(stat_by_name, name) for name in (
            "st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns", "st_nlink",
        )}
        by_handle = SimpleNamespace(**values | {"st_ctime_ns": values["st_ctime_ns"] + 1})
        with patch.object(favorites, "_PLATFORM", "win32"), \
             patch.object(favorites, "_store_fd", side_effect=lambda path: os.open(path, os.O_RDONLY)), \
             patch.object(favorites.os, "fstat", return_value=by_handle):
            self.assertEqual(favorites.get_favorite("LM Studio"), token)
            # Same size and timestamps are not enough, nor is the same inode
            # on a different volume or on a reparse point.
            for field, value in (("st_ino", values["st_ino"] + 1), ("st_dev", values["st_dev"] + 1),
                                 ("st_nlink", 2), ("st_file_attributes", favorites.launcher._UNSAFE_ATTRIBUTES)):
                with self.subTest(field=field), patch.object(by_handle, field, value, create=True):
                    with self.assertRaisesRegex(favorites.FavoriteError, "^store_error$"):
                        favorites.get_favorite("LM Studio")

    def test_untrusted_slot_name_does_no_storage_or_path_io(self):
        for function in (favorites.get_favorite, favorites.remove_favorite):
            with self.assertRaisesRegex(favorites.FavoriteError, "^invalid_engine$"):
                function("../Ollama")
        with self.assertRaisesRegex(favorites.FavoriteError, "^invalid_engine$"):
            favorites.set_favorite("../Ollama", ONE)
        self.folder.assert_not_called()
        self.inspect.assert_not_called()

    def test_store_rejects_linked_config_without_reading_or_overwriting_it(self):
        self.stores.mkdir()
        source = self.directory / "out-of-store.json"
        original = b"private original"
        source.write_bytes(original)
        marker = self.stores / "launcher-ollama.json"
        try:
            os.link(source, marker)
        except (OSError, NotImplementedError):
            self.skipTest("hard links unavailable in test filesystem")
        for action in (lambda: favorites.get_favorite("Ollama"),
                       lambda: favorites.set_favorite("Ollama", ONE),
                       lambda: favorites.remove_favorite("Ollama")):
            with self.assertRaisesRegex(favorites.FavoriteError, "^store_error$"):
                action()
        self.assertEqual(source.read_bytes(), original)


class FavoriteIdentityTests(unittest.TestCase):
    def test_identity_checks_windows_metadata_without_reading_file_contents(self):
        info = SimpleNamespace(st_mode=0o100600, st_dev=1, st_ino=2, st_size=300,
                               st_mtime_ns=4000, st_ctime_ns=5000, st_file_attributes=0)
        with patch.object(favorites.launcher, "validate_launcher_path", return_value=ONE), \
             patch.object(favorites.os, "lstat", return_value=info), \
             patch.object(favorites, "_registered_change_time", return_value=6000) as metadata, \
             patch("builtins.open", side_effect=AssertionError("launcher content read")):
            self.assertEqual(favorites._inspect_launcher(ONE), (ONE, IDENTITY))
            metadata.assert_called_once_with(ONE)

    def test_identity_refuses_replaced_or_reparse_files(self):
        info = SimpleNamespace(st_mode=0o100600, st_dev=1, st_ino=2, st_size=300,
                               st_mtime_ns=4000, st_ctime_ns=5000, st_file_attributes=0)
        after = SimpleNamespace(**vars(info))
        after.st_ino += 1
        with patch.object(favorites.launcher, "validate_launcher_path", return_value=ONE), \
             patch.object(favorites.os, "lstat", side_effect=[info, after]), \
             patch.object(favorites, "_registered_change_time", return_value=6000):
            with self.assertRaisesRegex(favorites.FavoriteError, "^invalid$"):
                favorites._inspect_launcher(ONE)
        info.st_file_attributes = favorites.launcher._UNSAFE_ATTRIBUTES
        with patch.object(favorites.launcher, "validate_launcher_path", return_value=ONE), \
             patch.object(favorites.os, "lstat", return_value=info), \
             patch.object(favorites, "_registered_change_time") as metadata:
            with self.assertRaisesRegex(favorites.FavoriteError, "^invalid$"):
                favorites._inspect_launcher(ONE)
            metadata.assert_not_called()

    def test_no_known_folder_lookup_off_windows(self):
        with patch.object(favorites.launcher, "windows_launch_available", return_value=False), \
             patch.object(favorites, "_windows_local_appdata") as known:
            with self.assertRaisesRegex(favorites.FavoriteError, "^unavailable$"):
                favorites.get_favorite("Ollama")
            known.assert_not_called()
