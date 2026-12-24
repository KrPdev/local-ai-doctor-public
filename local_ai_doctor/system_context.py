"""Tell which supported system runs this process, without any network or file access."""

import platform
import sys


def execution_context(platform_id=None, release=None, version=None):
    """Report the actual OS or the WSL kernel, not the user-selected profile label."""
    platform_id = sys.platform if platform_id is None else platform_id
    if platform_id == "win32":
        return "windows"
    if platform_id == "darwin":
        return "macos"
    if platform_id.startswith("linux"):
        release = platform.release() if release is None else release
        version = platform.version() if version is None else version
        kernel = f"{release} {version}".lower()
        return "wsl" if "microsoft" in kernel or "wsl" in kernel else "linux"
    return "other"
