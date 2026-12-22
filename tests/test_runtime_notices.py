"""Regression checks for the exact portable third-party notice set."""
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BUILDER_PATH = Path(__file__).resolve().parents[1] / "tools" / "build_windows.py"
spec = importlib.util.spec_from_file_location("doctor_notice_builder", BUILDER_PATH)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class TestRuntimeNotices(unittest.TestCase):
    def test_exact_allowlist_is_copied(self):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work)
            builder.copy_runtime_notices(target)
            self.assertEqual((target / "THIRD_PARTY_NOTICES.md").read_bytes(),
                             (builder.ROOT / "THIRD_PARTY_NOTICES.md").read_bytes())
            self.assertEqual({p.name for p in (target / "third_party").iterdir()},
                             set(builder.RUNTIME_NOTICE_HASHES))
            for filename in builder.RUNTIME_NOTICE_HASHES:
                self.assertEqual((target / "third_party" / filename).read_bytes(),
                                 (builder.ROOT / "third_party" / filename).read_bytes())

    def test_missing_and_modified_notices_fail_before_copy(self):
        for action in ("missing", "modified"):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as work:
                source = Path(work) / "source"
                target = Path(work) / "bundle"
                source.mkdir()
                target.mkdir()
                shutil.copytree(builder.ROOT / "third_party", source / "third_party")
                shutil.copyfile(builder.ROOT / "THIRD_PARTY_NOTICES.md", source / "THIRD_PARTY_NOTICES.md")
                notice = source / "third_party" / "libmpdec-4.0.0-COPYRIGHT.txt"
                if action == "missing":
                    notice.unlink()
                else:
                    notice.write_bytes(b"wrong license fixture")
                with mock.patch.object(builder, "ROOT", source):
                    with self.assertRaisesRegex(ValueError, "runtime notice"):
                        builder.copy_runtime_notices(target)
                self.assertEqual(list(target.iterdir()), [])
