"""Find a few local Windows UI launcher candidates; never open or trust one automatically."""

from collections import deque
import ntpath
import os
import re
import stat
import time
from typing import NamedTuple

from .launcher import (
    LauncherError,
    _DRIVE_FIXED,
    _UNSAFE_ATTRIBUTES,
    _drive_type,
    _lexical_path,
    validate_launcher_path,
    windows_launch_available,
)


# Executable names documented by each vendor. Do not substitute any CLI binary.
# https://docs.ollama.com/troubleshooting
# https://lmstudio.ai/blog/lmstudio-v0.3.14
_EXECUTABLES = {
    "Ollama": "ollama app.exe",
    "LM Studio": "LM Studio.exe",
}
SUPPORTED_DISCOVERY_ENGINES = tuple(_EXECUTABLES)

# See https://learn.microsoft.com/en-us/windows/win32/shell/app-registration.
_APP_PATHS_KEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths"


def _registered_app_paths(executable):
    """Read only the unnamed path value from one allowlisted App Paths subkey."""
    if executable not in _EXECUTABLES.values():
        return ()
    try:
        import winreg
    except ImportError:
        return ()

    paths = []
    subkey = _APP_PATHS_KEY + "\\" + executable
    scopes = (
        (winreg.HKEY_CURRENT_USER, 0),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
    )
    for hive, view in scopes:
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_QUERY_VALUE | view) as key:
                value, kind = winreg.QueryValueEx(key, "")
        except OSError:
            continue
        if kind == winreg.REG_SZ and type(value) is str:
            paths.append(value)
    return tuple(paths)


def _documented_ollama_path():
    root = os.environ.get("LOCALAPPDATA")
    if not root:
        return ()
    return (ntpath.join(root, "Programs", "Ollama", _EXECUTABLES["Ollama"]),)


def find_launchers(engine: str) -> tuple[str, ...]:
    """Suggest existing candidate paths after an explicit click, never start one.

    Windows App Paths does not authenticate publishers. Returned paths are
    local UI hints for user review, not proof of installation or identity.
    """
    executable = _EXECUTABLES.get(engine) if type(engine) is str else None
    if executable is None or not windows_launch_available():
        return ()

    candidates = _registered_app_paths(executable)
    if engine == "Ollama":
        candidates += _documented_ollama_path()

    seen = set()
    results = []
    for path in candidates:
        if len(path) > 2 and path[0] == path[-1] == '"':
            path = path[1:-1]  # Some installers quote the registered path; arguments stay refused.
        # App Paths can be user-controlled. Accept only the known filename and
        # validate the complete, literal target; never parse a command or URL.
        if ntpath.basename(path).casefold() != executable.casefold():
            continue
        fingerprint = path.replace("/", "\\").casefold()
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        try:
            results.append(validate_launcher_path(path))
        except LauncherError:
            continue
    return tuple(results)


SUPPORTED_FOLDER_DISCOVERY_ENGINES = (*SUPPORTED_DISCOVERY_ENGINES, "PolyStrata", "Strata")
_FOLDER_MAX_DEPTH = 3
_FOLDER_MAX_ENTRIES = 600
_FOLDER_MAX_DIRECTORIES = 48
_FOLDER_MAX_RESULTS = 12
_FOLDER_TIME_BUDGET = 1.5

# Generated batch files are documented by PolyStrata and Strata. Unlike their
# generic START-HERE/SETUP/UPDATE scripts, these are model-specific.
# https://github.com/simplexai-labs/PolyStrata/blob/main/docs/INSTALL.md
# https://github.com/Niko1221/Strata/blob/main/docs/AI_SETUP.md
# GitHub archives add "-main" or a version to the folder name.
_PROJECT_DIRS = {
    product: re.compile(product.casefold() + r"(?:-main|-v?[0-9]+(?:\.[0-9]+){0,3})?")
    for product in ("PolyStrata", "Strata")
}
_GENERATED_RUN = re.compile(r"run-([a-z0-9][a-z0-9._-]{0,63})\.bat")
# Custom wrappers are only name hints for the engine explicitly selected by the user.
_NAMED_LAUNCHER = re.compile(
    r"(?:launch|launcher|run|start|lancer|demarrer)[ _-]([a-z0-9]+(?:[ _-][a-z0-9]+){0,5})\.(?:cmd|bat)",
)
_NOT_LAUNCH = frozenset({
    "config", "configure", "download", "install", "installer", "kill", "remove",
    "reset", "restart", "setup", "stop", "uninstall", "update", "updater", "upgrade",
})
_SKIPPED_DIRECTORIES = frozenset({
    "appdata", "credentials", "secrets", "passwords", "private", "vault", "node_modules",
    "__pycache__", "system volume information",
})
_SYSTEM_TREE_ROOTS = frozenset({"windows", "perflogs", "programdata", "recovery", "system volume information"})
_BROAD_ROOTS = frozenset({"users", "documents and settings", "program files", "program files (x86)"})
_HIDDEN_OR_UNSAFE = _UNSAFE_ATTRIBUTES | stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM


class FolderSearchResult(NamedTuple):
    paths: tuple[str, ...]
    status: str
    refused: bool = False  # A known script exists, but its path holds characters Doctor does not open.


def _skip_directory_name(name):
    return name.startswith((".", "$")) or name.casefold() in _SKIPPED_DIRECTORIES


def _folder_path(value, engine=None):
    """Use the same literal Windows syntax guard before any directory metadata access.

    AppData stays private, except below the per-user Programs folder, where a
    user can point at the installation of one of the two desktop apps.
    """
    if type(value) is not str or len(value) > 259:
        return None
    normal = value.replace("/", "\\")
    if normal.endswith("\\"):
        normal = normal[:-1]  # Windows folder pickers can retain a single final separator.
    if len(normal) < 4:
        return None  # No drive roots or current-drive directories.
    try:
        # Apply the launcher's lexical grammar without testing any real file.
        _lexical_path(normal + r"\x.exe")
    except LauncherError:
        return None
    parts = normal[3:].split("\\")
    first = parts[0].casefold()
    checked = parts
    if (
        engine in _EXECUTABLES and first == "users" and len(parts) >= 6
        and [part.casefold() for part in parts[2:5]] == ["appdata", "local", "programs"]
    ):
        checked = parts[:2] + parts[5:]
    if (
        first in _SYSTEM_TREE_ROOTS
        or (len(parts) == 1 and first in _BROAD_ROOTS)
        or (len(parts) == 2 and first in {"users", "documents and settings"})
        or any(_skip_directory_name(part) for part in checked)
    ):
        return None
    system_root = os.environ.get("SystemRoot", "").replace("/", "\\").rstrip("\\").casefold()
    folded = normal.casefold()
    profile = os.environ.get("USERPROFILE", "").replace("/", "\\").rstrip("\\").casefold()
    if profile and folded == profile:
        return None
    if system_root and (folded == system_root or folded.startswith(system_root + "\\")):
        return None
    return normal


def _unsafe(meta):
    return stat.S_ISLNK(meta.st_mode) or bool(getattr(meta, "st_file_attributes", 0) & _UNSAFE_ATTRIBUTES)


def _hidden_unsafe(meta):
    return stat.S_ISLNK(meta.st_mode) or bool(getattr(meta, "st_file_attributes", 0) & _HIDDEN_OR_UNSAFE)


def _safe_directory(path):
    """Check all ancestors before scanning; never follow links or mapped volumes."""
    current = path[:3]
    if _drive_type(current) != _DRIVE_FIXED:
        return False
    try:
        root = os.lstat(current)
        # Windows can label the volume root hidden/system (typically 0x16 on
        # C:). We never scan the root itself; only its ordinary subfolders.
        # The root must still be a local, real directory with no reparse/offline flags.
        if (
            not stat.S_ISDIR(root.st_mode) or stat.S_ISLNK(root.st_mode)
            or getattr(root, "st_file_attributes", 0) & _UNSAFE_ATTRIBUTES
        ):
            return False
        for part in path[3:].split("\\"):
            current = ntpath.join(current, part)
            item = os.lstat(current)
            # _folder_path admits AppData only for a per-user install; Windows hides it by default.
            unsafe = _unsafe(item) if part.casefold() == "appdata" else _hidden_unsafe(item)
            if not stat.S_ISDIR(item.st_mode) or unsafe:
                return False
    except (OSError, ValueError):
        return False
    return True


def _candidate_name(engine, parent, filename):
    filename = filename.casefold()
    if engine in _EXECUTABLES:
        return filename == _EXECUTABLES[engine].casefold()

    product = engine.casefold()
    named = _NAMED_LAUNCHER.fullmatch(filename)
    if named:
        words = re.split("[ _-]", named[1])
        products = set(words) & {"strata", "polystrata"}
        if products:
            return products == {product} and words.count(product) == 1 and not (set(words) & _NOT_LAUNCH)

    generated = _GENERATED_RUN.fullmatch(filename)
    if not generated:
        return False
    if set(re.split("[._-]", generated[1])) & (_NOT_LAUNCH | ({"strata", "polystrata"} - {product})):
        return False
    context = ntpath.basename(parent).casefold()
    if context == "terminal":
        context = ntpath.basename(ntpath.dirname(parent)).casefold()
    return _PROJECT_DIRS[engine].fullmatch(context) is not None


def find_launchers_in_folder(engine: str, folder: str, *, cancel=None) -> FolderSearchResult:
    """Search one user-picked folder, examining names and filesystem metadata only.

    Bounds are cooperative between filesystem calls. A cancelled search returns
    no suggestions; a partial search can return the safe names found so far.
    """
    if type(engine) is not str or engine not in SUPPORTED_FOLDER_DISCOVERY_ENGINES or not windows_launch_available():
        return FolderSearchResult((), "unavailable")
    if cancel is not None and cancel():
        return FolderSearchResult((), "cancelled")
    deadline = time.monotonic() + _FOLDER_TIME_BUDGET
    root = _folder_path(folder, engine)
    if root is None:
        return FolderSearchResult((), "invalid_folder")

    queue = deque([(root, 0)])
    found = []
    fingerprints = set()
    partial = refused = False
    entries = directories = 0

    def stopped():
        if cancel is not None and cancel():
            return "cancelled"
        if time.monotonic() >= deadline or entries >= _FOLDER_MAX_ENTRIES or len(found) >= _FOLDER_MAX_RESULTS:
            return "partial"
        return None

    def result(status):
        paths = () if status == "cancelled" else tuple(sorted(found, key=str.casefold))
        return FolderSearchResult(paths, status, refused)

    while queue:
        reason = stopped()
        if reason is not None:
            return result(reason)
        if directories >= _FOLDER_MAX_DIRECTORIES:
            return result("partial")

        current, depth = queue.popleft()
        directories += 1
        if not _safe_directory(current):
            if depth == 0:
                return result("invalid_folder")
            partial = True
            continue
        reason = stopped()
        if reason is not None:
            return result(reason)
        try:
            listing = os.scandir(current)
        except (OSError, ValueError):
            if depth == 0:
                return result("invalid_folder")
            partial = True
            continue
        try:
            with listing:
                while True:
                    reason = stopped()
                    if reason is not None:
                        return result(reason)
                    item = next(listing, None)
                    if item is None:
                        break
                    entries += 1
                    name = item.name
                    # Never use an entry-provided path, and never descend through a link.
                    if _skip_directory_name(name) or name in {"", ".", ".."} or any(
                        sep in name for sep in ("/", "\\", ":")
                    ):
                        continue
                    child = ntpath.join(current, name)
                    try:
                        candidate = _candidate_name(engine, current, name)
                        if not candidate and not item.is_dir(follow_symlinks=False):
                            continue
                        meta = item.stat(follow_symlinks=False)
                    except (OSError, ValueError):
                        partial = True
                        continue
                    if _hidden_unsafe(meta):
                        continue
                    if stat.S_ISDIR(meta.st_mode):
                        if depth >= _FOLDER_MAX_DEPTH:
                            partial = True
                        elif _folder_path(child, engine) is not None:
                            queue.append((child, depth + 1))
                    elif candidate and stat.S_ISREG(meta.st_mode):
                        key = child.casefold()
                        if key in fingerprints:
                            continue
                        fingerprints.add(key)
                        try:
                            found.append(validate_launcher_path(child))
                        except LauncherError as error:
                            refused = refused or error.code == "script_name"
                            continue
        except (OSError, ValueError):
            partial = True

    reason = stopped()
    return result(reason or ("partial" if partial else "ok"))
