"""Private entry point for the Windows portable GUI, never an installer."""

import hashlib
import sys

from local_ai_doctor import __version__
from local_ai_doctor.gui import LANGUAGES, STRINGS, _load_tk, main as gui_main, open_window



def _windows_system_runtime_loaded():
    """Prove the frozen process loaded its three target CRT modules from Windows."""
    import ctypes
    from ctypes import wintypes
    from pathlib import Path
    import _wmi  # noqa: F401; loads the frozen extension importing VCRUNTIME140_1.

    if sys.platform != "win32" or sys.getwindowsversion().major < 10:
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
    system_dir = kernel.GetSystemDirectoryW
    system_dir.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    system_dir.restype = wintypes.UINT
    handle_for = kernel.GetModuleHandleW
    handle_for.argtypes = [wintypes.LPCWSTR]
    handle_for.restype = wintypes.HMODULE
    module_path = kernel.GetModuleFileNameW
    module_path.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    module_path.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    count = system_dir(buffer, len(buffer))
    if not 0 < count < len(buffer):
        return False
    expected = Path(buffer.value).resolve(strict=True)
    for dll in ("ucrtbase.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        handle = handle_for(dll)
        if not handle:
            return False
        count = module_path(handle, buffer, len(buffer))
        if not 0 < count < len(buffer):
            return False
        actual = Path(buffer.value).resolve(strict=True)
        if actual.parent != expected or actual.name.casefold() != dll:
            return False
    return True


def main():
    system_runtime = sys.argv[1:] == ["--portable-system-runtime-self-test"]
    if system_runtime or sys.argv[1:] == ["--portable-self-test"]:
        # Verify the bundled Tcl and Tk resources and build the real GUI.
        # Withdraw before idle handlers run; do not map a window or run a loop.
        root = None
        try:
            ui = _load_tk()
            root = ui[0].Tk()
            root.withdraw()
            # Exercise the actual bilingual controls, without reading or writing a
            # user's preference and without starting a diagnostic or launcher.
            window = open_window(root, ui, "windows", "en", language_saver=lambda _language: None)
            if window.diagnose_button.cget("text") != STRINGS["en"]["diagnose"]:
                return 1
            window.language_choice.set(LANGUAGES["fr"])
            window._language_changed()
            root.update_idletasks()
            if window.diagnose_button.cget("text") != STRINGS["fr"]["diagnose"]:
                return 1
            # The build leaves out OpenSSL: fingerprints must work with the built-in SHA-256.
            if hashlib.sha256(b"abc").hexdigest()[:16] != "ba7816bf8f01cfea":
                return 1
            ok = root.state() == "withdrawn" and root.title() == "Local AI Doctor " + __version__
            return 0 if ok and (not system_runtime or _windows_system_runtime_loaded()) else 1
        except Exception:
            return 1
        finally:
            if root is not None:
                root.destroy()
    status = gui_main()
    if status == 2 and sys.platform == "win32" and sys.stderr is None:
        # gui_main's textual fallback is invisible in a windowed frozen app.
        import ctypes
        message_box = ctypes.WinDLL("user32", use_last_error=True, winmode=0x800).MessageBoxW
        message_box.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        message_box.restype = ctypes.c_int
        message_box(
            None, "Fenêtre indisponible / Window unavailable.\n"
            "Extrais tout le ZIP, puis relance l’application. / Extract the whole ZIP and try again.",
            "Local AI Doctor", 0x10,
        )
    return status


if __name__ == "__main__":
    raise SystemExit(main())
