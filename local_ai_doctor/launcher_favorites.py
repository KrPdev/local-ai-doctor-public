"""Private per-engine preferences; no discovery, I/O on import, or launch action."""

from dataclasses import dataclass, field
import json
import ntpath
import os
from pathlib import Path
import re
import stat
from sys import platform as _PLATFORM
import tempfile
import time
from typing import Optional
from uuid import UUID

from . import launcher


# Fixed filenames prevent arbitrary keys from becoming paths. Separate files mean
# simultaneous edits for different engines cannot clobber one another.
_FILES = {
    "Ollama": "launcher-ollama.json",
    "LM Studio": "launcher-lm-studio.json",
    "PolyStrata": "launcher-polystrata.json",
    "Strata": "launcher-strata.json",
}
_LIMIT = 4096
_FOLDER = "LocalAIDoctor"
_LOCAL_APPDATA = UUID("f1b32785-6fba-4fcf-9d55-7b8e7f157091")
_IDENTITY_FIELDS = 6


class FavoriteError(Exception):
    """Fixed status, without filenames, paths or OS exception text.

    A stale favorite also carries its saved path, only for display in the local window.
    """

    def __init__(self, code: str, *, path: str = ""):
        super().__init__(code)
        self.code = code
        self.path = path


@dataclass(frozen=True)
class FavoriteLauncher:
    engine: str
    path: str = field(repr=False)
    identity: tuple[int, ...] = field(repr=False)


def _windows_local_appdata() -> str:
    # Ask Windows for the current user's *local* storage (not an environment
    # override, roaming AppData, cwd, or any location in an exported profile).
    import ctypes

    shell = ctypes.WinDLL("shell32", use_last_error=True, winmode=0x800)
    ole = ctypes.WinDLL("ole32", use_last_error=True, winmode=0x800)
    get = shell.SHGetKnownFolderPath
    get.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    get.restype = ctypes.c_long
    free = ole.CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = None
    guid = ctypes.create_string_buffer(_LOCAL_APPDATA.bytes_le, 16)
    result = ctypes.c_void_p()
    try:
        # KF_FLAG_DONT_VERIFY: validate locality before accessing the path.
        if get(guid, 0x4000, None, ctypes.byref(result)) != 0 or not result.value:
            raise FavoriteError("store_error")
        return ctypes.wstring_at(result.value)
    finally:
        if result.value:
            free(result)


def _unsafe(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & launcher._UNSAFE_ATTRIBUTES
    )


def _directory_info(path: Path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or _unsafe(info):
        raise FavoriteError("store_error")
    return info


def _store_folder(*, create: bool) -> Optional[Path]:
    if not launcher.windows_launch_available():
        raise FavoriteError("unavailable")
    try:
        base = _windows_local_appdata()
        drive, rest = ntpath.splitdrive(base)
        if re.fullmatch(r"[A-Za-z]:", drive) is None or not rest.startswith("\\"):
            raise FavoriteError("store_error")
        parts = rest[1:].split("\\")
        if not parts or any(not part or part in (".", "..") for part in parts):
            raise FavoriteError("store_error")
        root = drive + "\\"
        if launcher._drive_type(root) != launcher._DRIVE_FIXED:
            raise FavoriteError("store_error")
        current = Path(root)
        _directory_info(current)
        for part in parts:
            current /= part
            _directory_info(current)
        folder = current / _FOLDER
        if create:
            folder.mkdir(mode=0o700, exist_ok=True)
        try:
            _directory_info(folder)
        except FileNotFoundError:
            if not create:
                return None
            raise
        return folder
    except (OSError, ValueError, AttributeError):
        raise FavoriteError("store_error") from None


def _location(engine: str, *, create: bool = False) -> Optional[Path]:
    if type(engine) is not str or engine not in _FILES:
        raise FavoriteError("invalid_engine")
    folder = _store_folder(create=create)
    return folder / _FILES[engine] if folder is not None else None


def _file_key(info) -> tuple[int, ...]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _registered_change_time(path: str) -> int:
    # Query metadata for the exact selected file without reading its contents.
    # Windows st_ctime alone can mean creation time; NTFS ChangeTime also
    # catches ordinary edits that restore the last-write timestamp.
    import ctypes

    class FileBasicInfo(ctypes.Structure):
        _fields_ = [(name, ctypes.c_longlong) for name in ("created", "access", "write", "changed")] + [
            ("attributes", ctypes.c_uint32),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
    open_file = kernel.CreateFileW
    open_file.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                          ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    open_file.restype = ctypes.c_void_p
    get = kernel.GetFileInformationByHandleEx
    get.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    get.restype = ctypes.c_int
    close = kernel.CloseHandle
    close.argtypes = [ctypes.c_void_p]
    close.restype = ctypes.c_int
    # FILE_READ_ATTRIBUTES, share read/write/delete, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = open_file(path, 0x80, 7, None, 3, 0x00200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise FavoriteError("invalid")
    try:
        data = FileBasicInfo()
        if (
            not get(handle, 0, ctypes.byref(data), ctypes.sizeof(data))
            or data.attributes & (launcher._UNSAFE_ATTRIBUTES | 0x10)  # includes directory
            or data.changed <= 0
        ):
            raise FavoriteError("invalid")
        return data.changed
    finally:
        close(handle)


def _valid_identity(values) -> bool:
    return (
        len(values) == _IDENTITY_FIELDS and all(type(n) is int and 0 <= n < 2**128 for n in values)
        and values[1] > 0 and values[-1] > 0
    )


def _inspect_launcher(path: str) -> tuple[str, tuple[int, ...]]:
    try:
        canonical = launcher.validate_launcher_path(path)
        before = os.lstat(canonical)
        if _unsafe(before) or not stat.S_ISREG(before.st_mode):
            raise FavoriteError("invalid")
        identity = (*_file_key(before), _registered_change_time(canonical))
        # Detect replacement while this metadata was retrieved. The launcher's
        # path is checked again by the separate, explicitly authorized start action.
        after = os.lstat(canonical)
        if _unsafe(after) or not stat.S_ISREG(after.st_mode) or _file_key(after) != identity[:-1]:
            raise FavoriteError("invalid")
        if not _valid_identity(identity):
            raise FavoriteError("invalid")
        return canonical, identity
    except launcher.LauncherError as error:
        raise FavoriteError("unavailable" if error.code == "unavailable" else "invalid") from None
    except (OSError, ValueError, AttributeError, OverflowError):
        raise FavoriteError("invalid") from None


def _file_info(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or _unsafe(info) or info.st_nlink != 1:
        raise FavoriteError("store_error")
    return info


def _store_fd(path: Path) -> int:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if _PLATFORM != "win32":
        return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0))

    import ctypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
    open_file = kernel.CreateFileW
    open_file.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                          ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    open_file.restype = ctypes.c_void_p
    # GENERIC_READ, share read/write/delete, OPEN_EXISTING, OPEN_REPARSE_POINT.
    # Windows os.open does not expose a no-follow flag.
    handle = open_file(str(path), 0x80000000, 7, None, 3, 0x00200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise FavoriteError("store_error")
    try:
        # The returned FD owns the native handle after a successful conversion.
        return msvcrt.open_osfhandle(handle, flags)
    except OSError:
        close = kernel.CloseHandle
        close.argtypes = [ctypes.c_void_p]
        close.restype = ctypes.c_int
        close(handle)
        raise


def _same_path_and_handle(before, opened) -> bool:
    if _unsafe(opened) or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
        return False
    if _PLATFORM != "win32":
        return _file_key(before) == _file_key(opened)

    # CPython Windows may expose creation time for lstat.st_ctime_ns and
    # metadata change time for fstat.st_ctime_ns. Never compare those two
    # cross-view fields. Still bind the descriptor to a concrete, nonzero
    # file ID on the same volume, size and mtime, plus birthtime when present.
    if before.st_ino <= 0 or _file_key(before)[:-1] != _file_key(opened)[:-1]:
        return False
    by_name = getattr(before, "st_birthtime_ns", None)
    by_handle = getattr(opened, "st_birthtime_ns", None)
    return by_name is None or by_handle is None or by_name == by_handle


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _read_record(path: Path, engine: str) -> Optional[FavoriteLauncher]:
    try:
        before = _file_info(path)
        if before is None:
            return None
        if before.st_size > _LIMIT:
            raise FavoriteError("invalid")
        with os.fdopen(_store_fd(path), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if not _same_path_and_handle(before, opened):
                raise FavoriteError("store_error")
            raw = stream.read(_LIMIT + 1)
            final_handle = os.fstat(stream.fileno())
            after = _file_info(path)
            # Same-view tuples must still be identical, including their ctime.
            # In particular don't parse bytes of a record swapped out during a read.
            if (
                after is None or not _same_path_and_handle(after, final_handle)
                or _file_key(before) != _file_key(after) or _file_key(opened) != _file_key(final_handle)
            ):
                raise FavoriteError("store_error")
        if len(raw) > _LIMIT:
            raise FavoriteError("invalid")
    except OSError:
        raise FavoriteError("store_error") from None
    try:
        info = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
        if (
            type(info) is not dict or set(info) != {"version", "path", "identity"}
            or type(info["version"]) is not int or info["version"] != 1
            or type(info["path"]) is not str or type(info["identity"]) is not list
            or not _valid_identity(info["identity"])
        ):
            raise FavoriteError("invalid")
        if launcher._lexical_path(info["path"]) != info["path"]:
            raise FavoriteError("invalid")
        return FavoriteLauncher(engine, info["path"], tuple(info["identity"]))
    except (ValueError, RecursionError, launcher.LauncherError):
        raise FavoriteError("invalid") from None


def get_favorite(engine: str) -> Optional[FavoriteLauncher]:
    """Get one explicitly requested, unchanged favorite; never use discovery."""
    path = _location(engine)
    favorite = _read_record(path, engine) if path is not None else None
    if favorite is None:
        return None
    try:
        canonical, identity = _inspect_launcher(favorite.path)
    except FavoriteError:
        raise FavoriteError("stale", path=favorite.path) from None
    if canonical != favorite.path or identity != favorite.identity:
        raise FavoriteError("stale", path=favorite.path)
    return favorite


def _retry_while_locked(action, *args):
    """An antivirus or indexer can hold the file for a moment; wait at most 0.1 s."""
    for _ in range(2):
        try:
            return action(*args)
        except PermissionError:
            time.sleep(0.05)
    return action(*args)


def set_favorite(engine: str, path: str) -> FavoriteLauncher:
    """Save only the caller's explicit choice, atomically in that engine's slot."""
    if type(engine) is not str or engine not in _FILES:
        raise FavoriteError("invalid_engine")
    canonical, identity = _inspect_launcher(path)
    target = _location(engine, create=True)
    favorite = FavoriteLauncher(engine, canonical, identity)
    payload = (json.dumps({"version": 1, "path": canonical, "identity": identity},
                          ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
    if target is None or len(payload) > _LIMIT:
        raise FavoriteError("store_error")
    temp = None
    try:
        _file_info(target)
        fd, temp = tempfile.mkstemp(prefix=".favorite-", suffix=".tmp", dir=target.parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        _directory_info(target.parent)
        _file_info(target)
        _retry_while_locked(os.replace, temp, target)
        temp = None
    except OSError:
        raise FavoriteError("store_error") from None
    finally:
        if temp is not None:
            try:
                os.unlink(temp)
            except OSError:
                pass
    return favorite


def remove_favorite(engine: str) -> bool:
    """Forget one engine's preference without reading or changing the launcher."""
    path = _location(engine)
    if path is None:
        return False
    try:
        if _file_info(path) is None:
            return False
        _retry_while_locked(path.unlink)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        raise FavoriteError("store_error") from None


def validate_favorite(favorite: FavoriteLauncher) -> str:
    """Check that the reviewed preference and its local file are still the same."""
    if type(favorite) is not FavoriteLauncher or get_favorite(favorite.engine) != favorite:
        raise FavoriteError("stale")
    return favorite.path
