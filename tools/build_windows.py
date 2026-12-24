"""Build the portable Windows x64 bundle from a clean private source checkout."""

import argparse
import ast
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
APP = "LocalAIDoctor"
RUNTIME_NOTICE_HASHES = {
    "Tcl-8.6.15-license.terms": "c0a69a2bfd757361ec7e6143973b103c90409316b49e9c88db26ad6388e79f16",
    "zlib-1.3.1-LICENSE.txt": "845efc77857d485d91fb3e0b884aaa929368c717ae8186b66fe1ed2495753243",
    "PyInstaller-6.22.3-COPYING.txt": "0598064c7d2718e38d7914a7d08343b2fa008e3bea9ebba2aa7a6ffa5900dd64",
}
LOCK = TOOLS / "requirements-windows-build.txt"
# Doctor speaks plain HTTP to loopback and hashes with the built-in _sha2 module.
# Leaving these optional modules out also leaves out OpenSSL, liblzma and libmpdec.
EXCLUDED_MODULES = ("ssl", "_ssl", "_hashlib", "lzma", "_lzma", "bz2", "_bz2",
                    "decimal", "_decimal", "_pydecimal")
# One fixed date (2026-01-01 UTC) for the executable and ZIP entries, so that the
# same sources and tools give the same bytes.
BUILD_EPOCH = 1767225600


def package_version():
    tree = ast.parse((ROOT / "local_ai_doctor" / "__init__.py").read_text(encoding="utf-8"))
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in statement.targets
        ):
            version = ast.literal_eval(statement.value)
            if isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:(a|b|rc)[0-9]+)?", version):
                return version
    raise ValueError("Invalid Local AI Doctor package version.")


def windows_version_resource(version):
    major, minor, patch = (int(part) for part in re.match(r"[0-9]+\.[0-9]+\.[0-9]+", version)[0].split("."))
    if max(major, minor, patch) > 65535:
        raise ValueError("Version components must fit a Windows version resource.")
    version_tuple = (major, minor, patch, 0)
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={version_tuple!r}, prodvers={version_tuple!r}, mask=0x3f,
                   flags=0x0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904b0', [
    StringStruct('FileDescription', 'Local AI Doctor'),
    StringStruct('FileVersion', {version!r}),
    StringStruct('InternalName', 'LocalAIDoctor'),
    StringStruct('OriginalFilename', 'LocalAIDoctor.exe'),
    StringStruct('ProductName', 'Local AI Doctor'),
    StringStruct('ProductVersion', {version!r}),
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
"""


def require_windows_build_host():
    if (
        sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64")
        or struct.calcsize("P") != 8 or sys.implementation.name != "cpython"
        or sys.version_info[:3] != (3, 13, 4)
    ):
        raise RuntimeError("The reviewed portable runtime is Windows x64 CPython 3.13.4. Use it or update the runtime notice inventory before building.")
    try:
        import tkinter
        import zlib
        from tkinter import filedialog, ttk  # noqa: F401
        versions = (tkinter.Tcl().eval("info patchlevel"), zlib.ZLIB_RUNTIME_VERSION)
    except Exception as error:
        raise RuntimeError("Use the official reviewed CPython 3.13.4 x64 installer with its bundled runtime libraries.") from error
    if versions != ("8.6.15", "1.3.1"):
        raise RuntimeError("The bundled runtime differs from the reviewed notices. Review the dependency versions first.")
    license_path = Path(sys.base_prefix) / "LICENSE.txt"
    if not license_path.is_file():
        raise RuntimeError("Cannot find LICENSE.txt beside the base Python installation. Use a standard Windows CPython.")
    return license_path


def verify_windows_gui_pe(path):
    # PE/COFF Machine AMD64, PE32+ optional header, Windows GUI subsystem.
    with path.open("rb") as stream:
        dos = stream.read(64)
        if len(dos) != 64 or dos[:2] != b"MZ":
            raise ValueError("The bundle does not contain a Windows executable.")
        stream.seek(struct.unpack_from("<I", dos, 60)[0])
        pe = stream.read(94)
    if (
        len(pe) != 94 or pe[:4] != b"PE\0\0" or struct.unpack_from("<H", pe, 4)[0] != 0x8664
        or struct.unpack_from("<H", pe, 24)[0] != 0x20B or struct.unpack_from("<H", pe, 92)[0] != 2
    ):
        raise ValueError("Expected an x64 Windows windowed executable (not a console app).")


def build_env(stage):
    # Ignore ambient pip, PyInstaller cache, virtualenv and foreign Python/Tk setup.
    excluded = {"TCL_LIBRARY", "TK_LIBRARY", "VIRTUAL_ENV", "PYINSTALLER_CONFIG_DIR"}
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in excluded and not k.upper().startswith(("PIP_", "PYTHON"))}
    env["PIP_CONFIG_FILE"] = os.devnull
    env["PYINSTALLER_CONFIG_DIR"] = str(stage / "pyinstaller-cache")
    env["PYTHONHASHSEED"] = "0"
    env["SOURCE_DATE_EPOCH"] = str(BUILD_EPOCH)
    return env


def run(command, stage, *, timeout=600, bundled_only=False):
    env = build_env(stage)
    if bundled_only:
        # Do not let an external Python/Tcl executable on PATH mask a bad bundle.
        windows = Path(env.get("SystemRoot", r"C:\Windows"))
        env["PATH"] = os.pathsep.join(map(str, (windows / "System32", windows)))
    subprocess.run([os.fspath(arg) for arg in command], cwd=stage, env=env,
                   check=True, timeout=timeout)



@dataclass(frozen=True)
class SigningOptions:
    """An explicit Windows SDK tool and an existing current-user certificate."""

    signtool: Path
    thumbprint: str
    timestamp_url: str

    def __post_init__(self):
        if (
            not self.signtool.is_absolute() or self.signtool.name.lower() != "signtool.exe"
            or self.signtool.is_symlink() or not self.signtool.is_file()
        ):
            raise ValueError("Choose an absolute path to the Microsoft Windows SDK SignTool executable.")
        if re.fullmatch(r"[0-9a-fA-F]{40}", self.thumbprint) is None:
            raise ValueError("Provide the existing certificate's 40-hex thumbprint.")
        url = urlsplit(self.timestamp_url)
        if (
            not self.timestamp_url.startswith("https://")
            or url.username is not None or url.password is not None or url.query or url.fragment
            or url.port not in (443, None) or url.hostname is None
            or re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z][A-Za-z0-9-]*", url.hostname) is None
            or any(not 33 <= ord(c) <= 126 or c in "\\?#" for c in self.timestamp_url)
        ):
            raise ValueError("Provide the timestamp authority's HTTPS RFC 3161 URL, without credentials or URL parameters.")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_embedded_signature(path):
    """Check that the PE has a bounded Authenticode table; SignTool validates the signature."""
    verify_windows_gui_pe(path)
    with path.open("rb") as stream:
        dos = stream.read(64)
        pe_offset = struct.unpack_from("<I", dos, 60)[0]
        stream.seek(pe_offset)
        pe = stream.read(24)
        opt_size = struct.unpack_from("<H", pe, 20)[0]
        optional = stream.read(opt_size)
        if len(optional) < 152 or struct.unpack_from("<I", optional, 108)[0] < 5:
            raise ValueError("The signed executable has no embedded Authenticode table.")
        offset, size = struct.unpack_from("<II", optional, 144)
        if offset < pe_offset + 24 + opt_size or offset % 8 or size < 8 or offset + size > path.stat().st_size:
            raise ValueError("The signed executable has no valid embedded Authenticode table.")
        stream.seek(offset)
        length, revision, kind = struct.unpack("<IHH", stream.read(8))
        if not (8 < length <= size and revision == 0x0200 and kind == 2):
            raise ValueError("The signed executable has no valid embedded Authenticode signature.")


def verify_signature(exe, signing, stage):
    # /pa is Authenticode policy; /tw warns on missing timestamp; even warnings fail.
    run([signing.signtool, "verify", "/pa", "/all", "/tw", exe], stage, timeout=120)
    require_embedded_signature(exe)


def sign_application(exe, signing, stage):
    if exe.name != APP + ".exe" or exe.is_symlink() or not exe.is_file():
        raise ValueError("Only the newly built LocalAIDoctor.exe can be signed.")
    original_hash = sha256_file(exe)
    # /sha1 selects the certificate by thumbprint; both actual digests are SHA-256.
    # No automatic certificate selection, machine store, certificate files or secrets.
    run([signing.signtool, "sign", "/s", "My", "/sha1", signing.thumbprint.upper(),
         "/fd", "SHA256", "/tr", signing.timestamp_url, "/td", "SHA256", exe],
        stage, timeout=120)
    if sha256_file(exe) == original_hash:
        raise ValueError("SignTool did not change the executable.")
    verify_signature(exe, signing, stage)


def publish_archive(staged_zip, output, digest):
    # Verify a complete copy before promoting it within its own filesystem. On
    # Windows rename will also fail, not overwrite, if output appears meanwhile.
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".doctor-copy-", dir=output.parent) as temp:
        candidate = Path(temp) / output.name
        shutil.copyfile(staged_zip, candidate)
        if sha256_file(candidate) != digest:
            raise ValueError("The final ZIP copy failed verification.")
        if output.exists():
            raise FileExistsError(f"Will not overwrite {output.name}.")
        candidate.rename(output)


def copy_runtime_notices(bundle):
    notices = []
    for name, digest in RUNTIME_NOTICE_HASHES.items():
        path = ROOT / "third_party" / name
        if path.is_symlink() or not path.is_file() or sha256_file(path) != digest:
            raise ValueError(f"Missing or modified runtime notice: {name}")
        notices.append((path, bundle / "third_party" / name))
    index = ROOT / "THIRD_PARTY_NOTICES.md"
    if index.is_symlink() or not index.is_file():
        raise ValueError("The runtime notice index is missing.")
    (bundle / "third_party").mkdir()
    for source, target in notices:
        shutil.copyfile(source, target)
    shutil.copyfile(index, bundle / index.name)



def load_system_runtime_manifest():
    manifest = json.loads((TOOLS / "windows_system_runtime_manifest.json").read_text(encoding="utf-8"))
    seen = set()
    for key in ("remove", "retain"):
        if not isinstance(manifest.get(key), dict) or not manifest[key]:
            raise ValueError("Invalid reviewed Windows binary manifest.")
        for path, digest in manifest[key].items():
            if (not re.fullmatch(r"_internal/[A-Za-z0-9._-]+\.(dll|pyd)", path, re.IGNORECASE)
                    or path.casefold() in seen or not isinstance(digest, str)
                    or re.fullmatch(r"[a-f0-9]{64}", digest) is None):
                raise ValueError("Invalid binary path or hash in the reviewed Windows manifest.")
            seen.add(path.casefold())
    return manifest


def _require_amd64_pe(path):
    with path.open("rb") as stream:
        dos = stream.read(64)
        if len(dos) != 64 or dos[:2] != b"MZ":
            raise ValueError("An audited Windows binary is not a PE file.")
        end = struct.unpack_from("<I", dos, 60)[0]
        if end < 64 or end > 1024 * 1024:
            raise ValueError("An audited Windows binary has an invalid PE header.")
        stream.seek(end)
        header = stream.read(26)
    if (len(header) != 26 or header[:4] != b"PE\0\0"
            or struct.unpack_from("<H", header, 4)[0] != 0x8664
            or struct.unpack_from("<H", header, 24)[0] != 0x20B):
        raise ValueError("An audited Windows binary is not an x64 PE file.")


def _windows_tree_is_ordinary(path):
    metadata = path.lstat()
    return not (path.is_symlink() or getattr(metadata, "st_file_attributes", 0) & 0x400)


def audit_system_runtime_bundle(bundle, *, strip=False):
    """Only permit the reviewed native payload; remove known local runtime copies in staging."""
    manifest = load_system_runtime_manifest()
    removed = {key.casefold(): digest for key, digest in manifest["remove"].items()}
    keep = {key.casefold(): digest for key, digest in manifest["retain"].items()}
    remove_after_audit = []
    retained = set()
    seen = set()
    app = (APP + ".exe").casefold()
    if not bundle.is_dir() or not _windows_tree_is_ordinary(bundle):
        raise ValueError("The audited bundle directory is missing or redirected.")

    pending = sorted(bundle.iterdir(), reverse=True)
    while pending:
        path = pending.pop()
        relative = path.relative_to(bundle).as_posix()
        key = relative.casefold()
        if key in seen or not _windows_tree_is_ordinary(path):
            raise ValueError(f"Unexpected duplicate or redirected bundle entry: {relative}")
        seen.add(key)
        if path.is_dir():
            # Check its metadata before entering it; do not enumerate a junction.
            pending.extend(sorted(path.iterdir(), reverse=True))
            continue
        if not path.is_file():
            raise ValueError(f"Unexpected non-file bundle entry: {relative}")
        with path.open("rb") as stream:
            magic = stream.read(4)
        ext = path.suffix.casefold()
        if (ext in {".msi", ".msp", ".msu", ".cab", ".com", ".scr"} or magic == b"MSCF"
                or magic == b"\xd0\xcf\x11\xe0"):
            raise ValueError(f"An installer or unapproved container was collected: {relative}")
        if ext == ".zip" or magic == b"PK\x03\x04":
            if key != "_internal/base_library.zip":
                raise ValueError(f"Unexpected embedded archive: {relative}")
            with ZipFile(path) as base:
                for entry in base.infolist():
                    with base.open(entry) as compiled:
                        if (not entry.filename.endswith(".pyc")
                                or compiled.read(4) != importlib.util.MAGIC_NUMBER):
                            raise ValueError("The Python library archive contains unexpected content.")
            continue
        if key == app:
            verify_windows_gui_pe(path)
            continue
        if ext not in {".dll", ".pyd", ".exe", ".ocx", ".sys", ".cpl", ".drv", ".mui"} and magic[:2] != b"MZ":
            continue
        _require_amd64_pe(path)
        if key in removed:
            if not strip:
                raise ValueError(f"An app-local Microsoft runtime copy survived packaging: {relative}")
            if sha256_file(path) != removed[key]:
                raise ValueError(f"Unreviewed app-local Microsoft runtime bytes: {relative}")
            remove_after_audit.append((path, removed[key]))
        elif key in keep:
            if sha256_file(path) != keep[key]:
                raise ValueError(f"Unreviewed retained Windows binary bytes: {relative}")
            retained.add(key)
        else:
            raise ValueError(f"An unknown PE binary was collected: {relative}")

    if app not in seen or retained != set(keep):
        raise ValueError("The reviewed application and runtime inventory is incomplete.")
    # No staging file is unlinked until the entire inventory has passed.
    for path, expected in remove_after_audit:
        if not _windows_tree_is_ordinary(path) or sha256_file(path) != expected:
            raise ValueError("A staging runtime file changed during review.")
        path.unlink()
    return len(remove_after_audit)


def write_portable_guides(bundle, version, signed=False, system_win_runtime=False):
    """Put the English quick start first and keep a separate French copy."""
    en_status = ("The application executable has a verified timestamped Authenticode signature."
                 if signed else "This is an unsigned prerelease.")
    fr_status = ("La signature Authenticode horodat\u00e9e de l'ex\u00e9cutable a \u00e9t\u00e9 v\u00e9rifi\u00e9e."
                 if signed else "Cette pr\u00e9version n'est pas sign\u00e9e.")
    en_requirements = ("Windows 10 or 11 x64 with the system Universal CRT and Microsoft Visual C++ v14 x64 runtime.\n"
                       "If the runtime is missing, see WINDOWS_RUNTIME.md before trying to open Doctor.\n"
                       "This ZIP does not install or include Microsoft's runtime files. No external Python is needed.\n"
                       if system_win_runtime else "No installation or external Python is required.\n")
    fr_requirements = ("Windows 10 ou 11 x64 avec l'UCRT de Windows et Microsoft Visual C++ v14 x64.\n"
                       "Si le composant manque, consulte WINDOWS_RUNTIME.md avant d'ouvrir Doctor.\n"
                       "Le ZIP n'installe et n'inclut aucun fichier de ce runtime Microsoft. Aucun Python externe requis.\n"
                       if system_win_runtime else "Aucune installation ni Python externe n\u2019est n\u00e9cessaire.\n")
    (bundle / "README.txt").write_text(
        f"Local AI Doctor {version} - Windows x64\n\n"
        "Extract the whole ZIP and open LocalAIDoctor.exe. Keep the _internal folder beside it.\n"
        f"{en_requirements}"
        f"{en_status}\n"
        "Third-party notices: THIRD_PARTY_NOTICES.md.\n"
        "If Windows flags a risk, stop and verify the source.\n"
        "French instructions: README.fr.txt.\n",
        encoding="utf-8-sig",
    )
    (bundle / "README.fr.txt").write_text(
        f"Local AI Doctor {version} - Windows x64\n\n"
        "Extrais tout le ZIP et ouvre LocalAIDoctor.exe. Garde le dossier _internal à côté.\n"
        f"{fr_requirements}"
        f"{fr_status}\n"
        "Notices des d\u00e9pendances : THIRD_PARTY_NOTICES.md.\n"
        "Si Windows signale un risque, arrête-toi et vérifie la provenance.\n",
        encoding="utf-8-sig",
    )


def build(output_dir, wheelhouse, signing=None, system_win_runtime=False):
    project_license = ROOT / "LICENSE"
    if project_license.is_symlink() or not project_license.is_file():
        raise ValueError("The project LICENSE is missing or not a regular file.")
    python_license = require_windows_build_host()
    version = package_version()
    suffix = ("-system-runtime" if system_win_runtime else "") + ("-signed" if signing is not None else "")
    archive_name = f"Local-AI-Doctor-{version}-Windows-x64-portable{suffix}.zip"
    output = output_dir / archive_name
    if output.exists():
        raise FileExistsError(f"Will not overwrite {output.name}.")
    if wheelhouse is not None and not wheelhouse.is_dir():
        raise FileNotFoundError("The wheelhouse directory does not exist.")

    with tempfile.TemporaryDirectory(prefix="doctor-win-build-") as directory:
        stage = Path(directory)
        # Analyse only reviewed project Python source and the explicit entry point,
        # never profiles, launchers, logs, repo metadata or the user's configuration.
        source = stage / "source"
        package = source / "local_ai_doctor"
        package.mkdir(parents=True)
        for module in (ROOT / "local_ai_doctor").glob("*.py"):
            if module.is_symlink() or not module.is_file():
                raise ValueError("Expected regular package sources.")
            shutil.copyfile(module, package / module.name)
        entry = source / "windows_gui_entry.py"
        shutil.copyfile(TOOLS / entry.name, entry)

        run([sys.executable, "-I", "-B", "-m", "venv", stage / "venv"], stage)
        python = stage / "venv" / "Scripts" / "python.exe"
        pip = [python, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check"]
        index = (["--no-index", "--find-links", wheelhouse] if wheelhouse is not None
                 else ["--index-url", "https://pypi.org/simple"])
        run(pip + ["install", "--no-cache-dir", "--require-hashes", "--only-binary=:all:",
                   "--no-deps", "--force-reinstall", *index, "-r", LOCK], stage)
        run(pip + ["check"], stage)

        resource = stage / "version-info.txt"
        resource.write_text(windows_version_resource(version), encoding="utf-8")
        # Like -I without -E: build_env already removed every ambient PYTHON* variable,
        # and -E would ignore the fixed hash seed that orders base_library.zip.
        run([python, "-s", "-P", "-B", "-m", "PyInstaller", "--onedir", "--windowed",
             "--noupx", "--clean", "--noconfirm", "--name", APP,
             "--paths", source, "--distpath", stage / "dist", "--workpath", stage / "work",
             "--specpath", stage, "--version-file", resource,
             *(f"--exclude-module={name}" for name in EXCLUDED_MODULES), entry], stage,
            bundled_only=system_win_runtime)

        bundle = stage / "dist" / APP
        exe = bundle / (APP + ".exe")
        verify_windows_gui_pe(exe)
        if not (bundle / "_internal").is_dir():
            raise ValueError("The bundled runtime directory is missing.")
        shutil.copyfile(python_license, bundle / "LICENSE-CPython.txt")
        shutil.copyfile(project_license, bundle / "LICENSE")
        copy_runtime_notices(bundle)
        if system_win_runtime:
            removed = audit_system_runtime_bundle(bundle, strip=True)
            audit_system_runtime_bundle(bundle)
            shutil.copyfile(ROOT / "WINDOWS_RUNTIME.md", bundle / "WINDOWS_RUNTIME.md")
            print(f"System runtime mode: removed {removed} reviewed app-local Microsoft runtime files.")
        if signing is not None:
            sign_application(exe, signing, stage)
        exe_hash = sha256_file(exe)
        write_portable_guides(bundle, version, signed=signing is not None, system_win_runtime=system_win_runtime)
        staged_zip = stage / archive_name
        with ZipFile(staged_zip, "x") as archive:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    entry_info = ZipInfo(path.relative_to(bundle.parent).as_posix(),
                                         time.gmtime(BUILD_EPOCH)[:6])
                    entry_info.external_attr = 0o644 << 16
                    archive.writestr(entry_info, path.read_bytes(), ZIP_DEFLATED)
        with ZipFile(staged_zip) as archive:
            if archive.testzip() is not None:
                raise ValueError("The ZIP failed validation.")
            archive.extractall(stage / "smoke")

        # Run the *extracted* exe from outside its folder, headless and without
        # loading a model or modifying Python/Windows outside the temp build.
        relocated_exe = stage / "smoke" / APP / exe.name
        verify_windows_gui_pe(relocated_exe)
        if sha256_file(relocated_exe) != exe_hash:
            raise ValueError("The archived executable differs from the verified build.")
        if signing is not None:
            verify_signature(relocated_exe, signing, stage)
        if system_win_runtime:
            audit_system_runtime_bundle(relocated_exe.parent)
        smoke = "--portable-system-runtime-self-test" if system_win_runtime else "--portable-self-test"
        run([relocated_exe, smoke], stage, timeout=30, bundled_only=True)
        if system_win_runtime:
            print("Extracted app loaded ucrtbase, VCRUNTIME140 and VCRUNTIME140_1 from Windows System32.")
        if sha256_file(relocated_exe) != exe_hash:
            raise ValueError("The extracted executable changed during its self-test.")
        archive_hash = sha256_file(staged_zip)
        publish_archive(staged_zip, output, archive_hash)
        print(f"Portable self-test passed. Archive: {output}")
        status = "Verified Authenticode and timestamp" if signing is not None else "Unsigned prerelease"
        print(f"Signing status: {status}")
        print(f"Executable SHA256 {exe_hash}")
        print(f"Archive SHA256 {archive_hash}")
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path, help="directory for the new ZIP")
    parser.add_argument("--wheelhouse", type=Path, help="optional directory of the pinned official wheels (no index)")
    parser.add_argument("--system-win-runtime", action="store_true",
                        help="leave Microsoft CRT DLLs out; require Windows 10/11 x64 and system VC++ runtime")
    parser.add_argument("--sign", action="store_true", help="explicitly request timestamped Authenticode")
    parser.add_argument("--signtool", type=Path, help="absolute path to trusted Windows SDK SignTool")
    parser.add_argument("--certificate-thumbprint", help="40-hex thumbprint in the current user's My store")
    parser.add_argument("--timestamp-url", help="approved HTTPS RFC 3161 timestamp authority URL")
    args = parser.parse_args(argv)
    options = (args.signtool, args.certificate_thumbprint, args.timestamp_url)
    if args.sign and not all(options):
        parser.error("--sign requires --signtool, --certificate-thumbprint, and --timestamp-url")
    if not args.sign and any(option is not None for option in options):
        parser.error("signing options require explicit --sign")
    try:
        signing = SigningOptions(*options) if args.sign else None
        build(args.output_dir.resolve(), args.wheelhouse.resolve() if args.wheelhouse else None,
              signing, system_win_runtime=args.system_win_runtime)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Windows portable build failed: {error}\n")


if __name__ == "__main__":
    main()
