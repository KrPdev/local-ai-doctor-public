# Windows runtime prerequisites / Prérequis Windows

[Français](#fran%C3%A7ais)

This variant is for **Windows 10 or 11 x64**. It uses the **Universal CRT included
with Windows** and the **Microsoft Visual C++ v14 x64 Runtime** installed
separately. No Microsoft DLL files or redistributable installer are included in
this ZIP. Doctor does not download or install either prerequisite. It does not
need an external Python installation.

Extract the whole ZIP into a new folder. If Windows reports missing
`VCRUNTIME140.dll` or `VCRUNTIME140_1.dll`, or Doctor cannot open on a PC without
Visual C++ x64, get the compatible **X64** package from
[Microsoft's official Visual C++ download page](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).
Use only the official installer, if required and allowed on that PC; do not copy
DLLs into the app. If `ucrtbase.dll` is missing, verify your Windows installation
and updates; the UCRT is [part of Windows 10 and 11](https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment).
If Windows or antivirus protection blocks the ZIP or executable, leave
protections in place and verify its source or report the error.

## Français

Cette variante est prévue pour **Windows 10 ou 11 x64**. Elle utilise l'**UCRT
fourni par Windows** et le **runtime Microsoft Visual C++ v14 x64** installé
séparément. Le ZIP ne contient aucune DLL Microsoft ni aucun installateur du
runtime. Doctor ne télécharge et n'installe aucun de ces prérequis. Il ne faut pas
installer Python pour ouvrir Doctor.

Extrais tout le ZIP dans un nouveau dossier. Si Windows indique que
`VCRUNTIME140.dll` ou `VCRUNTIME140_1.dll` est introuvable, ou que Doctor ne s'ouvre
pas sur un PC sans Visual C++ x64, consulte les
[téléchargements officiels Microsoft](https://learn.microsoft.com/fr-fr/cpp/windows/latest-supported-vc-redist)
et prends le paquet **X64** compatible, uniquement si nécessaire et autorisé sur
ce PC. Ne copie pas de DLL dans le dossier de l'application. Si
`ucrtbase.dll` manque, vérifie l'installation et les mises à jour de Windows :
l'UCRT est un [composant de Windows 10 et 11](https://learn.microsoft.com/fr-fr/cpp/windows/universal-crt-deployment).
Si Windows ou l'antivirus bloque l'ouverture, garde les protections actives et
vérifie la provenance ou signale l'erreur.

## Optional read-only check / Vérification en lecture seule

In 64-bit PowerShell, check whether these files are already in the normal
Windows system folder. This is a presence/version check, not an installer and
not proof that every dependency can load.
Dans PowerShell 64 bits, cette commande indique si Windows possède déjà ces
fichiers et leurs versions. Elle ne modifie rien et n'installe rien.

```powershell
$systemFolder = [Environment]::SystemDirectory
foreach ($name in 'ucrtbase.dll', 'VCRUNTIME140.dll', 'VCRUNTIME140_1.dll') {
    $file = Get-Item -LiteralPath (Join-Path $systemFolder $name) -ErrorAction SilentlyContinue
    if ($file) { "$name : $($file.VersionInfo.FileVersion)" } else { "$name : missing / absent" }
}
```

## Maintainer build / Compilation

The option is explicit: `py -3 tools/build_windows.py --output-dir ..\candidate --system-win-runtime`.
Use the reviewed CPython 3.13.4 x64 build host and its locked wheelhouse for an
offline build. The collector gets a Windows-only PATH for this variant.
Before export, the recipe verifies all native payload paths and hashes using
`tools/windows_system_runtime_manifest.json`, omits only the reviewed Microsoft
copies from the temporary staging folder, and verifies the extracted archive and
the real hidden GUI. It checks where the three runtime modules were loaded.
New binary names or hashes require a fresh provenance review. This does not
certify a clean second PC or change the Windows trust, antivirus or signing state.
