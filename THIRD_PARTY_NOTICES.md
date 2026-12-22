# Third-party notices for the Windows x64 portable bundle

Local AI Doctor itself is under the [MIT License](LICENSE). Third-party code remains
under its own terms. This inventory documents the reviewed Windows bundle; it
does not by itself establish permission to distribute Microsoft files publicly.

- **CPython 3.13.4 x64**: the originating installer's `LICENSE.txt` is copied
  unchanged as **LICENSE-CPython.txt** into the Windows ZIP. It also contains
  accompanying notices for Microsoft Distributable Code, bzip2 and libffi,
  plus Apache 2.0 and Tcl/Tk notices. See
  [CPython's pinned build dependency list](https://github.com/python/cpython/blob/v3.13.4/PCbuild/get_externals.bat).
- **Tk 8.6.15**: the portable keeps the Tk notice that already ships with its
  runtime at `_internal/_tk_data/license.terms`.
- **Microsoft Visual C++ / Universal CRT and API-set DLLs**: these are third-party
  Microsoft components, not MIT. When the portable ZIP includes the
  [external runtime guide](WINDOWS_RUNTIME.md), it omits Microsoft DLL files
  and installers and uses the separately provided system runtime. The CPython
  notice remains intact for provenance. For other bundles containing Microsoft
  files, [Microsoft's distribution terms](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files)
  still apply.

These exact supplemental copies ship in the ZIP under `third_party/`:

- **OpenSSL 3.0.16 (Apache 2.0)**: [OpenSSL-3.0.16-LICENSE.txt](third_party/OpenSSL-3.0.16-LICENSE.txt) ([pinned upstream text](https://raw.githubusercontent.com/openssl/openssl/openssl-3.0.16/LICENSE.txt)).
- **Tcl 8.6.15**: [Tcl-8.6.15-license.terms](third_party/Tcl-8.6.15-license.terms) ([pinned upstream text](https://raw.githubusercontent.com/tcltk/tcl/core-8-6-15/license.terms)).
- **XZ Utils 5.2.5 / liblzma (upstream scope explained in COPYING)**: [XZ-5.2.5-COPYING](third_party/XZ-5.2.5-COPYING) ([pinned upstream text](https://raw.githubusercontent.com/python/cpython-source-deps/xz-5.2.5/COPYING)).
- **mpdecimal 4.0.0 / libmpdec (BSD-2-Clause; used by _decimal.pyd)**: [libmpdec-4.0.0-COPYRIGHT.txt](third_party/libmpdec-4.0.0-COPYRIGHT.txt) ([pinned upstream text](https://raw.githubusercontent.com/python/cpython-source-deps/mpdecimal-4.0.0/COPYRIGHT.txt)).
- **zlib 1.3.1**: [zlib-1.3.1-LICENSE.txt](third_party/zlib-1.3.1-LICENSE.txt) ([pinned upstream text](https://raw.githubusercontent.com/madler/zlib/v1.3.1/LICENSE)).
- **PyInstaller 6.22.3 (including its bootloader exception and runtime-hook terms)**: [PyInstaller-6.22.3-COPYING.txt](third_party/PyInstaller-6.22.3-COPYING.txt) ([pinned upstream text](https://raw.githubusercontent.com/pyinstaller/pyinstaller/v6.22.3/COPYING.txt)).

If the packaging tool or bundled runtime changes, review the applicable notices
again rather than reusing this inventory blindly. These notes concern the portable
bundle, not a new license or conditions on the project's MIT-licensed source.
