# Changelog

A successful check only means that the API lists the model. Doctor does not test generation.

## 0.3.0a6

### Window

- The mouse wheel no longer changes the engine, model or language of a closed list; it scrolls the page.
- **Copy result** copies the outcome without address, port, path or model name.
- An empty model list, a missing or unreadable profile and a partial list each have their own advice. Some Ollama versions send an empty list as `null`; it is now read as empty.
- When the exact ID is missing but one listed ID differs only by letter case or `:latest`, Doctor names it. It never counts as a match.
- **Start** is available again once the engine has answered; after a repeated refusal, Doctor says why it stays disabled.
- Choosing the same profile again clears the old result, and cancelling Ctrl+O changes nothing.
- The window scrolls and stays on short or scaled screens, follows keyboard focus and shows the result when a check ends.
- The portable window no longer shows commands that need Python.

### Launchers and favorites

- An engine started from the portable app opens in its own folder and no longer inherits Doctor's private runtime settings. From source, the folder part needs Python 3.10 or later.
- Doctor says when it refuses a launcher because of its path, drive or link, instead of reporting that nothing was found.
- The folder search accepts the per-user installation folders of Ollama and LM Studio, and versioned PolyStrata or Strata folders.
- A changed favorite shows its saved location. A brief lock on the favorite file is retried.

### Checks and command line

- A refused connection on Windows is reported as refused instead of as a timeout.
- `localhost` also tries IPv6, only after an explicit IPv4 refusal.
- `check` refuses a configuration labelled for the other system. Before, a check run in Windows could be saved as a WSL result.
- Each failure has its own explanation: refused, timed out, silent, redirected, rate limited, server error, oversized or incomplete response. An invalid configuration names the field to correct without repeating its value.
- Reports saved with `>` in Windows PowerShell 5.1 can be read. `compare` names the unreadable file and points out swapped files.
- Console encodings no longer break the text output, the HTML report or the exit codes, which `--help` now documents.
- Model IDs containing `@` or `+`, such as `model@q4_k_m`, and one trailing slash after `/v1` are accepted.

### Package

- The Windows ZIP is about 24% smaller and contains no OpenSSL, liblzma, bzip2 or libmpdec.
- Building twice with the same sources and tools gives an identical ZIP.
- The tests run on Windows and Linux for each pull request.
- Links and the copyright line use the current account name, KrPdev.

## 0.3.0a5

First public prerelease.
