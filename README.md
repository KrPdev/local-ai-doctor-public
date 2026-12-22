# Local AI Doctor

[Français](README.fr.md) · [Test checklist](TESTER_CHECKLIST.md) · [Contributing](CONTRIBUTING.md)

**Check whether a local AI API responds and lists the model you expect.** Doctor checks one address from the Windows or WSL environment where it is running. It does not send prompts or generate text.

Public prerelease · `0.3.0a5`

## Start on Windows

Download the **Windows x64 ZIP** from the [v0.3.0a5 release](https://github.com/Kripto156/local-ai-doctor-public/releases/tag/v0.3.0a5). Doctor requires Windows 10/11 x64. If the **Microsoft Visual C++ v14 Redistributable (x64)** is not already installed, install it separately from [Microsoft Learn](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist). See [Windows prerequisites](WINDOWS_RUNTIME.md) for details. No separate Python installation is needed.

1. **Extract all** from the Windows x64 portable ZIP into a new folder. Open **LocalAIDoctor** and double-click **LocalAIDoctor.exe**. Keep the **`_internal`** folder beside the EXE.
2. On first launch the GUI defaults to **English**. Choose **Français** in the language selector to switch. On Windows, Doctor can remember your choice for your local Windows profile.
3. Choose your engine or enter its local API address. Select **Show models**, then select or enter the exact model ID and click **Diagnose**. You can try the window without starting an engine. If Ollama is already running with no downloaded model, an empty catalogue is expected and still verifies the connection. Checking an exact model ID requires an already listed model; there is no need to download or run a large model for the connection test.

The executable is unsigned, so Windows SmartScreen may warn. Compare the ZIP's SHA-256 with the checksum on the release page before opening it. If SmartScreen or your antivirus blocks it, keep protection enabled and report the exact message. **LocalAIDoctor.exe** opens Doctor; it is not your engine's launcher.

## What the result means

- An engine preset suggests an **editable** address. Use the actual port from your engine's settings; the engine name does not identify what is listening there. Doctor accepts local HTTP loopback addresses with an explicit port and `/v1`, for example `http://127.0.0.1:8765/v1` with a **sample port**, without `/models` or credentials.
- **Show models** reads the catalogue advertised by the API. A listed ID does not prove that the model is loaded, running or able to generate. The suggestions filter works on that list in memory; it does not change the exact model ID used for **Diagnose**.
- A refused connection, a timeout and an unusable reply mean different things. None proves the engine is stopped or that a model is missing. **Model not listed** means a valid list was received but did not contain the exact ID.
- Windows alone offers an optional **manual** start of a trusted launcher you select. A fresh, explicit connection refusal at the current address is required; **Start** still needs your click. Editing a named engine's port clears that test result even though the launcher remains associated. Doctor never starts engines automatically.

## Command line: Windows PowerShell or WSL

Open a terminal in the source folder. The source CLI requires Python 3.9 or later and no additional packages.

| Task | Windows PowerShell | WSL |
| --- | --- | --- |
| Offline demo, no API or network request | `py -3 -m local_ai_doctor demo --json` | `python3 -m local_ai_doctor demo --json` |
| Show usage and commands | `py -3 -m local_ai_doctor --help` | `python3 -m local_ai_doctor --help` |
| Open the GUI from source, if Python has Tk and a display | `py -3 -m local_ai_doctor.gui` | `python3 -m local_ai_doctor.gui` |

For a live check, make a **new local copy** of `examples/windows.config.json` or `examples/wsl.config.json`; name it `config.windows.local.json` or `config.wsl.local.json`, respectively. Edit its address and exact model ID, without adding secrets. Run the matching command from the environment you want to test:

```powershell
py -3 -m local_ai_doctor check --config config.windows.local.json --json
```

```sh
python3 -m local_ai_doctor check --config config.wsl.local.json --json
```

Windows and WSL can see different services at the same loopback address. Doctor does not set up forwarding. If the Windows Python launcher is unavailable, use `python` only if it resolves to an installed Python 3.9 or newer.

The CLI defaults to English. Add `--lang fr` before or after a command to use French. This also applies to the offline HTML report: `python3 -m local_ai_doctor report --input examples/demo.result.json --lang fr`. To start the source GUI in French explicitly, use `python3 -m local_ai_doctor.gui --lang fr` (or `py -3` on Windows).

## Tests, privacy and release status

- Run `python3 -m unittest discover -s tests -v` from the sources, or use `py -3` on Windows. The offline demo is synthetic. A portable build's hidden self-test, a visible window on one Windows PC, and an independent Windows PC without Python are separate checks. A real API check is separate again. See the [test checklist](TESTER_CHECKLIST.md).
- No account, telemetry, network scan or remote endpoint is needed. A check contacts only the loopback address you choose; a launcher search stays local. A favorite path is stored on the device only if you explicitly save it. You can remove it from the GUI. Review reports before sharing: they can contain stable fingerprints, not anonymous identifiers.
- To repeat the Windows packaging process, see [the Windows builder](tools/build_windows.py) and [its pinned dependency hashes](tools/requirements-windows-build.txt). Build on Windows x64 with the reviewed official CPython 3.13.4 x64 installer and its bundled Tk: `py -3 tools/build_windows.py --output-dir ..\local-ai-doctor-build`. Add `--wheelhouse PATH` if you already have the exact locked wheels and want an offline build.

## License

Local AI Doctor is licensed under the [MIT License](LICENSE). The Windows portable bundle retains separate [third-party notices](THIRD_PARTY_NOTICES.md).

For the opt-in signing procedure for future Windows builds, see [Windows signing](WINDOWS_SIGNING.md). This prerelease remains unsigned.
