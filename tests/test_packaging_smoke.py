"""Install a local wheel and verify both CLI entry points without network access.

Opt in with LOCAL_AI_DOCTOR_PACKAGING_SMOKE=1. The host needs pip, setuptools
and wheel already installed, plus a working stdlib venv with bundled ensurepip.
Normal offline unit tests do not depend on these packaging tools.
"""

from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from local_ai_doctor import __version__


ROOT = Path(__file__).resolve().parents[1]
PIP = ("-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check")


@unittest.skipUnless(
    os.environ.get("LOCAL_AI_DOCTOR_PACKAGING_SMOKE") == "1",
    "opt in to the offline wheel install smoke test",
)
class PackagingSmokeTest(unittest.TestCase):
    def run_child(self, *args, cwd):
        env = dict(os.environ, PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1")
        completed = subprocess.run(
            args, cwd=cwd, env=env, capture_output=True, text=True, timeout=90
        )
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        return completed.stdout

    def test_installed_console_and_module_use_the_same_offline_demo(self):
        with tempfile.TemporaryDirectory(prefix="doctor-packaging-") as directory:
            scratch = Path(directory)
            source = scratch / "source"
            source.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(ROOT / filename, source / filename)
            shutil.copytree(
                ROOT / "local_ai_doctor", source / "local_ai_doctor",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            wheelhouse = scratch / "wheels"
            wheelhouse.mkdir()
            self.run_child(
                sys.executable, *PIP, "wheel",
                "--no-deps", "--no-build-isolation", "--no-index",
                "--wheel-dir", str(wheelhouse), str(source), cwd=scratch,
            )
            wheels = list(wheelhouse.glob("*.whl"))
            self.assertEqual(len(wheels), 1)
            wheel = wheels[0]
            with ZipFile(wheel) as contents:
                names = contents.namelist()
                metadata_name = next(name for name in names if name.endswith(".dist-info/METADATA"))
                metadata = BytesParser(policy=policy.default).parsebytes(contents.read(metadata_name))
                self.assertEqual(metadata["Name"], "local-ai-doctor")
                self.assertEqual(metadata["Version"], __version__)
                self.assertEqual(metadata["License-Expression"], "MIT")
                self.assertEqual(metadata["Requires-Python"], ">=3.9")
                self.assertEqual(metadata.get_all("Requires-Dist", []), [])
                self.assertIn("local_ai_doctor/__main__.py", names)
                self.assertIn("local_ai_doctor/gui.py", names)
                self.assertIn("local_ai_doctor/launcher.py", names)
                self.assertIn("local_ai_doctor/launcher_discovery.py", names)
                self.assertIn("local_ai_doctor/launcher_favorites.py", names)
                self.assertIn("local_ai_doctor/cli_text.py", names)
                self.assertIn("local_ai_doctor/gui_language.py", names)
                self.assertIn("local_ai_doctor/presets.py", names)
                self.assertTrue(all(name.startswith(("local_ai_doctor/", "local_ai_doctor-"))
                                    for name in names), names)

            environment = scratch / "venv"
            self.run_child(sys.executable, "-I", "-B", "-m", "venv", str(environment), cwd=scratch)
            if os.name == "nt":
                python = environment / "Scripts" / "python.exe"
                entry = environment / "Scripts" / "local-ai-doctor.exe"
            else:
                python = environment / "bin" / "python"
                entry = environment / "bin" / "local-ai-doctor"
            self.run_child(
                str(python), *PIP, "install", "--no-index", "--no-deps", str(wheel), cwd=scratch,
            )
            installed = json.loads(self.run_child(str(entry), "demo", "--json", cwd=scratch))
            module = json.loads(
                self.run_child(str(python), "-I", "-B", "-m", "local_ai_doctor",
                               "demo", "--json", cwd=scratch)
            )
            cli_version = self.run_child(str(entry), "--version", cwd=scratch).strip()
            gui_version = self.run_child(str(python), "-I", "-B", "-m", "local_ai_doctor.gui",
                                         "--version", cwd=scratch).strip()
            self.assertEqual(cli_version, "Local AI Doctor " + __version__)
            self.assertEqual(gui_version, cli_version)
            self.assertEqual(installed, module)
            self.assertEqual(installed["mode"], "demo")
            self.assertIs(installed["network_used"], False)
