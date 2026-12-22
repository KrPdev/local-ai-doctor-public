"""Private GUI language preference; failures keep the session usable."""

import os
from pathlib import Path
import tempfile

from . import launcher_favorites as _store


_DEFAULT = "en"
_NAME = "gui-language.txt"
_BYTES = {"en": b"en", "fr": b"fr"}
_LANGUAGES = {value: key for key, value in _BYTES.items()}
_IGNORED_ERRORS = (_store.FavoriteError, OSError, ValueError, AttributeError)


def load_gui_language() -> str:
    """Read only the fixed two-byte preference, or use English."""
    try:
        folder = _store._store_folder(create=False)
        if folder is None:
            return _DEFAULT
        target = folder / _NAME
        before = _store._file_info(target)
        if before is None or before.st_size != 2:
            return _DEFAULT
        with os.fdopen(_store._store_fd(target), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if not _store._same_path_and_handle(before, opened):
                return _DEFAULT
            raw = stream.read(2)
            final_handle = os.fstat(stream.fileno())
            if _store._store_folder(create=False) != folder:
                return _DEFAULT
            after = _store._file_info(target)
            if (
                after is None
                or not _store._same_path_and_handle(after, final_handle)
                or _store._file_key(opened) != _store._file_key(final_handle)
                or _store._file_key(before) != _store._file_key(after)
            ):
                return _DEFAULT
        return _LANGUAGES.get(raw, _DEFAULT)
    except _IGNORED_ERRORS:
        return _DEFAULT


def _same_directory(folder, before):
    if _store._store_folder(create=False) != folder:
        return False
    current = _store._directory_info(folder)
    return before.st_ino > 0 and (before.st_dev, before.st_ino) == (current.st_dev, current.st_ino)


def save_gui_language(lang: str) -> None:
    """Atomically save an explicitly selected language when the store is usable."""
    if type(lang) is not str or lang not in _BYTES:
        return
    temp = None
    try:
        folder = _store._store_folder(create=True)
        if folder is None:
            return
        before = _store._directory_info(folder)
        target = folder / _NAME
        _store._file_info(target)
        fd, temp = tempfile.mkstemp(prefix=".gui-language-", suffix=".tmp", dir=folder)
        with os.fdopen(fd, "wb") as stream:
            stream.write(_BYTES[lang])
            stream.flush()
            os.fsync(stream.fileno())
            written = os.fstat(stream.fileno())
        if not _same_directory(folder, before):
            return
        _store._file_info(target)
        prepared = _store._file_info(Path(temp))
        # Windows can finalize the last-write timestamp on handle close.
        # Compare stable volume/file identities and size here, not write time.
        if (
            prepared is None or written.st_ino <= 0
            or (prepared.st_dev, prepared.st_ino, prepared.st_size) != (written.st_dev, written.st_ino, 2)
        ):
            return
        os.replace(temp, target)
        temp = None
    except _IGNORED_ERRORS:
        return
    finally:
        if temp is not None:
            try:
                if _same_directory(folder, before):
                    os.unlink(temp)
            except _IGNORED_ERRORS:
                pass
