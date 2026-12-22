# Signing the Windows portable build

## Before enabling signing

In the default mode, the build creates an **unsigned private prerelease** without running SignTool or contacting a timestamp authority. Preparing the recipe does not authorize or buy a certificate, create a publisher identity, publish a release, or change Windows trust settings.

The opt-in mode uses the official Microsoft Windows SDK SignTool and an **already authorized public-trust code-signing certificate** with its working private-key provider in the Windows build user's personal (`CurrentUser\My`) store. Supply the certificate thumbprint explicitly. A thumbprint identifies the certificate; the executable and timestamp use SHA-256. No certificate, private key, password, token, or PFX file belongs in the source checkout or portable ZIP. Do not import root certificates to pass verification.

Use a maintainer-controlled build computer, trusted Windows SDK installation, and the HTTPS RFC 3161 endpoint specified by your certificate provider. Requesting the signed build can contact that timestamp service, and Windows trust checks may contact certificate authorities. An offline wheelhouse makes dependency installation offline, not signing. If you choose a Microsoft Artifact Signing managed profile instead, follow [Microsoft's different setup and SignTool integration](https://learn.microsoft.com/azure/trusted-signing/how-to-signing-integrations). This recipe does not provision or call a managed profile.

## Build and verify

For a release you have authorized to sign, replace all three values in this PowerShell example. You can also pass your verified wheelhouse with `--wheelhouse`.

```powershell
py -3 tools/build_windows.py --output-dir ..\local-ai-doctor-release --sign --signtool 'C:\path\to\trusted\Windows-SDK\x64\signtool.exe' --certificate-thumbprint '<40 hex digits>' --timestamp-url '<provider HTTPS RFC 3161 URL>'
```

Only the newly built `LocalAIDoctor.exe` is signed. The bundled Python runtime, DLLs and third-party notices are not re-signed or replaced. A signed build must pass timestamped Authenticode verification both before zipping and again on the extracted executable, then pass the hidden startup self-test. A warning or failure stops the build and produces no new signed release ZIP. The final ZIP name ends in `-portable-signed.zip`; the executable and final ZIP SHA-256 values are printed after verification. SHA-256 confirms that bytes match the published digest, not that the publisher is trusted.

Before distributing the signed release, use an independent, ordinary supported Windows machine or clean VM, without locally imported roots for this project. Download/extract the exact ZIP, keep its folders together, compare SHA-256, verify the expected publisher and certificate chain and confirm the timestamp. For example, using a trusted SDK SignTool on that system:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\path\to\Local-AI-Doctor-<version>-Windows-x64-portable-signed.zip'
& 'C:\path\to\trusted\Windows-SDK\x64\signtool.exe' verify /pa /all /tw /v 'C:\path\to\extracted\LocalAIDoctor\LocalAIDoctor.exe'
```

[Microsoft's SignTool reference](https://learn.microsoft.com/windows/win32/seccrypto/signtool) documents exit codes and Authenticode policy. Treat any nonzero exit code (including warnings) or unexpected publisher as a release blocker. A valid Authenticode signature identifies the signer and protects integrity; it does not guarantee SmartScreen reputation. If Windows warns or the publisher is unknown, stop and investigate. Do not disable or circumvent Windows protections.
