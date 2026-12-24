"""One explicit Windows open action for a trusted, manually chosen local file."""

from contextlib import contextmanager
import ntpath
import os
import re
import stat
import sys
import unicodedata


SUPPORTED_EXTENSIONS = (".exe", ".cmd", ".bat")
_DRIVE_FIXED = 3
_MAX_PATH = 259
_ABSOLUTE = re.compile(r"[A-Za-z]:\\.+")
_SCRIPT_PART = re.compile(r"[A-Za-z0-9._ -]+")
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    prefix + suffix for prefix in ("COM", "LPT") for suffix in "123456789¹²³"
}
# Recall-on-open / recall-on-data-access mark files whose contents are not necessarily local.
_UNSAFE_ATTRIBUTES = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE | 0x00040000 | 0x00400000


class LauncherError(Exception):
    """Fixed, path-free status for the GUI."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def windows_launch_available() -> bool:
    return sys.platform == "win32" and callable(getattr(os, "startfile", None))


def _lexical_path(path: str) -> str:
    if type(path) is not str or len(path) > _MAX_PATH:
        raise LauncherError("invalid_path")
    # Tk may return slashes even for the native Windows file dialog.
    normal = path.replace("/", "\\")
    if _ABSOLUTE.fullmatch(normal) is None:
        raise LauncherError("invalid_path")
    parts = normal[3:].split("\\")
    for part in parts:
        if (
            not part
            or part.endswith((" ", "."))
            or part.split(".", 1)[0].rstrip(" ").upper() in _RESERVED
            or any(c in '<>:"|?*%!' or unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in part)
        ):
            raise LauncherError("invalid_path")
    if len(normal.encode("utf-16-le")) // 2 > _MAX_PATH:
        raise LauncherError("invalid_path")
    extension = ntpath.splitext(parts[-1])[1].lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise LauncherError("unsupported_type")
    # Batch files use Windows' registered open operation. Do not pass names
    # with shell syntax to that association, even when they are valid paths.
    if extension in {".cmd", ".bat"} and not all(_SCRIPT_PART.fullmatch(part) for part in parts):
        raise LauncherError("invalid_path")
    return normal


def _drive_type(root):
    # GetDriveTypeW rejects network mappings. Require an ordinary disk-volume
    # DOS device too, so SUBST paths cannot hide junctions in a mapped prefix.
    import ctypes

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
        kind = kernel.GetDriveTypeW
        kind.argtypes = [ctypes.c_wchar_p]
        kind.restype = ctypes.c_uint
        if kind(root) != _DRIVE_FIXED:
            return 0
        query = kernel.QueryDosDeviceW
        query.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_wchar), ctypes.c_uint]
        query.restype = ctypes.c_uint
        target = ctypes.create_unicode_buffer(4096)
        if not query(root[:2], target, len(target)):
            return 0
    except (AttributeError, OSError):
        return 0
    return _DRIVE_FIXED if re.fullmatch(r"\\Device\\HarddiskVolume[0-9]+", target.value, re.I) else 0


def validate_launcher_path(path: str) -> str:
    """Check only the chosen file on an ordinary local Windows fixed drive."""
    if not windows_launch_available():
        raise LauncherError("unavailable")
    normal = _lexical_path(path)
    root = normal[:3]
    if _drive_type(root) != _DRIVE_FIXED:
        raise LauncherError("nonlocal_drive")

    # lstat every component without following it. This rejects junctions,
    # symlinks, mounted paths and file placeholders that may recall from a share.
    parts = normal[3:].split("\\")
    entry = root
    for index in range(len(parts) + 1):
        try:
            attributes = os.lstat(entry)
        except (OSError, ValueError):
            raise LauncherError("not_file") from None
        if stat.S_ISLNK(attributes.st_mode) or getattr(attributes, "st_file_attributes", 0) & _UNSAFE_ATTRIBUTES:
            raise LauncherError("reparse_point")
        if index == len(parts):
            if not stat.S_ISREG(attributes.st_mode):
                raise LauncherError("not_file")
        else:
            if not stat.S_ISDIR(attributes.st_mode):
                raise LauncherError("not_file")
            entry = ntpath.join(entry, parts[index])
    return normal


@contextmanager
def _engine_environment():
    """Keep the portable app's private DLL folder and Tcl/Tk paths out of the engine.

    PyInstaller sets them for Doctor itself, and a child process would inherit them.
    """
    if not getattr(sys, "frozen", False):
        yield
        return
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
    for function in (kernel.GetDllDirectoryW, kernel.SetDllDirectoryW):
        function.restype = ctypes.c_uint
    kernel.GetDllDirectoryW.argtypes = [ctypes.c_uint, ctypes.c_wchar_p]
    kernel.SetDllDirectoryW.argtypes = [ctypes.c_wchar_p]
    folder = ctypes.create_unicode_buffer(32768)
    kernel.GetDllDirectoryW(len(folder), folder)
    private = {name: os.environ.pop(name) for name in list(os.environ)
               if name in ("TCL_LIBRARY", "TK_LIBRARY") or name.startswith("_PYI_")}
    kernel.SetDllDirectoryW(None)
    try:
        yield
    finally:
        os.environ.update(private)
        kernel.SetDllDirectoryW(folder.value or None)


def start_launcher(path: str) -> None:
    """Open one trusted file without arguments, shell command text or elevation.

    Like a double-click in Explorer, the file starts in its own folder.
    """
    launcher = validate_launcher_path(path)
    # os.startfile accepts a working folder from Python 3.10; the portable app has 3.13.
    options = {"cwd": ntpath.dirname(launcher)} if sys.version_info >= (3, 10) else {}
    try:
        with _engine_environment():
            os.startfile(launcher, "open", **options)
    except (OSError, NotImplementedError):
        raise LauncherError("launch_failed") from None
