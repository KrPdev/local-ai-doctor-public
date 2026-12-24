"""Regression checks for the exact portable third-party notice set."""
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BUILDER_PATH = Path(__file__).resolve().parents[1] / "tools" / "build_windows.py"
spec = importlib.util.spec_from_file_location("doctor_notice_builder", BUILDER_PATH)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class TestExcludedModules(unittest.TestCase):
    def test_every_module_works_without_the_excluded_ones(self):
        code = """
import sys
sys.path.insert(0, sys.argv[1])
for name in sys.argv[2:]:
    sys.modules[name] = None
import hashlib, importlib, pkgutil, local_ai_doctor
for module in pkgutil.iter_modules(local_ai_doctor.__path__):
    importlib.import_module("local_ai_doctor." + module.name)
assert hashlib.sha256(b"abc").hexdigest().startswith("ba7816bf8f01cfea")
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(builder.ROOT),
                                 *builder.EXCLUDED_MODULES], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_their_binaries_are_not_reviewed_as_retained(self):
        retained = builder.load_system_runtime_manifest()["retain"]
        for name in ("_ssl.pyd", "_hashlib.pyd", "_lzma.pyd", "_bz2.pyd", "_decimal.pyd",
                     "libcrypto-3.dll", "libssl-3.dll"):
            self.assertNotIn("_internal/" + name, retained)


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
                notice = source / "third_party" / "Tcl-8.6.15-license.terms"
                if action == "missing":
                    notice.unlink()
                else:
                    notice.write_bytes(b"wrong license fixture")
                with mock.patch.object(builder, "ROOT", source):
                    with self.assertRaisesRegex(ValueError, "runtime notice"):
                        builder.copy_runtime_notices(target)
                self.assertEqual(list(target.iterdir()), [])
